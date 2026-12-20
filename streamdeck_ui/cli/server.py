import base64
import json
import optparse
import os
import socket
import sys
from contextlib import suppress
from threading import Event, Thread
from typing import Any, Optional

from PySide6.QtCore import QObject, Qt, Signal, Slot

from streamdeck_ui.api import StreamDeckServer
from streamdeck_ui.cli.client import (
    REPLY_TIMEOUT_SECOND,
    default_socket_path,
    read_json,
    write_json,
)
from streamdeck_ui.cli.commands import (
    MAX_FONT_SIZE,
    MIN_FONT_SIZE,
    SwitchPageCommand,
    is_valid_color,
    is_valid_font_size,
    run_command,
)
from streamdeck_ui.model import PAGE_ACTIONS

LIST_COMMANDS = {
    "set_buttons": "buttons",
    "move_buttons": "moves",
    "copy_buttons": "copies",
    "clear_buttons": "buttons",
    "set_badges": "badges",
    "set_marks": "marks",
}
"Commands which read a JSON list from stdin, and the field for it"

ALWAYS_REPLY = {
    *LIST_COMMANDS,
    "get_button",
    "get_page",
    "get_image",
    "press_button",
    "undo",
    "add_page",
    "remove_page",
    "add_button_state",
    "remove_button_state",
}


class CommandRequest:
    """A command on its way from the socket thread to the main thread and back"""

    def __init__(self, cfg: Any):
        self.cfg = cfg
        self.cancelled = False
        self.done = Event()
        self.result: dict = {}
        self.error: Optional[Exception] = None


class CommandRunner(QObject):
    """Runs commands in the thread that created this object. This has to be the main thread, because commands use
    the window, and key presses change and save the same state there."""

    requested = Signal(object)

    def __init__(self, api: StreamDeckServer, ui):
        super().__init__()
        self.api = api
        self.ui = ui
        self.requested.connect(self._run, Qt.ConnectionType.QueuedConnection)

    def run(self, cfg: Any, quit_event: Event) -> dict:
        """Runs a command and waits for it. Called from the socket thread."""
        request = CommandRequest(cfg)
        self.requested.emit(request)
        while not request.done.wait(0.1):
            if quit_event.is_set():
                # The main thread waits for the socket thread to end, it won't run the command anymore
                request.cancelled = True
                raise ValueError("the program is shutting down")
        if request.error is not None:
            raise request.error
        return request.result

    @Slot(object)
    def _run(self, request: CommandRequest) -> None:
        if request.cancelled:
            return
        try:
            request.result = run_command(request.cfg, self.api, self.ui)
        except Exception as error:
            request.error = error
        finally:
            request.done.set()


class CLIStreamDeckServer:
    SOCKET_CONNECTION_TIMEOUT_SECOND = 0.5
    READ_TIMEOUT_SECOND = 2.0
    "Time for a client to send its command or to read the reply. Other clients have to wait for it."

    def __init__(self, api: StreamDeckServer, ui):
        self.quit = Event()
        self.cli_thread = None

        self.runner = CommandRunner(api, ui)

        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)

    def start(self):
        if not self.quit.is_set:
            return

        self.cli_thread = Thread(target=self._run)
        self.quit.clear()
        self.cli_thread.start()

    def stop(self):
        if self.quit.is_set():
            return

        self.quit.set()
        try:
            self.cli_thread.join()
        except RuntimeError:
            pass

    def _run(self):
        try:
            path = default_socket_path()

            if os.path.exists(path):
                os.remove(path)

            # The umask is process-wide, so keep the restrictive one only while the
            # socket file is created. Otherwise every command started from a button
            # inherits it.
            saved_umask = os.umask(0o077)
            try:
                self.sock.bind(path)
            finally:
                os.umask(saved_umask)

            self.sock.listen(1)
            self.sock.settimeout(CLIStreamDeckServer.SOCKET_CONNECTION_TIMEOUT_SECOND)
        except OSError:
            print("warning: for some reason, unable to utilize CLI commands.")
            return

        while not self.quit.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError as cli_error:
                print(f"warning: unable to accept CLI connection: {cli_error}")
                continue
            try:
                with conn:
                    self._handle_connection(conn)
            except Exception as cli_error:
                print(f"warning: unable to execute CLI command: {cli_error}")
        try:
            os.remove(path)
        except OSError:
            pass

    def _handle_connection(self, conn: socket.socket) -> None:
        cfg = read_json(conn, self.READ_TIMEOUT_SECOND)
        if cfg is None:
            return
        # Most clients close the connection after sending, so only reply on request
        reply = isinstance(cfg, dict) and cfg.get("reply") is True
        try:
            result = {"ok": True, **self.runner.run(cfg, self.quit)}
        except Exception as cli_error:
            print(f"warning: unable to execute CLI command: {cli_error}")
            result = {"ok": False, "error": str(cli_error) or type(cli_error).__name__}
        if reply:
            conn.settimeout(self.READ_TIMEOUT_SECOND)
            # The command is done, so it does not matter if the client is gone
            with suppress(OSError):
                write_json(conn, result)


