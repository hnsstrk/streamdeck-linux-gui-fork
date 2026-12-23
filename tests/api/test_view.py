import base64
import io
import threading
import time
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from streamdeck_ui.api import ViewButton
from streamdeck_ui.cli.commands import run_command
from streamdeck_ui.display import display_grid
from streamdeck_ui.display.display_grid import VIEW_PAGE, DisplayGrid
from streamdeck_ui.gui import handle_keypress
from tests.common import STREAMDECK_SERIAL as SERIAL
from tests.common import create_test_api_server, create_visual_deck


def _picture(color: str) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", (72, 72), color).save(data, "PNG")
    return data.getvalue()


def _entry(button, color="red", **fields):
    return {"button": button, "image": base64.b64encode(_picture(color)).decode(), **fields}


@pytest.fixture
def api():
    """An API server with a real display"""
    api = create_test_api_server()
    api.decks_by_serial[SERIAL].key_count.return_value = 3
    api.dimmers[SERIAL].asleep = False
    api.dimmers[SERIAL].reset.return_value = False
    grid = DisplayGrid(threading.Lock(), create_visual_deck(), [0, 1], lambda serial, cpu: None)
    api.display_handlers[SERIAL] = grid
    grid.set_page(0)
    grid.start()
    yield api
    api.hide_view(SERIAL)
    grid.stop()


@pytest.fixture
def ui():
    ui = MagicMock()
    ui.device_list.currentIndex.return_value = 0
    ui.device_list.itemData.side_effect = lambda index: {0: SERIAL}.get(index)
    return ui


def _run(api, ui, command, **fields):
    return run_command({"command": command, **fields}, api, ui)


def _shown(api):
    return api.display_handlers[SERIAL].current_page


def _color(api, button):
    return api.display_handlers[SERIAL].get_image(VIEW_PAGE, button).getpixel((36, 36))


def test_view_covers_the_page_and_changes_nothing(api, ui):
    assert _run(api, ui, "show_view", buttons=[_entry(1)]) == {"open": True}

    assert _shown(api) == VIEW_PAGE
    assert (_color(api, 0), _color(api, 1)) == ((0, 0, 0), (255, 0, 0))
    assert api.get_page(SERIAL) == 0
    assert api.get_pages(SERIAL) == [0, 1]
    api._save_state.assert_not_called()

    assert _run(api, ui, "hide_view") == {"closed": True}
    assert _shown(api) == 0
    assert _run(api, ui, "hide_view") == {"closed": False}


def test_renewing_draws_only_what_changed(api, ui):
    _run(api, ui, "show_view", buttons=[_entry(0), _entry(1), _entry(2)])
    with patch.object(api.display_handlers[SERIAL], "replace") as replace:
        _run(api, ui, "show_view", renew=True, buttons=[_entry(0, command="new"), _entry(1, "blue")])
    assert sorted(call.args[1] for call in replace.call_args_list) == [1, 2]
    assert api.press_view_button(SERIAL, 0) == "new"


def test_renewing_does_not_open_a_closed_view(api, ui):
    assert _run(api, ui, "show_view", renew=True, buttons=[_entry(0)]) == {"open": False}
    assert _shown(api) == 0


def test_view_closes_when_nobody_renews_it(api):
    buttons = {0: ViewButton(_picture("red"))}
    api.show_view(SERIAL, buttons, 0.4)
    time.sleep(0.25)
    api.show_view(SERIAL, buttons, 0.4)
    time.sleep(0.25)
    assert api.has_view(SERIAL)
    time.sleep(0.4)
    assert not api.has_view(SERIAL)
    assert _shown(api) == 0


@pytest.mark.parametrize("page", [0, 1])
def test_switching_the_page_closes_the_view(api, page):
    api.show_view(SERIAL, {0: ViewButton(_picture("red"))}, 10)
    api.set_page(SERIAL, page)
    assert not api.has_view(SERIAL)
    assert _shown(api) == page


def test_key_presses_only_reach_the_view(api, ui):
    for button in range(3):
        api.state[SERIAL].buttons[0][button].states[0].command = "below"
    _run(api, ui, "show_view", buttons=[_entry(0, command="jump 'a b'", close=True), _entry(1)])

    with patch("streamdeck_ui.gui.api", api), patch("streamdeck_ui.gui.Popen") as popen:
        handle_keypress(ui, SERIAL, 1, True)
        handle_keypress(ui, SERIAL, 2, True)
        popen.assert_not_called()
        assert api.has_view(SERIAL)

        handle_keypress(ui, SERIAL, 0, True)
        popen.assert_called_once_with(["jump", "a b"])
        assert not api.has_view(SERIAL)

        handle_keypress(ui, SERIAL, 1, True)
        assert popen.call_args.args[0] == ["below"]


@pytest.mark.parametrize("asleep", [True, False])
def test_view_wakes_the_deck_and_lets_it_sleep_again(api, asleep):
    dimmer = api.dimmers[SERIAL]
    dimmer.asleep = asleep
    api.show_view(SERIAL, {}, 10)
    dimmer.reset.assert_called_once()
    dimmer.sleep.assert_not_called()

    api.hide_view(SERIAL)
    assert dimmer.sleep.called is asleep


def test_unplugging_drops_the_view(api):
    api.show_view(SERIAL, {}, 10)
    api.decks_map_id_to_serial = {"id": SERIAL}
    api._cleanup("id", SERIAL)
    assert not api.has_view(SERIAL)


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"buttons": {}}, "list"),
        ({"buttons": [], "timeout": 0}, "timeout"),
        ({"buttons": [], "timeout": True}, "timeout"),
        ({"buttons": [{"button": 0}]}, r"buttons\[0\].*image"),
        ({"buttons": [_entry(3)]}, "does not exist"),
        ({"buttons": [_entry(0), _entry(0)]}, r"buttons\[1\].*twice"),
        ({"buttons": [{"button": 0, "image": "AAAA"}]}, r"buttons\[0\]"),
        ({"buttons": [_entry(0, command="'")]}, r"buttons\[0\]"),
        ({"buttons": [_entry(0, close=1)]}, "close"),
    ],
)
def test_invalid_views_are_rejected(api, ui, fields, message):
    with pytest.raises(ValueError, match=message):
        _run(api, ui, "show_view", **fields)
    assert not api.has_view(SERIAL)


def test_frame_cache_is_limited(api):
    """Every new picture would stay in memory otherwise, while a view is renewed for hours"""
    converted = []

    def convert(_deck, image):
        converted.append(image.getpixel((36, 36)))
        return b"frame"

    with (
        patch.object(display_grid, "MAX_CACHED_FRAMES", 2),
        patch.object(display_grid.PILHelper, "to_native_format", convert),
    ):
        for color in ("red", "blue", "lime", "red"):
            api.show_view(SERIAL, {0: ViewButton(_picture(color))}, 10)
            api.display_handlers[SERIAL].synchronize()
    assert converted.count((255, 0, 0)) == 2
