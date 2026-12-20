from unittest.mock import MagicMock

import pytest

from streamdeck_ui.cli import commands
from tests.common import STREAMDECK_SERIAL as SERIAL
from tests.common import create_test_api_server


@pytest.fixture
def api():
    return create_test_api_server()


@pytest.fixture
def ui():
    ui = MagicMock()
    ui.device_list.currentIndex.return_value = 0
    ui.device_list.itemData.side_effect = lambda index: {0: SERIAL}.get(index)
    return ui


def _run(api, ui, command, **fields):
    return commands.run_command({"command": command, **fields}, api, ui)


def test_set_buttons_sets_every_field(api, ui, tmp_path):
    icon = tmp_path / "icon.png"
    icon.touch()
    values = {
        "icon": str(icon),
        "text": "a",
        "background_color": "#112233",
        "font_color": "#445566",
        "font_size": 20,
        "text_vertical_align": "top",
        "text_horizontal_align": "left",
        "command": "true",
        "switch_page": 2,
        "switch_page_action": "back",
    }

    # the icon is only a path here
    api._update_button_filters = MagicMock()
    result = _run(api, ui, "set_buttons", buttons=[{"page": 1, "button": 2, **values}])

    assert result == {"changed": 1}
    button = _run(api, ui, "get_button", page=1, button=2)["button"]
    assert {field: button[field] for field in values} == values


def test_set_buttons_merges_entries_and_defaults_to_the_current_page(api, ui):
    buttons = [{"button": 0, "text": "a"}, {"page": None, "button": 0, "font_size": 20}, {"button": 0, "text": "b"}]

    assert _run(api, ui, "set_buttons", buttons=buttons) == {"changed": 1}

    assert api.get_button_text(SERIAL, 0, 0) == "b"
    assert api.get_button_font_size(SERIAL, 0, 0) == 20
    api._save_state.assert_called_once()
    api.display_handlers[SERIAL].replace.assert_called_once()


@pytest.mark.parametrize(
    "entry, error",
    [
        ({"page": 9, "button": 0, "text": "x"}, "page"),
        ({"page": 0, "button": 99, "text": "x"}, "button"),
        ({"page": 0, "text": "x"}, "button"),
        ({"page": 0, "button": 1, "text": 5}, "text"),
        ({"page": 0, "button": 1, "icon": "/does/not/exist.png"}, "icon"),
        ({"page": 0, "button": 1, "background_color": "red"}, "background_color"),
        ({"page": 0, "button": 1, "font_color": None}, "font_color"),
        ({"page": 0, "button": 1, "font_size": 5}, "font_size"),
        ({"page": 0, "button": 1, "text_vertical_align": "left"}, "text_vertical_align"),
        ({"page": 0, "button": 1, "text_horizontal_align": "top"}, "text_horizontal_align"),
        ({"page": 0, "button": 1, "command": ["true"]}, "command"),
        ({"page": 0, "button": 1, "switch_page": 9}, "switch_page"),
        ({"page": 0, "button": 1, "switch_page": True}, "switch_page"),
        ({"page": 0, "button": 1, "switch_page_action": "sideways"}, "switch_page_action"),
        ({"page": 0, "button": 1, "colour": "#000000"}, "colour"),
        ("text", "object"),
    ],
)
def test_set_buttons_changes_nothing_if_one_entry_is_invalid(api, ui, entry, error):
    buttons = [{"page": 0, "button": 0, "text": "new"}, entry]

    with pytest.raises(ValueError, match=rf"buttons\[1\].*{error}"):
        _run(api, ui, "set_buttons", buttons=buttons)

    assert api.get_button_text(SERIAL, 0, 0) == "State 0"
    assert api.get_pages(SERIAL) == [0, 1]
    api._save_state.assert_not_called()
    api.display_handlers[SERIAL].replace.assert_not_called()


@pytest.mark.parametrize("buttons", [None, {}, "text"])
def test_set_buttons_needs_a_list(api, ui, buttons):
    with pytest.raises(ValueError):
        _run(api, ui, "set_buttons", buttons=buttons)


