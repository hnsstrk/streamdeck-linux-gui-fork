from copy import deepcopy
from unittest.mock import MagicMock

import pytest
from PIL import Image

from streamdeck_ui.api import empty_button
from streamdeck_ui.cli import commands
from streamdeck_ui.display.badge_filter import BadgeFilter
from streamdeck_ui.display.mark_filter import MarkFilter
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


def _place(page, button):
    return {"page": page, "button": button}


def _buttons(api):
    return api.state[SERIAL].buttons


def _clear(api, page, button):
    _buttons(api)[page][button] = empty_button()


def test_copy_is_independent_of_the_original(api, ui):
    _clear(api, 1, 2)

    assert _run(api, ui, "copy_buttons", copies=[{"from": _place(0, 0), "to": _place(1, 2)}]) == {"copied": 1}
    assert _buttons(api)[1][2] == _buttons(api)[0][0]

    api.set_button_text(SERIAL, 1, 2, "copy")
    assert api.get_button_text(SERIAL, 0, 0) == "State 0"


def test_copy_needs_overwrite_for_a_used_button(api, ui):
    copy = {"from": _place(0, 0), "to": _place(1, 2)}
    api.set_button_text(SERIAL, 0, 0, "new")
    with pytest.raises(ValueError, match=r"copies\[0\].*overwrite"):
        _run(api, ui, "copy_buttons", copies=[copy])

    _run(api, ui, "copy_buttons", copies=[{**copy, "overwrite": True}])
    assert api.get_button_text(SERIAL, 1, 2) == "new"


def test_clear_buttons(api, ui):
    assert _run(api, ui, "clear_buttons", buttons=[_place(0, 0), _place(1, 1)]) == {"cleared": 2}
    assert _buttons(api)[0][0] == _buttons(api)[1][1] == empty_button()
    with pytest.raises(ValueError):
        _run(api, ui, "clear_buttons", buttons=[_place(0, 1), _place(9, 1)])
    assert api.get_button_text(SERIAL, 0, 1) == "State 0"


CHANGES = [
    ("set_buttons", {"buttons": [{"page": 0, "button": 1, "text": "x", "command": "true"}]}),
    ("move_buttons", {"moves": [{"from": _place(0, 0), "to": _place(1, 2), "swap": True}]}),
    ("copy_buttons", {"copies": [{"from": _place(0, 0), "to": _place(1, 2), "overwrite": True}]}),
    ("clear_buttons", {"buttons": [_place(0, 0), _place(1, 2)]}),
    ("add_page", {}),
    ("remove_page", {"page": 0, "force": True}),
    ("remove_page", {"page": 1, "force": True}),
    ("add_button_state", {"page": 1, "button": 0}),
    ("remove_button_state", {"page": 1, "button": 0, "state": 0}),
    ("set_state", {"deck": None, "page": 0, "button": 0, "state": 2}),
]


@pytest.mark.parametrize("command, fields", CHANGES)
def test_every_change_can_be_undone(api, ui, command, fields):
    api.set_button_text(SERIAL, 1, 2, "other")
    before = deepcopy(_buttons(api))

    _run(api, ui, command, undoable=True, **fields)
    assert _buttons(api) != before
    _run(api, ui, "undo")

    assert _buttons(api) == before
    with pytest.raises(ValueError, match="nothing to undo"):
        _run(api, ui, "undo")


def test_all_changes_can_be_undone_one_after_the_other(api, ui):
    api.set_button_text(SERIAL, 1, 2, "other")
    _run(api, ui, "add_page", undoable=True)
    stages = []
    for command, fields in CHANGES[:4] + CHANGES[7:9]:
        stages.append(deepcopy(_buttons(api)))
        _run(api, ui, command, undoable=True, **fields)

    for stage in reversed(stages):
        _run(api, ui, "undo")
        assert _buttons(api) == stage


def test_undo_does_not_overwrite_later_changes(api, ui):
    _run(api, ui, "set_buttons", undoable=True, buttons=[{"page": 0, "button": 0, "text": "a"}])
    _run(api, ui, "set_buttons", buttons=[{"page": 0, "button": 1, "text": "somewhere else"}])
    _run(api, ui, "set_buttons", buttons=[{"page": 0, "button": 0, "text": "b"}])

    with pytest.raises(ValueError, match="button 0 on page 0"):
        _run(api, ui, "undo")
    assert api.get_button_text(SERIAL, 0, 0) == "b"

    _run(api, ui, "undo", force=True)
    assert api.get_button_text(SERIAL, 0, 0) == "State 0"
    assert api.get_button_text(SERIAL, 0, 1) == "somewhere else"


