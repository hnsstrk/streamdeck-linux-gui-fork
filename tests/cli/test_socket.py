"""Tests with a real socket and a running Qt event loop"""

import json
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QToolButton

from streamdeck_ui.cli import client as client_module
from streamdeck_ui.cli import server
from streamdeck_ui.cli.server import CLIStreamDeckServer, read_json, write_json
from streamdeck_ui.gui import build_device
from tests.common import STREAMDECK_SERIAL as SERIAL
from tests.gui.conftest import api_and_window, mock_classes  # noqa: F401 - fixtures


def _encode(message) -> bytes:
    data = json.dumps(message).encode("utf-8")
    return len(data).to_bytes(4, "little") + data


class Client:
    """Talks to the server from other threads while the test runs the event loop"""

    def __init__(self, qtbot, path):
        self.qtbot = qtbot
        self.path = str(path)
        self.executor = ThreadPoolExecutor()

    def connect(self) -> socket.socket:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.connect(self.path)
        return sock

    def run(self, function, *args):
        future = self.executor.submit(function, *args)
        self.qtbot.waitUntil(future.done, timeout=10000)
        return future.result()

    def send(self, *messages) -> None:
        """Sends like sdctl.py, which closes the connection right after sending"""

        def _send():
            for message in messages:
                with self.connect() as sock:
                    sock.sendall(_encode(message))

        self.run(_send)

    def request(self, command, **fields) -> dict:
        def _request():
            with self.connect() as sock:
                write_json(sock, {"command": command, "reply": True, **fields})
                return read_json(sock, 10)

        return self.run(_request)


@pytest.fixture
def window(api_and_window):  # noqa: F811 - fixture
    main_window, api = api_and_window
    api.dimmers[SERIAL].reset.return_value = False
    return main_window, api


@pytest.fixture
def client(qtbot, window, tmp_path, monkeypatch):
    main_window, api = window
    monkeypatch.setattr(client_module.tempfile, "gettempdir", lambda: str(tmp_path))
    cli = CLIStreamDeckServer(api, main_window.ui)
    cli.start()
    qtbot.waitUntil(lambda: cli.sock.gettimeout() is not None)
    client = Client(qtbot, tmp_path / "streamdeck_ui.sock")
    yield client
    client.executor.shutdown()
    cli.stop()
    cli.sock.close()


def test_commands_and_key_presses_run_in_the_main_thread(client, window, monkeypatch):
    main_window, api = window
    threads = []
    api.set_button_text = lambda *args: threads.append(threading.current_thread())
    monkeypatch.setattr("streamdeck_ui.gui.keyboard_write", lambda _: threads.append(threading.current_thread()))
    api.state[SERIAL].buttons[0][1].states[0].write = "x"

    client.run(api.streamdeck_keys.key_pressed.emit, SERIAL, 1, True)
    client.request("set_text", deck=None, page=0, button=0, text="x")

    assert threads == [threading.main_thread()] * 2


def test_reply_is_sent_after_the_command_ran(client, window):
    _main_window, api = window

    assert client.request("set_text", deck=None, page=0, button=0, text="Grüße") == {"ok": True}
    assert api.get_button_text(SERIAL, 0, 0) == "Grüße"
    assert client.request("get_button", page=0, button=0)["button"]["text"] == "Grüße"


def test_error_is_replied_and_server_continues(client, capsys):
    reply = client.request("set_font_size", deck=None, page=0, button=0, size=99)

    assert reply["ok"] is False
    assert "font size" in reply["error"]
    assert "warning: unable to execute CLI command: font size" in capsys.readouterr().out
    assert client.request("get_page")["ok"] is True


def test_no_reply_without_request(client):
    def _send():
        with client.connect() as sock:
            write_json(sock, {"command": "get_page"})
            return sock.recv(1)

    assert client.run(_send) == b""


def test_fast_commands_keep_their_order(client, window):
    _main_window, api = window
    texts = []
    api.set_button_text = lambda serial, page, button, text: texts.append(text)

    client.send(*({"command": "set_text", "deck": None, "page": 0, "button": 0, "text": n} for n in range(200)))
    client.request("get_page")

    assert texts == list(range(200))


@pytest.mark.parametrize("reply", [False, True])
def test_client_which_closes_immediately_causes_no_output(client, window, capfd, reply):
    _main_window, api = window
    # larger than the socket buffer, so the reply cannot be sent
    api.state[SERIAL].buttons[0][0].states[0].text = "x" * 1_000_000

    client.send(*[{"command": "get_page", "reply": reply}] * 5)
    client.send({"command": "set_text", "deck": None, "page": 0, "button": 1, "text": "new"})
    client.request("get_button", page=0, button=1)

    assert api.get_button_text(SERIAL, 0, 1) == "new"
    captured = capfd.readouterr()
    assert (captured.out, captured.err) == ("", "")


def test_client_which_sends_nothing_causes_no_output(client, capfd):
    client.run(lambda: client.connect().close())
    client.request("get_page")

    captured = capfd.readouterr()
    assert (captured.out, captured.err) == ("", "")


