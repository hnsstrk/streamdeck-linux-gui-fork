import io
import os
import socket
import stat
import subprocess  # nosec - test only runs a fixed command
import time
from unittest.mock import MagicMock

import pytest

from streamdeck_ui.cli import client as client_module
from streamdeck_ui.cli import server
from streamdeck_ui.cli.server import CLIStreamDeckServer

USER_UMASK = 0o022


def _current_umask() -> int:
    umask = os.umask(0)
    os.umask(umask)
    return umask


def _wait_until_listening(cli: CLIStreamDeckServer, timeout: float = 5.0) -> None:
    # The timeout is set after bind() and listen(), so it marks the end of setup
    deadline = time.monotonic() + timeout
    while cli.sock.gettimeout() is None:
        if time.monotonic() > deadline:
            pytest.fail("CLI server did not start listening")
        time.sleep(0.01)


@pytest.fixture
def user_umask():
    saved_umask = os.umask(USER_UMASK)
    yield USER_UMASK
    os.umask(saved_umask)


@pytest.fixture
def cli(tmp_path, monkeypatch, user_umask):
    monkeypatch.setattr(client_module.tempfile, "gettempdir", lambda: str(tmp_path))
    cli_server = CLIStreamDeckServer(MagicMock(), MagicMock())
    yield cli_server
    cli_server.stop()
    cli_server.sock.close()


def test_server_restores_umask_while_running(cli, user_umask):
    cli.start()
    _wait_until_listening(cli)

    assert _current_umask() == user_umask


def test_server_socket_is_private(cli, tmp_path):
    cli.start()
    _wait_until_listening(cli)

    mode = os.stat(tmp_path / "streamdeck_ui.sock").st_mode
    assert stat.S_ISSOCK(mode)
    assert mode & 0o077 == 0


def test_commands_started_while_running_inherit_user_umask(cli, user_umask):
    cli.start()
    _wait_until_listening(cli)

    output = subprocess.check_output(["sh", "-c", "umask"], text=True)  # nosec - fixed command

    assert int(output.strip(), 8) == user_umask


def test_server_exits_when_socket_cannot_be_bound(tmp_path, monkeypatch, user_umask):
    monkeypatch.setattr(client_module.tempfile, "gettempdir", lambda: str(tmp_path / "missing"))
    cli_server = CLIStreamDeckServer(MagicMock(), MagicMock())

    cli_server.start()
    cli_server.cli_thread.join(timeout=5)

    assert not cli_server.cli_thread.is_alive()
    assert _current_umask() == user_umask
    cli_server.sock.close()


@pytest.mark.parametrize(
    "args, expected",
    [
        (["-a", "SET_BACKGROUND_COLOR", "--color", "#cc0000"], {"command": "set_background_color", "color": "#cc0000"}),
        (["-a", "SET_FONT_COLOR", "--color", "#ffff00"], {"command": "set_font_color", "color": "#ffff00"}),
        (["-a", "SET_FONT_SIZE", "--size", "18"], {"command": "set_font_size", "size": 18}),
    ],
)
def test_client_sends_color_and_font_size(monkeypatch, args, expected):
    write_json = MagicMock()
    monkeypatch.setattr(server.socket, "socket", MagicMock())
    monkeypatch.setattr(server, "write_json", write_json)
    monkeypatch.setattr(server.sys, "argv", ["streamdeckc", "-p", "1", "-b", "2", *args])

    server.execute()

    assert write_json.call_args.args[1] == {"deck": None, "page": 1, "button": 2, **expected}


@pytest.mark.parametrize(
    "args, error",
    [
        (["-a", "SET_BACKGROUND_COLOR", "-b", "2"], "--color not set"),
        (["-a", "SET_FONT_COLOR", "-b", "2", "--color", "red"], "--color must be"),
        (["-a", "SET_FONT_COLOR", "--color", "#ffff00"], "--button not set"),
        (["-a", "SET_FONT_SIZE", "-b", "2"], "--size not set"),
        (["-a", "SET_FONT_SIZE", "-b", "2", "--size", "73"], "--size must be"),
        (["-a", "SET_FONT_SIZE", "--size", "18"], "--button not set"),
    ],
)
def test_client_rejects_incomplete_or_invalid_input(monkeypatch, capsys, args, error):
    write_json = MagicMock()
    monkeypatch.setattr(server.socket, "socket", MagicMock())
    monkeypatch.setattr(server, "write_json", write_json)
    monkeypatch.setattr(server.sys, "argv", ["streamdeckc", *args])

    server.execute()

    assert error in capsys.readouterr().out
    write_json.assert_not_called()