def test_failed_and_unchanged_commands_are_not_remembered(api, ui):
    with pytest.raises(ValueError):
        _run(api, ui, "clear_buttons", undoable=True, buttons=[_place(9, 9)])
    _run(api, ui, "set_buttons", undoable=True, buttons=[{"page": 0, "button": 0, "text": "State 0"}])
    with pytest.raises(ValueError, match="nothing to undo"):
        _run(api, ui, "undo")
    with pytest.raises(ValueError, match="cannot be undone"):
        _run(api, ui, "sleep", undoable=True)


def test_remove_page(api, ui):
    with pytest.raises(ValueError, match=r"not empty.*\[0, 1, 2\]"):
        _run(api, ui, "remove_page", page=0)
    assert _run(api, ui, "remove_page", page=0, force=True) == {"removed": 0, "current_page": 1}
    api.display_handlers[SERIAL].remove_page.assert_called_once_with(0)
    with pytest.raises(ValueError, match="last page"):
        _run(api, ui, "remove_page", page=1, force=True)
    assert _run(api, ui, "add_page") == {"page": 0}


def test_button_states(api, ui):
    assert _run(api, ui, "add_button_state", page=0, button=0) == {"state": 3, "states": [0, 1, 2, 3]}
    values = {"text": "hidden", "switch_state": 1}
    _run(api, ui, "set_buttons", buttons=[{"page": 0, "button": 0, "state": 3, **values}])
    reply = _run(api, ui, "get_button", page=0, button=0)
    assert (reply["button"]["state"], reply["states"][3]["text"], reply["states"][0]["text"]) == (
        0,
        "hidden",
        "State 0",
    )
    assert _run(api, ui, "get_page", page=0)["multi_state_buttons"] == [0, 1, 2]

    api.set_button_state(SERIAL, 0, 0, 2)
    _run(api, ui, "set_buttons", buttons=[{"page": 0, "button": 0, "state": 0, "text": "zero"}])
    assert (api.get_button_state_object(SERIAL, 0, 0, 2).text, _buttons(api)[0][0].states[0].text) == (
        "State 2",
        "zero",
    )
    _run(api, ui, "remove_button_state", page=0, button=0, state=2)
    assert (_buttons(api)[0][0].state, sorted(_buttons(api)[0][0].states)) == (0, [0, 1, 3])

    with pytest.raises(ValueError, match="switch_state"):
        _run(api, ui, "set_buttons", buttons=[{"page": 0, "button": 0, "switch_state": 3}])


def test_invalid_keys_are_rejected(api, ui):
    with pytest.raises(ValueError, match="keys"):
        _run(api, ui, "set_buttons", buttons=[{"page": 0, "button": 0, "keys": "ctrl+nonsense"}])
    _run(api, ui, "set_buttons", buttons=[{"page": 0, "button": 0, "keys": "ctrl+alt+t", "brightness_change": -10}])


def _badge_texts(api):
    """Texts of the badges that are drawn, by page and button"""
    drawn = {call.args[:2]: call.args[2] for call in api.display_handlers[SERIAL].replace.call_args_list}
    return {place: [f.text for f in filters if isinstance(f, BadgeFilter)] for place, filters in drawn.items()}


def test_badges_are_drawn_but_not_saved(api, ui):
    before = deepcopy(_buttons(api))
    badges = [{"page": 0, "button": 0, "text": "12"}, {"page": 1, "button": 2, "text": "0"}]

    assert _run(api, ui, "set_badges", badges=badges, toggle=True) == {"badges": 2}
    assert _badge_texts(api) == {(0, 0): ["12"], (1, 2): ["0"]}
    api.set_button_text(SERIAL, 0, 0, "changed")
    assert _badge_texts(api)[(0, 0)] == ["12"]
    api.set_button_text(SERIAL, 0, 0, "State 0")
    api._save_state.reset_mock()

    assert _run(api, ui, "set_badges", badges=badges, toggle=True) == {"badges": 0}
    assert _badge_texts(api) == {(0, 0): [], (1, 2): []}
    assert _buttons(api) == before
    api._save_state.assert_not_called()