def execute():
    parser = optparse.OptionParser()

    parser.add_option(
        "-a",
        "--action",
        type="string",
        dest="action",
        help="the action to be performed. valid options (case-insensitive): "
        + "SET_PAGE, SET_BRIGHTNESS, SET_TEXT, SET_ALIGNMENT, SET_CMD, SET_KEYS, SET_WRITE, SET_ICON, CLEAR_ICON, SET_STATE, "
        + "SET_BACKGROUND_COLOR, SET_FONT_COLOR, SET_FONT_SIZE, NEXT_PAGE, PREVIOUS_PAGE, BACK, SET_SWITCH_PAGE_ACTION, "
        + "SET_HORIZONTAL_ALIGNMENT, SET_BUTTONS (reads a JSON list from stdin), GET_BUTTON, GET_PAGE, "
        + "MOVE_BUTTONS, COPY_BUTTONS, CLEAR_BUTTONS, SET_BADGES, SET_MARKS (each reads a JSON list from stdin), GET_IMAGE, "
        + "PRESS_BUTTON, UNDO, SLEEP, WAKE, ADD_PAGE, REMOVE_PAGE, ADD_BUTTON_STATE, REMOVE_BUTTON_STATE",
        metavar="NAME",
    )

    parser.add_option(
        "-d",
        "--deck",
        type="int",
        dest="deck_index",
        help="the deck to be manipulated. defaults to the currently selected deck in the ui",
        metavar="INDEX",
    )
    parser.add_option(
        "-p",
        "--page",
        type="int",
        dest="page_index",
        help="the page to be manipulated. defaults to the currently active page",
        metavar="INDEX",
    )
    parser.add_option(
        "-b", "--button", type="int", dest="button_index", help="the button to be manipulated", metavar="INDEX"
    )
    parser.add_option(
        "-s", "--state", type="int", dest="state_index", help="the button state to be manipulated", metavar="INDEX"
    )
    parser.add_option(
        "--icon", type="string", dest="icon_path", help="path to an icon. used with SET_ICON", metavar="PATH"
    )
    parser.add_option(
        "--brightness",
        type="int",
        dest="brightness",
        help="brightness to set, 0-100. used with SET_BRIGHTNESS",
        metavar="VALUE",
    )
    parser.add_option(
        "--text", type="string", dest="button_text", help="button text to set. used with SET_TEXT", metavar="VALUE"
    )
    parser.add_option(
        "--write",
        type="string",
        dest="button_write",
        help="text to be written when the button is pressed. used with SET_WRITE",
        metavar="VALUE",
    )
    parser.add_option(
        "--command", type="string", dest="button_cmd", help="button command to set. used with SET_CMD", metavar="VALUE"
    )
    parser.add_option(
        "--keys", type="string", dest="button_keys", help="button keys to set. used with SET_KEYS", metavar="VALUE"
    )
    parser.add_option(
        "--alignment",
        type="string",
        dest="button_text_alignment",
        help="button text alignment. used with SET_ALIGNMENT. valid values: top, middle-top, middle, middle-bottom, bottom. "
        + "used with SET_HORIZONTAL_ALIGNMENT. valid values: left, center, right",
        metavar="VALUE",
    )
    parser.add_option(
        "--color",
        type="string",
        dest="button_color",
        help="color to set, in the format #rrggbb. used with SET_BACKGROUND_COLOR and SET_FONT_COLOR",
        metavar="VALUE",
    )
    parser.add_option(
        "--size",
        type="int",
        dest="button_font_size",
        help=f"font size to set, {MIN_FONT_SIZE}-{MAX_FONT_SIZE}. used with SET_FONT_SIZE",
        metavar="VALUE",
    )
    parser.add_option(
        "--page-action",
        type="choice",
        choices=["goto", *PAGE_ACTIONS],
        dest="page_action",
        help="how the button switches the page. used with SET_SWITCH_PAGE_ACTION. "
        + "valid values: goto (the page set in the button), next, previous, back",
        metavar="VALUE",
    )
    parser.add_option(
        "--reply",
        action="store_true",
        dest="reply",
        default=False,
        help="wait for the command, print the reply as JSON and exit with 1 if the command failed. "
        + "always on with commands that return something or change several buttons",
    )

    parser.add_option(
        "--output",
        type="string",
        dest="output_path",
        help="PNG file to write. used with GET_IMAGE",
        metavar="PATH",
    )

    parser.add_option(
        "--undoable",
        action="store_true",
        dest="undoable",
        default=False,
        help="remember the change, so that UNDO can take it back. for commands which change buttons or pages",
    )
    parser.add_option(
        "--force",
        action="store_true",
        dest="force",
        default=False,
        help="remove a page which is not empty, or undo a change even if the buttons were changed since then",
    )
    parser.add_option(
        "--toggle",
        action="store_true",
        dest="toggle",
        default=False,
        help="remove the badges if there are any. used with SET_BADGES",
    )

    options, args = parser.parse_args(sys.argv)
    data = None

    if options.action is not None:
        action_name = options.action.lower()
        if action_name == "set_page":
            if options.page_index is None:
                print("error: --page not set...")
                return
            data = {"command": "set_page", "deck": options.deck_index, "page": options.page_index}
        elif action_name == "set_brightness":
            if options.brightness is None:
                print("error: --brightness not set...")
                return
            data = {"command": "set_brightness", "deck": options.deck_index, "value": options.brightness}
        elif action_name == "set_text":
            if options.button_text is None:
                print("error: --text not set...")
                return
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": "set_text",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
                "text": options.button_text,
            }
        elif action_name == "set_write":
            if options.button_write is None:
                print("error: --write not set...")
                return
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": "set_write",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
                "write": options.button_write,
            }
        elif action_name == "set_alignment":
            if options.button_text_alignment is None:
                print("error: --alignment not set...")
                return
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": "set_alignment",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
                "alignment": options.button_text_alignment,
            }
        elif action_name == "set_cmd":
            if options.button_cmd is None:
                print("error: --command not set...")
                return
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": "set_cmd",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
                "button_cmd": options.button_cmd,
            }
        elif action_name == "set_keys":
            if options.button_keys is None:
                print("error: --keys not set...")
                return
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": "set_keys",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
                "button_keys": options.button_keys,
            }
        elif action_name == "set_icon":
            if options.icon_path is None:
                print("error: --icon not set...")
                return
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": "set_icon",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
                "icon": options.icon_path,
            }
        elif action_name == "clear_icon":
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": "clear_icon",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
            }
        elif action_name == "set_state":
            if options.button_index is None:
                print("error: --button not set...")
                return
            if options.state_index is None:
                print("error: --state not set...")
                return
            data = {
                "command": "set_state",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
                "state": options.state_index,
            }
        elif action_name in ("set_background_color", "set_font_color"):
            if options.button_color is None:
                print("error: --color not set...")
                return
            if not is_valid_color(options.button_color):
                print("error: --color must be in the format #rrggbb...")
                return
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": action_name,
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
                "color": options.button_color,
            }
        elif action_name == "set_font_size":
            if options.button_font_size is None:
                print("error: --size not set...")
                return
            if not is_valid_font_size(options.button_font_size):
                print(f"error: --size must be from {MIN_FONT_SIZE} to {MAX_FONT_SIZE}...")
                return
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": "set_font_size",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
                "size": options.button_font_size,
            }
        elif action_name in SwitchPageCommand.ACTIONS:
            data = {"command": action_name, "deck": options.deck_index}
        elif action_name == "set_switch_page_action":
            if options.page_action is None:
                print("error: --page-action not set...")
                return
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": "set_switch_page_action",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
                "action": "" if options.page_action == "goto" else options.page_action,
            }
        elif action_name == "set_horizontal_alignment":
            if options.button_text_alignment is None:
                print("error: --alignment not set...")
                return
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": "set_horizontal_alignment",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
                "alignment": options.button_text_alignment,
            }
        elif action_name in LIST_COMMANDS:
            try:
                buttons = json.load(sys.stdin)
            except ValueError as json_error:
                print(f"error: invalid JSON on stdin: {json_error}", file=sys.stderr)
                sys.exit(1)
            data = {"command": action_name, "deck": options.deck_index, LIST_COMMANDS[action_name]: buttons}
            if action_name == "set_badges":
                data["toggle"] = options.toggle
        elif action_name in ("get_button", "press_button"):
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": action_name,
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
            }
        elif action_name == "get_page":
            data = {"command": "get_page", "deck": options.deck_index, "page": options.page_index}
        elif action_name in ("sleep", "wake", "add_page"):
            data = {"command": action_name, "deck": options.deck_index}
        elif action_name == "undo":
            data = {"command": "undo", "deck": options.deck_index, "force": options.force}
        elif action_name == "remove_page":
            if options.page_index is None:
                print("error: --page not set...")
                return
            data = {
                "command": "remove_page",
                "deck": options.deck_index,
                "page": options.page_index,
                "force": options.force,
            }
        elif action_name in ("add_button_state", "remove_button_state"):
            if options.button_index is None:
                print("error: --button not set...")
                return
            data = {
                "command": action_name,
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
            }
            if action_name == "remove_button_state":
                if options.state_index is None:
                    print("error: --state not set...")
                    return
                data["state"] = options.state_index
        elif action_name == "get_image":
            if options.output_path is None:
                print("error: --output not set...")
                return
            data = {
                "command": "get_image",
                "deck": options.deck_index,
                "page": options.page_index,
                "button": options.button_index,
            }

    if data is None:
        return

    if options.undoable:
        data["undoable"] = True

    wait_for_reply = options.reply or data["command"] in ALWAYS_REPLY
    if wait_for_reply:
        data["reply"] = True

    # Connect when the command is complete, because the server handles one connection at a time
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(default_socket_path())
    write_json(sock, data)

    if wait_for_reply:
        try:
            reply = read_json(sock, REPLY_TIMEOUT_SECOND)
        except (OSError, ValueError) as reply_error:
            print(f"error: no reply: {reply_error}", file=sys.stderr)
            sys.exit(1)
        if reply is None:
            print("error: no reply, the running program may be too old", file=sys.stderr)
            sys.exit(1)
        if not reply["ok"]:
            print(f"error: {reply['error']}", file=sys.stderr)
            sys.exit(1)
        if data["command"] == "get_image":
            with open(options.output_path, "wb") as image_file:
                image_file.write(base64.b64decode(reply.pop("image")))
        print(json.dumps(reply, ensure_ascii=False))
