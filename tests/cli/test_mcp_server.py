"""Runs the MCP server as its own process with an MCP client, against the real command handling"""

import asyncio
import base64
import io
import os
import sys
import threading
from copy import deepcopy

import pytest

pytest.importorskip("mcp.server.mcpserver", reason="needs the optional package mcp")

from mcp import Client, StdioServerParameters, stdio_client  # noqa: E402
from PIL import Image  # noqa: E402

from streamdeck_ui.cli import client as client_module  # noqa: E402
from streamdeck_ui.cli.server import CLIStreamDeckServer  # noqa: E402
from streamdeck_ui.display.display_grid import DisplayGrid  # noqa: E402
from tests.common import STREAMDECK_SERIAL as SERIAL  # noqa: E402
from tests.common import create_visual_deck  # noqa: E402
from tests.gui.conftest import api_and_window, mock_classes  # noqa: E402,F401 - fixtures


@pytest.fixture
def deck(api_and_window, tmp_path, monkeypatch, qtbot):  # noqa: F811 - fixture
    main_window, api = api_and_window
    monkeypatch.setattr(client_module.tempfile, "gettempdir", lambda: str(tmp_path))
    device = create_visual_deck()
    device.key_layout.return_value = (1, 3)
    api.decks_by_serial[SERIAL] = device
    grid = DisplayGrid(threading.Lock(), device, [0, 1], lambda serial, cpu: None)
    api.display_handlers[SERIAL] = grid
    grid.set_page(0)
    grid.start()
    path = tmp_path / "streamdeck_ui.sock"
    server = CLIStreamDeckServer(api, main_window.ui)
    server.start()
    qtbot.waitUntil(path.exists)
    yield api, str(path)
    server.stop()
    server.sock.close()
    grid.stop()


def _session(qtbot, path, steps, *options):
    """Runs steps(client) in another thread, because the commands need the event loop of this one"""
    result = {}

    async def run():
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "streamdeck_ui.mcp_server", "--socket", path, *options],
            env={**os.environ},
        )
        async with Client(stdio_client(parameters)) as client:
            result["value"] = await steps(client)

    def target():
        try:
            asyncio.run(run())
        except Exception as error:
            result["error"] = error

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    qtbot.waitUntil(lambda: not thread.is_alive(), timeout=30000)
    if "error" in result:
        raise result["error"]
    return result["value"]


async def _names(client):
    return {tool.name: tool for tool in (await client.list_tools()).tools}


SAFE_TOOLS = {
    *("get_page", "get_button", "find_buttons", "render_page", "show_page"),
    *("set_appearance", "move_buttons", "copy_buttons", "clear_buttons", "undo"),
    *("add_page", "remove_page", "add_button_state", "remove_button_state", "show_button_state"),
    *("set_brightness", "sleep", "set_badges"),
}


def test_tools_that_run_programs_need_an_option(deck, qtbot):
    _, path = deck
    assert set(_session(qtbot, path, _names)) == SAFE_TOOLS

    tools = _session(qtbot, path, _names, "--allow-actions", "--allow-press")
    assert set(tools) == SAFE_TOOLS | {"set_action", "press_button"}
    for name in ("set_action", "press_button"):
        assert tools[name].meta["anthropic/requiresUserInteraction"] is True


def test_read_change_move_and_render(deck, qtbot):
    api, path = deck
    api.state[SERIAL].buttons[0][1].states[0].command = "editor --new"
    api.state[SERIAL].buttons[1][2].states = {0: type(api.state[SERIAL].buttons[1][2].states[0])()}

    async def steps(client):
        page = (await client.call_tool("get_page", {"page": 1})).structured_content
        assert (page["free_buttons"], page["current_page"]) == ([2], 0)
        assert page["buttons"][0] == {"page": 1, "button": 0, "text": "State 0"}

        found = (await client.call_tool("find_buttons", {"query": "EDITOR"})).structured_content["buttons"]
        assert [(button["page"], button["button"]) for button in found] == [(0, 1)]

        change = {"page": 0, "button": 1, "text": "Editor", "background_color": "#ff0000"}
        assert not (await client.call_tool("set_appearance", {"buttons": [change]})).is_error
        move = {"from": {"page": 0, "button": 1}, "to": {"page": 1, "button": 2}}
        assert not (await client.call_tool("move_buttons", {"moves": [move]})).is_error

        error = await client.call_tool("move_buttons", {"moves": [move]})
        assert error.is_error
        error = await client.call_tool("set_appearance", {"buttons": [{"page": 0, "button": 0, "command": "x"}]})
        assert error.is_error
        return (await client.call_tool("render_page", {"page": 1})).content[0]

    picture = _session(qtbot, path, steps)
    image = Image.open(io.BytesIO(base64.b64decode(picture.data)))
    assert (picture.mime_type, image.size) == ("image/png", (252, 90))
    assert image.getpixel((9 + 2 * 81 + 3, 12)) == (255, 0, 0)
    assert api.get_button_command(SERIAL, 1, 2) == "editor --new"
    assert api.get_button_command(SERIAL, 0, 0) == ""


def test_action_and_press_need_the_expected_command(deck, qtbot, mocker):
    api, path = deck
    popen = mocker.patch("streamdeck_ui.gui.Popen")
    place = {"page": 1, "button": 0}

    async def steps(client):
        assert (await client.call_tool("set_action", {**place, "expected_command": "x", "command": "true"})).is_error
        result = await client.call_tool("set_action", {**place, "expected_command": "", "command": "true"})
        assert not result.is_error
        assert (await client.call_tool("press_button", {**place, "expected_command": ""})).is_error
        popen.assert_not_called()
        assert not (await client.call_tool("press_button", {**place, "expected_command": "true"})).is_error

    _session(qtbot, path, steps, "--allow-actions", "--allow-press")

    popen.assert_called_once_with(["true"])


def test_every_other_tool_reaches_the_program(deck, qtbot):
    api, path = deck
    place = {"page": 0, "button": 0}
    calls = [
        ("add_button_state", place, {"state": 3, "states": [0, 1, 2, 3]}),
        ("show_button_state", {**place, "state": 1}, {}),
        ("get_button", place, None),
        ("remove_button_state", {**place, "state": 3}, {"state": 3, "states": [0, 1, 2]}),
        (
            "copy_buttons",
            {"copies": [{"from": place, "to": {"page": 1, "button": 0}}], "overwrite": True},
            {"copied": 1},
        ),
        ("clear_buttons", {"buttons": [place]}, {"cleared": 1}),
        ("add_page", {}, {"page": 2}),
        ("remove_page", {"page": 2}, {"removed": 2, "current_page": 0}),
        ("set_badges", {"badges": [{**place, "text": "3"}]}, {"badges": 1}),
        ("set_brightness", {"brightness": 30}, {"brightness": 30}),
        ("show_page", {"page": 1}, {"page": 1}),
        ("sleep", {}, {}),
        ("sleep", {"wake": True}, {}),
        ("set_action", {**place, "expected_command": "", "keys": "ctrl+t", "brightness_change": 10}, {"changed": 1}),
    ]

    async def steps(client):
        for name, arguments, expected in calls:
            result = await client.call_tool(name, arguments)
            assert not result.is_error, (name, result.content)
            assert expected is None or result.structured_content == expected, name
        for _ in range(8):
            assert not (await client.call_tool("undo", {})).is_error
        assert (await client.call_tool("undo", {})).is_error

    before = deepcopy(api.state[SERIAL].buttons)
    _session(qtbot, path, steps, "--allow-actions")
    assert api.state[SERIAL].buttons == before
