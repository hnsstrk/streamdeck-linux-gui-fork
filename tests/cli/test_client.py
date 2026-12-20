import socket
import subprocess
import sys
import threading

import pytest

from streamdeck_ui.cli.client import CommandError, read_json, send_command, write_json


@pytest.fixture
def answer(tmp_path):
    """Starts a socket which answers one command"""
    path = str(tmp_path / "deck.sock")
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(path)
    listener.listen(1)
    received = []
    threads = []

    def start(reply):
        def run():
            conn, _ = listener.accept()
            with conn:
                received.append(read_json(conn, 5))
                if reply is not None:
                    write_json(conn, reply)

        threads.append(threading.Thread(target=run))
        threads[0].start()
        return path, received

    yield start
    for thread in threads:
        thread.join(5)
    listener.close()


def test_send_command_returns_the_reply(answer):
    path, received = answer({"ok": True, "page": 2})

    assert send_command("get_page", path, page=2) == {"ok": True, "page": 2}
    assert received == [{"command": "get_page", "reply": True, "page": 2}]


@pytest.mark.parametrize("reply, error", [({"ok": False, "error": "no page"}, "no page"), (None, "too old")])
def test_send_command_raises_errors(answer, reply, error):
    path, _ = answer(reply)
    with pytest.raises(CommandError, match=error):
        send_command("get_page", path)


def test_send_command_when_the_program_is_not_running(tmp_path):
    with pytest.raises(CommandError, match="not running"):
        send_command("get_page", str(tmp_path / "missing.sock"))


def test_client_and_mcp_server_do_not_load_the_user_interface():
    code = "import sys, streamdeck_ui.mcp_server; sys.exit('PySide6' in sys.modules or 'StreamDeck' in sys.modules)"
    subprocess.run([sys.executable, "-c", code], check=True)