def test_large_message_in_parts(client, window):
    _main_window, api = window
    text = "ü" * 500_000
    message = _encode({"command": "set_buttons", "reply": True, "buttons": [{"page": 0, "button": 0, "text": text}]})

    def _send():
        with client.connect() as sock:
            sock.sendall(message[:2])
            time.sleep(0.05)
            for start in range(2, len(message), 300_000):
                sock.sendall(message[start : start + 300_000])
                time.sleep(0.01)
            return read_json(sock, 10)

    assert client.run(_send) == {"ok": True, "changed": 1}
    assert api.get_button_text(SERIAL, 0, 0) == text


@pytest.mark.parametrize(
    "data, error",
    [
        (b"\x10\x00", "incomplete"),
        (_encode({"command": "get_page"})[:-3], "incomplete"),
        (b"\xff\xff\xff\xff", "too large"),
        (b"\x03\x00\x00\x00{{{", "JSON"),
    ],
)
def test_broken_message_is_reported(client, capsys, data, error):
    def _send():
        with client.connect() as sock:
            sock.sendall(data)

    client.run(_send)
    assert client.request("get_page")["ok"] is True

    assert error in capsys.readouterr().out


def test_hanging_client_blocks_neither_window_nor_keys(client, window, qtbot, monkeypatch):
    main_window, api = window
    monkeypatch.setattr(CLIStreamDeckServer, "READ_TIMEOUT_SECOND", 0.5)
    api.state[SERIAL].buttons[0][0].states[0].switch_page = 2
    hanging = client.connect()
    hanging.sendall(b"\x10\x00\x00\x00{")
    try:
        start = time.monotonic()
        client.run(api.streamdeck_keys.key_pressed.emit, SERIAL, 0, True)
        qtbot.waitUntil(lambda: api.get_page(SERIAL) == 1)
        assert time.monotonic() - start < 0.4

        # other clients only wait until the hanging one is dropped
        assert client.request("get_page")["current_page"] == 1
        assert hanging.recv(1) == b""
    finally:
        hanging.close()


def test_client_which_does_not_read_the_reply_is_dropped(client, window, monkeypatch):
    _main_window, api = window
    monkeypatch.setattr(CLIStreamDeckServer, "READ_TIMEOUT_SECOND", 0.3)
    api.state[SERIAL].buttons[0][0].states[0].text = "x" * 2_000_000
    hanging = client.connect()
    try:
        write_json(hanging, {"command": "get_page", "reply": True})
        assert client.request("get_button", page=0, button=1)["ok"] is True
    finally:
        hanging.close()


def test_key_press_while_commands_arrive(client, window):
    """Key presses and commands must not write the state at the same time"""
    main_window, api = window
    api.state[SERIAL].buttons[0][0].states[0].switch_page = 2
    api.state[SERIAL].buttons[1][0].states[0].switch_page = 1
    active = []
    overlaps = []

    def _save():
        active.append(1)
        overlaps.append(len(active))
        time.sleep(0.002)
        active.pop()

    api._save_state = _save

    def _press():
        for _ in range(20):
            api.streamdeck_keys.key_pressed.emit(SERIAL, 0, True)
            time.sleep(0.003)

    keys = client.executor.submit(_press)
    client.send(*({"command": "set_text", "deck": None, "page": 0, "button": 1, "text": str(n)} for n in range(50)))
    client.run(keys.result)
    client.request("get_page")

    assert len(overlaps) == 70
    assert set(overlaps) == {1}
    assert api.get_button_text(SERIAL, 0, 1) == "49"
    assert api.get_page(SERIAL) == 0


def test_stop_does_not_wait_for_the_main_thread(qtbot, window, tmp_path, monkeypatch):
    """The main thread stops the server, so it cannot run a command at that time"""
    main_window, api = window
    monkeypatch.setattr(client_module.tempfile, "gettempdir", lambda: str(tmp_path))
    cli = CLIStreamDeckServer(api, main_window.ui)
    cli.start()
    qtbot.waitUntil(lambda: cli.sock.gettimeout() is not None)
    api.set_button_text = MagicMock()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.connect(str(tmp_path / "streamdeck_ui.sock"))
        write_json(sock, {"command": "set_text", "deck": None, "page": 0, "button": 0, "text": "x"})
        time.sleep(0.2)

        start = time.monotonic()
        cli.stop()

    assert time.monotonic() - start < 2
    qtbot.wait(50)
    api.set_button_text.assert_not_called()
    cli.sock.close()


def test_set_state_does_not_change_the_selected_button(client, window, qtbot):
    main_window, api = window
    build_device(main_window.ui)
    buttons = main_window.ui.pages.currentWidget().deck_buttons.findChildren(QToolButton)
    qtbot.mouseClick(buttons[0], Qt.LeftButton)

    client.request("set_state", deck=None, page=0, button=1, state=2)
    assert (api.get_button_state(SERIAL, 0, 0), api.get_button_state(SERIAL, 0, 1)) == (0, 2)

    client.request("set_state", deck=None, page=0, button=0, state=1)
    assert main_window.ui.button_states.currentWidget().property("button_state_id") == 1