@pytest.mark.parametrize(
    "args, expected",
    [
        (["-a", "NEXT_PAGE"], {"command": "next_page", "deck": None}),
        (["-a", "previous_page", "-d", "1"], {"command": "previous_page", "deck": 1}),
        (["-a", "BACK"], {"command": "back", "deck": None}),
        (
            ["-a", "SET_SWITCH_PAGE_ACTION", "-b", "2", "--page-action", "next"],
            {"command": "set_switch_page_action", "deck": None, "page": None, "button": 2, "action": "next"},
        ),
        (
            ["-a", "SET_SWITCH_PAGE_ACTION", "-p", "1", "-b", "2", "--page-action", "goto"],
            {"command": "set_switch_page_action", "deck": None, "page": 1, "button": 2, "action": ""},
        ),
    ],
)
def test_client_sends_page_commands(monkeypatch, args, expected):
    write_json = MagicMock()
    monkeypatch.setattr(server.socket, "socket", MagicMock())
    monkeypatch.setattr(server, "write_json", write_json)
    monkeypatch.setattr(server.sys, "argv", ["streamdeckc", *args])

    server.execute()

    assert write_json.call_args.args[1] == expected


def _run_client(monkeypatch, args, reply=None, stdin=""):
    sock = MagicMock()
    write_json = MagicMock()
    monkeypatch.setattr(server.socket, "socket", MagicMock(return_value=sock))
    monkeypatch.setattr(server, "write_json", write_json)
    monkeypatch.setattr(server, "read_json", MagicMock(return_value=reply))
    monkeypatch.setattr(server.sys, "argv", ["streamdeckc", *args])
    monkeypatch.setattr(server.sys, "stdin", io.StringIO(stdin))
    server.execute()
    return write_json.call_args.args[1] if write_json.called else None


def test_client_prints_requested_reply(monkeypatch, capsys):
    sent = _run_client(monkeypatch, ["-a", "GET_BUTTON", "-b", "2"], {"ok": True, "button": {"text": "ü"}})

    assert sent == {"command": "get_button", "deck": None, "page": None, "button": 2, "reply": True}
    assert capsys.readouterr().out == '{"ok": true, "button": {"text": "ü"}}\n'


def test_client_waits_for_reply_on_request_only(monkeypatch, capsys):
    assert _run_client(monkeypatch, ["-a", "NEXT_PAGE"]) == {"command": "next_page", "deck": None}
    assert capsys.readouterr().out == ""

    sent = _run_client(monkeypatch, ["-a", "NEXT_PAGE", "--reply"], {"ok": True, "page": 1})
    assert sent == {"command": "next_page", "deck": None, "reply": True}
    assert capsys.readouterr().out == '{"ok": true, "page": 1}\n'


@pytest.mark.parametrize("reply, error", [({"ok": False, "error": "no way"}, "error: no way"), (None, "no reply")])
def test_client_fails_if_the_command_failed(monkeypatch, capsys, reply, error):
    with pytest.raises(SystemExit) as exit_info:
        _run_client(monkeypatch, ["-a", "GET_PAGE"], reply)

    assert exit_info.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert error in captured.err


def test_client_reads_buttons_from_stdin(monkeypatch):
    sent = _run_client(
        monkeypatch, ["-a", "SET_BUTTONS"], {"ok": True, "changed": 1}, '[{"page": 0, "button": 1, "text": "a"}]'
    )

    assert sent == {
        "command": "set_buttons",
        "deck": None,
        "buttons": [{"page": 0, "button": 1, "text": "a"}],
        "reply": True,
    }


def test_client_rejects_invalid_stdin(monkeypatch, capsys):
    with pytest.raises(SystemExit):
        _run_client(monkeypatch, ["-a", "SET_BUTTONS"], None, "{")

    assert "JSON" in capsys.readouterr().err
    server.write_json.assert_not_called()


def test_client_sends_horizontal_alignment(monkeypatch):
    sent = _run_client(monkeypatch, ["-a", "SET_HORIZONTAL_ALIGNMENT", "-b", "1", "--alignment", "left"])

    assert sent == {"command": "set_horizontal_alignment", "deck": None, "page": None, "button": 1, "alignment": "left"}


def test_client_fails_if_the_reply_times_out(monkeypatch, capsys):
    monkeypatch.setattr(server, "REPLY_TIMEOUT_SECOND", 0.05)
    server_side, client_side = socket.socketpair()
    client_side = MagicMock(wraps=client_side)
    monkeypatch.setattr(server.socket, "socket", MagicMock(return_value=client_side))
    client_side.connect = MagicMock()
    monkeypatch.setattr(server.sys, "argv", ["streamdeckc", "-a", "GET_PAGE"])

    with server_side, pytest.raises(SystemExit) as exit_info:
        server.execute()

    assert exit_info.value.code == 1
    assert "no reply" in capsys.readouterr().err
