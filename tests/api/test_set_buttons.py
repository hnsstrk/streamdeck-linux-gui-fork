import pytest

from tests.common import STREAMDECK_SERIAL as SERIAL


def _rendered(api):
    return [call.args[:2] for call in api.display_handlers[SERIAL].replace.call_args_list]


def test_many_buttons_are_saved_once_and_drawn_once_each(api_server):
    changes = {
        (page, button, None): {"text": "new", "background_color": "#cc0000", "font_size": 20, "command": "true"}
        for page in (0, 1)
        for button in range(3)
    }

    assert api_server.set_buttons(SERIAL, changes) == 6

    api_server._save_state.assert_called_once()
    assert sorted(_rendered(api_server)) == sorted(place[:2] for place in changes)
    api_server.display_handlers[SERIAL].synchronize.assert_called_once()
    assert api_server.get_button_text(SERIAL, 1, 2) == "new"
    assert api_server.get_button_command(SERIAL, 0, 0) == "true"


def test_only_changed_buttons_are_drawn(api_server):
    changes = {(0, 0, None): {"text": "State 0"}, (0, 1, None): {"text": "new"}, (0, 2, None): {"command": "true"}}

    assert api_server.set_buttons(SERIAL, changes) == 2

    assert _rendered(api_server) == [(0, 1)]


def test_nothing_is_saved_or_drawn_without_a_change(api_server):
    changes = {
        (0, 0, None): {"text": "State 0", "background_color": "#000000", "font_color": "#ffffff", "font_size": 14}
    }

    assert api_server.set_buttons(SERIAL, changes) == 0

    api_server._save_state.assert_not_called()
    api_server.display_handlers[SERIAL].replace.assert_not_called()
    api_server.display_handlers[SERIAL].synchronize.assert_not_called()


def test_hidden_page_does_not_wait_for_the_display(api_server):
    api_server.set_buttons(SERIAL, {(1, 0, None): {"text": "new"}})

    assert _rendered(api_server) == [(1, 0)]
    api_server.display_handlers[SERIAL].synchronize.assert_not_called()


def test_button_with_placeholder_is_drawn_once_when_the_cycle_changes(api_server):
    api_server.state[SERIAL].buttons[1][1].states[0].text = "{page}/{pages}"
    changes = {
        (0, 0, None): {"switch_page_action": "next"},
        (1, 0, None): {"switch_page_action": "next"},
        (0, 1, None): {"text": "{page}/{pages}", "icon": ""},
    }

    api_server.set_buttons(SERIAL, changes)

    assert sorted(_rendered(api_server)) == [(0, 1), (1, 1)]
    api_server._save_state.assert_called_once()


def test_values_are_restored_if_saving_fails(api_server):
    api_server._save_state.side_effect = ValueError("disk full")

    with pytest.raises(ValueError, match="disk full"):
        api_server.set_buttons(SERIAL, {(0, 0, None): {"text": "new"}, (0, 1, None): {"font_size": 20}})

    assert api_server.get_button_text(SERIAL, 0, 0) == "State 0"
    assert api_server.get_button_font_size(SERIAL, 0, 1) == 0
    api_server.display_handlers[SERIAL].replace.assert_not_called()


@pytest.mark.parametrize(
    "setter, default",
    [
        ("set_button_font_color", "#ffffff"),
        ("set_button_background_color", "#000000"),
        ("set_button_font_size", 14),
        ("set_button_font", "Roboto-Regular.ttf"),
    ],
)
def test_setting_the_default_again_does_not_save(api_server, setter, default):
    getattr(api_server, setter)(SERIAL, 0, 0, default)

    api_server._save_state.assert_not_called()
    api_server.display_handlers[SERIAL].replace.assert_not_called()


@pytest.mark.parametrize("page, button", [(7, 0), (-1, 0), ("0", 0), (True, 0), (0, 3), (0, -1), (0, "0"), (0, None)])
def test_check_button_rejects_missing_buttons(api_server, page, button):
    with pytest.raises(ValueError):
        api_server.check_button(SERIAL, page, button)

    assert api_server.get_pages(SERIAL) == [0, 1]


def test_check_button_rejects_missing_state_and_deck(api_server):
    api_server.check_button(SERIAL, 0, 0, 2)
    with pytest.raises(ValueError):
        api_server.check_button(SERIAL, 0, 0, 3)
    with pytest.raises(ValueError):
        api_server.check_button("other", 0, 0)


def test_reading_values_does_not_create_buttons(api_server):
    del api_server.state[SERIAL].buttons[1][2]

    values = api_server.get_button_values(SERIAL, 1, 2)

    assert (values["page"], values["button"], values["state"], values["text"]) == (1, 2, 0, "")
    assert 2 not in api_server.state[SERIAL].buttons[1]