def test_badge_moves_with_its_button(api, ui):
    _clear(api, 1, 2)
    _run(api, ui, "set_badges", badges=[{"page": 0, "button": 0, "text": "7"}])
    _run(api, ui, "move_buttons", moves=[{"from": _place(0, 0), "to": _place(1, 2)}])
    assert api.get_badges(SERIAL) == {(1, 2): "7"}


@pytest.mark.parametrize("text", ["", "1234567", "a\nb", 5])
def test_invalid_badges_are_rejected(api, ui, text):
    with pytest.raises(ValueError, match=r"badges\[0\]"):
        _run(api, ui, "set_badges", badges=[{"page": 0, "button": 0, "text": text}])


@pytest.mark.parametrize("text", ["0", "128", "123456"])
def test_badge_fits_on_the_button_and_leaves_the_rest(text):
    badge = BadgeFilter(text)
    badge.initialize((96, 96))
    assert badge.image.getbbox()[0] >= 0 and badge.image.getbbox()[3] <= 34
    button = Image.new("RGB", (96, 96), "#0000ff")
    image, _ = badge.transform(lambda: button.copy(), lambda _: None, True, 0)
    assert image.getpixel((2, 60)) == (0, 0, 255)


def _mark_colors(api):
    """Colors of the marks that are drawn, by page and button"""
    drawn = {call.args[:2]: call.args[2] for call in api.display_handlers[SERIAL].replace.call_args_list}
    return {place: [f.color for f in filters if isinstance(f, MarkFilter)] for place, filters in drawn.items()}


def test_marks_and_badges_are_independent(api, ui):
    before = deepcopy(_buttons(api))
    api._save_state.reset_mock()
    _run(api, ui, "set_badges", badges=[{"page": 0, "button": 0, "text": "7"}])
    assert _run(api, ui, "set_marks", marks=[{"page": 0, "button": 0, "color": "#4ade80"}]) == {"marks": 1}
    assert _mark_colors(api)[(0, 0)] == ["#4ade80"]
    assert _badge_texts(api)[(0, 0)] == ["7"]

    _run(api, ui, "set_badges", badges=[])
    assert _mark_colors(api)[(0, 0)] == ["#4ade80"]
    assert _run(api, ui, "set_marks", marks=[]) == {"marks": 0}
    assert _mark_colors(api)[(0, 0)] == []
    assert _buttons(api) == before
    api._save_state.assert_not_called()


def test_only_changed_marks_are_drawn(api, ui):
    marks = [{"page": 0, "button": 0, "color": "#4ade80"}, {"page": 1, "button": 2, "color": "#4ade80"}]
    _run(api, ui, "set_marks", marks=marks)
    api.display_handlers[SERIAL].replace.reset_mock()
    _run(api, ui, "set_marks", marks=[marks[0], {**marks[1], "color": "#3b9dff"}])
    assert _mark_colors(api) == {(1, 2): ["#3b9dff"]}


def test_mark_moves_with_its_button(api, ui):
    _clear(api, 1, 2)
    _run(api, ui, "set_marks", marks=[{"page": 0, "button": 0, "color": "#4ade80"}])
    _run(api, ui, "move_buttons", moves=[{"from": _place(0, 0), "to": _place(1, 2)}])
    assert api.get_marks(SERIAL) == {(1, 2): "#4ade80"}


@pytest.mark.parametrize("color", ["", "nonsense", None, 5])
def test_invalid_marks_are_rejected(api, ui, color):
    with pytest.raises(ValueError, match=r"marks\[0\]"):
        _run(api, ui, "set_marks", marks=[{"page": 0, "button": 0, "color": color}])


def test_mark_leaves_room_for_badge_and_text():
    mark = MarkFilter("#4ade80")
    mark.initialize((96, 96))
    left, top, right, bottom = mark.image.getbbox()
    assert right <= 12 and top >= 32 and bottom <= 76
    button = Image.new("RGB", (96, 96), "#0000ff")
    image, _ = mark.transform(lambda: button.copy(), lambda _: None, True, 0)
    # Scaling may change the color slightly
    assert image.getpixel((5, 54)) == pytest.approx((0x4A, 0xDE, 0x80), abs=4)
    assert image.getpixel((48, 48)) == (0, 0, 255)


def test_brightness_is_checked(api, ui):
    assert _run(api, ui, "set_brightness", deck=None, value=40) == {"brightness": 40}
    assert _run(api, ui, "get_page")["brightness"] == 40
    with pytest.raises(ValueError):
        _run(api, ui, "set_brightness", deck=None, value=200)
