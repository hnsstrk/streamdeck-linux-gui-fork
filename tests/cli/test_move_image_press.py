import base64
import io
import threading
from copy import deepcopy
from unittest.mock import MagicMock

import pytest
from PIL import Image

from streamdeck_ui.cli import commands
from streamdeck_ui.display.background_color_filter import BackgroundColorFilter
from streamdeck_ui.display.display_grid import DisplayGrid
from streamdeck_ui.model import ButtonMultiState, ButtonState
from tests.common import STREAMDECK_SERIAL as SERIAL
from tests.common import create_test_api_server, create_visual_deck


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


def _place(page, button):
    return {"page": page, "button": button}


def _clear(api, page, button):
    api.state[SERIAL].buttons[page][button] = ButtonMultiState(states={0: ButtonState()})


def test_move_button_to_another_page_keeps_all_states(api, ui):
    _clear(api, 1, 2)
    button = api.state[SERIAL].buttons[0][0]
    button.state = 1
    button.states[2].command = "true"
    before = deepcopy(button)

    assert _run(api, ui, "move_buttons", moves=[{"from": _place(0, 0), "to": _place(1, 2)}]) == {"moved": 1}

    assert api.state[SERIAL].buttons[1][2] == before
    assert api.state[SERIAL].buttons[0][0] == ButtonMultiState(states={0: ButtonState()})
    api._save_state.assert_called_once()
    drawn = {call.args[:2] for call in api.display_handlers[SERIAL].replace.call_args_list}
    assert drawn == {(0, 0), (1, 2)}
    ui.reload_buttons.assert_called_once()


def test_move_to_a_button_which_was_never_used(api, ui):
    del api.state[SERIAL].buttons[1][2]

    _run(api, ui, "move_buttons", moves=[{"from": _place(0, 0), "to": _place(1, 2)}])

    assert api.get_button_text(SERIAL, 1, 2) == "State 0"


def test_move_to_a_button_which_only_has_a_text_alignment(api, ui):
    _clear(api, 1, 2)
    api.state[SERIAL].buttons[1][2].states[0].text_vertical_align = "bottom"

    _run(api, ui, "move_buttons", moves=[{"from": _place(0, 0), "to": _place(1, 2)}])

    assert api.get_button_text(SERIAL, 1, 2) == "State 0"


def test_moves_run_one_after_the_other(api, ui):
    for button, text in enumerate("abc"):
        api.state[SERIAL].buttons[0][button].states[0].text = text
    _clear(api, 1, 0)
    moves = [
        {"from": _place(0, 0), "to": _place(1, 0)},
        {"from": _place(0, 1), "to": _place(0, 0)},
        {"from": _place(0, 0), "to": _place(0, 2), "swap": True},
    ]

    _run(api, ui, "move_buttons", moves=moves)

    assert [api.get_button_text(SERIAL, 0, button) for button in range(3)] == ["c", "", "b"]
    assert api.get_button_text(SERIAL, 1, 0) == "a"


@pytest.mark.parametrize(
    "move, error",
    [
        ({"from": _place(0, 0), "to": _place(1, 0)}, "not empty"),
        ({"from": _place(0, 0), "to": _place(9, 0)}, "page"),
        ({"from": _place(0, 99), "to": _place(1, 0)}, "button"),
        ({"from": _place(0, 0)}, "to must be"),
        ({"from": _place(0, 0), "to": _place(1, 0), "swap": 1}, "swap"),
        ({"from": _place(0, 0), "to": _place(1, 0), "copy": True}, "copy"),
        ("0/0", "object"),
    ],
)
def test_move_changes_nothing_if_one_move_is_invalid(api, ui, move, error):
    _clear(api, 1, 1)
    before = deepcopy(api.state)

    with pytest.raises(ValueError, match=rf"moves\[1\].*{error}"):
        _run(api, ui, "move_buttons", moves=[{"from": _place(0, 1), "to": _place(1, 1)}, move])

    assert api.state == before
    api._save_state.assert_not_called()


def test_move_is_undone_if_it_cannot_be_saved(api, ui):
    del api.state[SERIAL].buttons[1][2]
    before = deepcopy(api.state)
    api._save_state.side_effect = OSError("disk full")

    with pytest.raises(OSError):
        _run(api, ui, "move_buttons", moves=[{"from": _place(0, 0), "to": _place(1, 2)}])

    assert api.state == before


@pytest.fixture
def visible_api(api):
    """An api with a real DisplayGrid which shows page 0"""
    deck = create_visual_deck()
    deck.key_layout.return_value = (1, 3)
    grid = DisplayGrid(threading.Lock(), deck, [0, 1], lambda serial, cpu: None)
    api.decks_by_serial[SERIAL] = deck
    api.display_handlers[SERIAL] = grid
    grid.set_page(0)
    grid.start()
    yield api
    grid.stop()


def _decode(reply) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(reply["image"])))


def test_get_image_draws_a_page_that_was_never_shown(visible_api, ui):
    grid = visible_api.display_handlers[SERIAL]
    grid.replace(1, 2, [BackgroundColorFilter("#ff0000")])
    assert grid.get_image(1, 2) is None

    reply = _run(visible_api, ui, "get_image", page=1)

    image = _decode(reply)
    assert image.size == (reply["width"], reply["height"]) == (252, 90)
    assert image.getpixel((9 + 2 * 81 + 36, 45)) == (255, 0, 0)
    assert image.getpixel((45, 45)) == (0, 0, 0)
    assert visible_api.get_page(SERIAL) == 0


def test_get_image_of_one_button_after_a_change(visible_api, ui):
    grid = visible_api.display_handlers[SERIAL]
    for color, pixel in (("#ff0000", (255, 0, 0)), ("#0000ff", (0, 0, 255))):
        grid.replace(1, 0, [BackgroundColorFilter(color)])
        image = _decode(_run(visible_api, ui, "get_image", page=1, button=0))
        assert (image.size, image.getpixel((5, 5))) == ((72, 72), pixel)


@pytest.mark.parametrize("fields", [{"page": 9}, {"page": 0, "button": 99}])
def test_get_image_rejects_missing_places(api, ui, fields):
    with pytest.raises(ValueError):
        _run(api, ui, "get_image", **fields)


def test_press_button_checks_the_expected_command(api, ui):
    api.state[SERIAL].buttons[1][0].states[0].command = "true"

    with pytest.raises(ValueError, match="nothing was pressed"):
        _run(api, ui, "press_button", page=1, button=0, expected_command="false")
    ui.press_button.assert_not_called()

    _run(api, ui, "press_button", page=1, button=0, expected_command="true")
    ui.press_button.assert_called_once_with(SERIAL, 1, 0)