def test_empty_values_reset_to_the_default(api, ui):
    state = api.get_button_state_object(SERIAL, 0, 0, 0)
    state.font_color, state.background_color, state.font_size, state.icon = "#111111", "#222222", 20, "/icon.png"

    values = {"font_color": "", "background_color": "", "font_size": 0, "icon": ""}
    _run(api, ui, "set_buttons", buttons=[{"button": 0, **values}])

    assert (state.font_color, state.background_color, state.font_size, state.icon) == ("", "", 0, "")


def test_get_button_returns_stored_values(api, ui):
    api.set_button_text(SERIAL, 0, 1, "{page}")
    api.set_button_state(SERIAL, 0, 1, 2)
    api.set_button_text(SERIAL, 0, 1, "Grüße {page}")

    button = _run(api, ui, "get_button", button=1)["button"]

    assert button == {
        "page": 0,
        "button": 1,
        "state": 2,
        "text": "Grüße {page}",
        "icon": "",
        "keys": "",
        "write": "",
        "command": "",
        "switch_page": 0,
        "switch_page_action": "",
        "switch_state": 0,
        "brightness_change": 0,
        "text_vertical_align": "",
        "text_horizontal_align": "",
        "font": "",
        "font_color": "",
        "font_size": 0,
        "background_color": "",
    }


def test_get_page(api, ui):
    api.state[SERIAL].buttons[1][0].states[0].switch_page_action = "next"

    result = _run(api, ui, "get_page", page=1)

    assert (result["page"], result["current_page"], result["pages"], result["page_cycle"]) == (1, 0, [0, 1], [1])
    assert [button["button"] for button in result["buttons"]] == [0, 1, 2]
    assert result["buttons"][0] == _run(api, ui, "get_button", page=1, button=0)["button"]
    assert SERIAL not in repr(result)


def test_set_horizontal_alignment(api, ui):
    _run(api, ui, "set_horizontal_alignment", page=0, button=0, alignment="left")
    assert api.get_button_text_horizontal_align(SERIAL, 0, 0) == "left"

    _run(api, ui, "set_horizontal_alignment", button=0, alignment="")
    assert api.get_button_text_horizontal_align(SERIAL, 0, 0) == ""

    with pytest.raises(ValueError):
        _run(api, ui, "set_horizontal_alignment", button=0, alignment="top")


@pytest.mark.parametrize(
    "command, fields",
    [
        ("set_text", {"text": "x"}),
        ("set_alignment", {"alignment": "top"}),
        ("set_write", {"write": "x"}),
        ("set_cmd", {"button_cmd": "x"}),
        ("set_keys", {"button_keys": "x"}),
        ("set_icon", {"icon": "x"}),
        ("clear_icon", {}),
        ("set_state", {"state": 1}),
        ("set_background_color", {"color": "#112233"}),
        ("set_font_color", {"color": "#112233"}),
        ("set_font_size", {"size": 20}),
        ("set_horizontal_alignment", {"alignment": "left"}),
        ("set_switch_page_action", {"action": "next"}),
    ],
)
def test_commands_do_not_create_missing_pages(api, ui, command, fields):
    with pytest.raises(ValueError, match="page"):
        _run(api, ui, command, deck=None, page=9, button=0, **fields)

    assert api.get_pages(SERIAL) == [0, 1]
    api._save_state.assert_not_called()


@pytest.mark.parametrize(
    "cfg, error",
    [
        ({"command": "set_page", "deck": None, "page": 9}, "page"),
        ({"command": "set_state", "deck": None, "page": 0, "button": 0, "state": 9}, "state"),
        ({"command": "next_page", "deck": 3}, "deck"),
        ({"command": "dance"}, "unknown command"),
        ({"command": "set_text", "deck": None, "page": 0, "button": 0}, "missing.*text"),
        ({}, "missing.*command"),
        ([], "object"),
    ],
)
def test_run_command_reports_errors(api, ui, cfg, error):
    with pytest.raises(ValueError, match=error):
        commands.run_command(cfg, api, ui)


def test_commands_without_deck_are_rejected(api, ui):
    ui.device_list.itemData.side_effect = lambda index: None

    with pytest.raises(ValueError, match="no Stream Deck"):
        _run(api, ui, "get_page")


def test_page_commands_return_the_page(api, ui):
    for page in (0, 1):
        api.state[SERIAL].buttons[page][0].states[0].switch_page_action = "next"

    assert _run(api, ui, "next_page") == {"page": 1}
    assert _run(api, ui, "set_page", deck=None, page=0) == {"page": 0}
