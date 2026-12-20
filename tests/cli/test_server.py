import os
import stat
import subprocess  # nosec - test only runs a fixed command
import time
from unittest.mock import MagicMock

import pytest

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
    monkeypatch.setattr(server.tempfile, "gettempdir", lambda: str(tmp_path))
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
    monkeypatch.setattr(server.tempfile, "gettempdir", lambda: str(tmp_path / "missing"))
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
