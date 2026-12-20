import pytest

from streamdeck_ui.model import ButtonMultiState, ButtonState, DeckState
from tests.common import create_test_api_server

SERIAL = "DL4XXXXXX"


def _page(**fields) -> dict:
    return {0: ButtonMultiState(state=0, states={0: ButtonState(**fields)})}


@pytest.fixture
def api():
    """A deck with gaps in the page numbers. The pages 0, 2 and 7 take part in the cycle."""
    server = create_test_api_server()
    server.state = {
        SERIAL: DeckState(
            buttons={
                7: _page(switch_page_action="next"),
                0: _page(switch_page_action="next"),
                2: _page(switch_page_action="previous"),
                3: _page(switch_page_action="back", switch_page=3),
                9: _page(switch_page=1),
            }
        )
    }
    # done when a deck is attached
    server._page_numbers[SERIAL] = server._calculate_page_numbers(SERIAL)
    return server


def test_page_cycle_contains_only_pages_with_next_or_previous(api):
    assert api.get_page_cycle(SERIAL) == [0, 2, 7]


def test_page_cycle_considers_every_button_state(api):
    api.state[SERIAL].buttons[9][0].states[1] = ButtonState(switch_page_action="next")

    assert api.get_page_cycle(SERIAL) == [0, 2, 7, 9]


@pytest.mark.parametrize(
    "start, action, expected",
    [
        (0, "next", 2),
        (2, "next", 7),
        (7, "next", 0),
        (0, "previous", 7),
        (7, "previous", 2),
        # a page outside of the cycle continues at its neighbours
        (3, "next", 7),
        (3, "previous", 2),
        (9, "next", 0),
        (9, "previous", 7),
    ],
)
def test_next_and_previous_wrap_around_and_skip_gaps(api, start, action, expected):
    api.state[SERIAL].page = start

    assert api.switch_page(SERIAL, action) == expected
    assert api.get_page(SERIAL) == expected


@pytest.mark.parametrize("action", ["next", "previous", "back"])
def test_page_action_without_cycle_is_rejected(api, action):
    api.state[SERIAL].buttons = {0: _page(), 1: _page()}

    with pytest.raises(ValueError, match="no page"):
        api.switch_page(SERIAL, action)

    assert api.get_page(SERIAL) == 0


def test_back_returns_over_two_levels(api):
    api.state[SERIAL].page = 2
    api.switch_page(SERIAL, "", 4)
    api.set_page(SERIAL, 9)

    assert api.switch_page(SERIAL, "back", 1) == 3
    assert api.switch_page(SERIAL, "back", 1) == 2
    # the origin is used up, so the fallback applies
    assert api.switch_page(SERIAL, "back", 8) == 7


def test_jumping_back_by_hand_does_not_build_a_loop(api):
    api.set_page(SERIAL, 3)
    api.set_page(SERIAL, 9)
    api.set_page(SERIAL, 3)

    assert api.switch_page(SERIAL, "back") == 0


@pytest.mark.parametrize("fallback, expected", [(8, 7), (0, 0), (99, 0)])
def test_back_without_origin_uses_fallback(api, fallback, expected):
    api.state[SERIAL].page = 9

    assert api.switch_page(SERIAL, "back", fallback) == expected


def test_fallback_outside_of_the_cycle_is_not_remembered(api):
    api.state[SERIAL].page = 9
    api.switch_page(SERIAL, "back", 4)

    assert api.switch_page(SERIAL, "back") == 0


def test_page_in_cycle_forgets_origin(api):
    api.state[SERIAL].page = 2
    api.set_page(SERIAL, 3)
    api.set_page(SERIAL, 7)
    api.state[SERIAL].page = 9

    assert api.switch_page(SERIAL, "back") == 0


def test_removed_page_is_no_origin(api):
    api.state[SERIAL].page = 2
    api.set_page(SERIAL, 3)
    api.set_page(SERIAL, 9)
    api.remove_page(SERIAL, 3)

    assert api.switch_page(SERIAL, "back") == 2


def test_go_to_missing_page_is_rejected(api):
    with pytest.raises(ValueError, match="the page 99 does not exist"):
        api.switch_page(SERIAL, "", 99)

    assert api.get_page(SERIAL) == 0


def test_origin_is_kept_in_memory_only(api):
    api.set_page(SERIAL, 3)

    assert "origin" not in repr(api.state[SERIAL])


@pytest.mark.parametrize("action", ["next", "previous", "back", ""])
def test_button_switch_page_action(api, action):
    api.state[SERIAL].buttons[9][0].states[0].switch_page_action = "" if action else "next"

    api.set_button_switch_page_action(SERIAL, 9, 0, action)

    assert api.get_button_switch_page_action(SERIAL, 9, 0) == action
    api._save_state.assert_called_once()


def test_button_switch_page_action_rejects_unknown_value(api):
    with pytest.raises(ValueError):
        api.set_button_switch_page_action(SERIAL, 9, 0, "sideways")

    api._save_state.assert_not_called()


@pytest.fixture
def rendered(api, mock_filters):
    """Returns the texts which were rendered since the last call"""
    text_filter = mock_filters["streamdeck_ui.api.TextFilter"]

    def _rendered():
        texts = sorted(call.args[0] for call in text_filter.call_args_list)
        text_filter.reset_mock()
        return texts

    return _rendered


def test_placeholders_are_replaced_when_rendered(api, rendered):
    api.set_button_text(SERIAL, 2, 0, "{page}/{pages} {other}")

    assert rendered() == ["2/3 {other}"]
    assert api.get_button_text(SERIAL, 2, 0) == "{page}/{pages} {other}"


def test_placeholders_outside_of_the_cycle_count_all_pages(api, rendered):
    api.set_button_text(SERIAL, 9, 0, "{page}/{pages}")

    assert rendered() == ["5/5"]


def test_placeholders_are_rendered_again_when_the_cycle_changes(api, rendered):
    for page in (0, 2, 3):
        api.set_button_text(SERIAL, page, 0, "{page}/{pages}")
    rendered()

    api.set_button_switch_page_action(SERIAL, 9, 0, "next")

    # page 3 counts all pages, its numbers are the same as before
    assert rendered() == ["1/4", "2/4"]

    # previous instead of next does not change the cycle
    api.set_button_switch_page_action(SERIAL, 9, 0, "previous")
    assert rendered() == []


def test_placeholders_are_rendered_again_when_pages_change(api, rendered):
    api.set_button_text(SERIAL, 3, 0, "{page}/{pages}")
    api.set_button_text(SERIAL, 7, 0, "{page}/{pages}")
    assert rendered() == ["3/3", "3/5"]

    api.remove_page(SERIAL, 2)
    assert rendered() == ["2/2", "2/4"]

    assert api.add_new_page(SERIAL) == 1
    assert rendered() == ["3/5"]


def test_placeholders_follow_removed_button_state(api, rendered):
    state = api.add_new_button_state(SERIAL, 9, 0)
    api.set_button_state(SERIAL, 9, 0, state)
    api.set_button_switch_page_action(SERIAL, 9, 0, "next")
    api.set_button_text(SERIAL, 0, 0, "{page}/{pages}")
    assert rendered() == ["1/4"]

    api.remove_button_state(SERIAL, 9, 0, state)

    assert rendered() == ["1/3"]
