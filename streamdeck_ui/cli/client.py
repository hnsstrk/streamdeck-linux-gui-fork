"""The protocol of the command socket and a client for it. This module only needs the standard library, so other
programs can use it without loading the user interface."""

import json
import os
import socket
import tempfile
from time import monotonic
from typing import Any, Optional

MAX_MESSAGE_BYTES = 16 * 1024 * 1024
REPLY_TIMEOUT_SECOND = 30
SOCKET_NAME = "streamdeck_ui.sock"


def _receive(sock: socket.socket, num_bytes: int, deadline: float) -> bytes:
    """Receives the given number of bytes, or less if the other side closes the connection"""
    data = bytearray()
    while len(data) < num_bytes:
        # A limit for the whole message, so sending single bytes cannot extend it
        sock.settimeout(max(deadline - monotonic(), 0.001))
        try:
            chunk = sock.recv(min(num_bytes - len(data), 65536))
        except socket.timeout:
            raise ValueError("incomplete message, the connection timed out") from None
        if not chunk:
            break
        data += chunk
    return bytes(data)


def read_json(sock: socket.socket, timeout: float) -> Any:
    """Reads one message. Returns None if the connection was closed without sending anything."""
    deadline = monotonic() + timeout
    header = _receive(sock, 4, deadline)
    if not header:
        return None

    num_bytes = int.from_bytes(header, "little")
    if num_bytes > MAX_MESSAGE_BYTES:
        raise ValueError(f"message too large: {num_bytes} bytes")
    data = _receive(sock, num_bytes, deadline)
    if len(header) < 4 or len(data) < num_bytes:
        raise ValueError("incomplete message")

    try:
        return json.loads(data)
    except ValueError as error:
        raise ValueError(f"invalid JSON: {error}") from error


def write_json(sock: socket.socket, data: dict) -> None:
    binary_data = json.dumps(data).encode("utf-8")
    num_bytes = len(binary_data)

    sock.sendall(num_bytes.to_bytes(4, "little"))
    sock.sendall(binary_data)


def default_socket_path() -> str:
    return os.path.join(tempfile.gettempdir(), SOCKET_NAME)


class CommandError(Exception):
    """The program could not be reached or it rejected the command"""


def send_command(command: str, socket_path: Optional[str] = None, **fields: Any) -> dict:
    """Sends a command to the running program, waits for it and returns the reply"""
    path = socket_path or default_socket_path()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(REPLY_TIMEOUT_SECOND)
        try:
            sock.connect(path)
        except OSError as error:
            raise CommandError(f"the Stream Deck program is not running, no connection to {path}: {error}") from error
        try:
            write_json(sock, {**fields, "command": command, "reply": True})
            reply = read_json(sock, REPLY_TIMEOUT_SECOND)
        except (OSError, ValueError) as error:
            raise CommandError(f"no reply, it is unknown whether the command was executed: {error}") from error
    if not isinstance(reply, dict):
        raise CommandError("no reply, the running program may be too old")
    if not reply.get("ok"):
        raise CommandError(str(reply.get("error", "unknown error")))
    return reply
