import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QToolButton

from streamdeck_ui.cli.commands import create_command
from streamdeck_ui.gui import build_device
from tests.common import STREAMDECK_SERIAL as SERIAL
from tests.common import func_gen_page


@pytest.fixture
def window(api_and_window):
    """The pages are 0, 1, 4 and 6, so page numbers and tab positions differ. 0 and 4 are in the cycle."""
    main_window, api = api_and_window
    api.dimmers[SERIAL].reset.return_value = False
    api.state[SERIAL].buttons[4] = func_gen_page()
    api.state[SERIAL].buttons[6] = func_gen_page()
    for page in (0, 4):
        api.state[SERIAL].buttons[page][0].states[0].switch_page_action = "next"
    api.state[SERIAL].buttons[0][1].states[0].switch_page = 7
    api.state[SERIAL].buttons[6][1].states[0].switch_page_action = "back"
    build_device(main_window.ui)
    return main_window, api


def _tab_page(main_window):
    return main_window.ui.pages.currentWidget().property("page_id")


def _press(api, button):
    api.streamdeck_keys.key_pressed.emit(SERIAL, button, True)


def _form_widget(main_window, name):
    form = main_window.ui.button_states.currentWidget().button_form
    return next(child for child in form.children() if child.objectName() == name)


def _select_button(qtbot, main_window, button=0):
    buttons = main_window.ui.pages.currentWidget().deck_buttons.findChildren(QToolButton)
    qtbot.mouseClick(buttons[button], Qt.LeftButton)


def test_key_press_next_wraps_around(window):
    main_window, api = window

    _press(api, 0)
    assert (api.get_page(SERIAL), _tab_page(main_window)) == (4, 4)

    _press(api, 0)
    assert (api.get_page(SERIAL), _tab_page(main_window)) == (0, 0)


def test_key_press_back_returns_to_origin(window):
    main_window, api = window
    _press(api, 0)
    api.state[SERIAL].buttons[4][1].states[0].switch_page = 7

    _press(api, 1)
    assert (api.get_page(SERIAL), _tab_page(main_window)) == (6, 6)

    _press(api, 1)
    assert (api.get_page(SERIAL), _tab_page(main_window)) == (4, 4)


def test_clicked_tab_forgets_origin(window):
    main_window, api = window
    _press(api, 0)
    api.set_page(SERIAL, 1)
    main_window.ui.pages.setCurrentIndex(3)
    assert api.get_page(SERIAL) == 6

    _press(api, 1)

    assert api.get_page(SERIAL) == 0


def test_key_press_without_cycle_shows_warning(window, mocker):
    main_window, api = window
    warning = mocker.patch("streamdeck_ui.gui.show_tray_warning_message")
    api.get_page_cycle = lambda serial: []

    _press(api, 0)

    warning.assert_called_once()
    assert api.get_page(SERIAL) == 0


def test_switch_state_still_works_together_with_switch_page(window):
    main_window, api = window
    api.state[SERIAL].buttons[0][1].states[0].switch_state = 2

    _press(api, 1)

    assert api.get_page(SERIAL) == 6
    assert api.get_button_state(SERIAL, 0, 1) == 1
    assert api.get_button_state(SERIAL, 6, 1) == 0


def test_set_page_command_selects_tab_by_page_number(window):
    main_window, api = window

    create_command({"command": "set_page", "deck": None, "page": 6}).execute(api, main_window.ui)
    assert (api.get_page(SERIAL), _tab_page(main_window)) == (6, 6)

    create_command({"command": "back"}).execute(api, main_window.ui)
    assert (api.get_page(SERIAL), _tab_page(main_window)) == (0, 0)


@pytest.mark.parametrize("command, expected", [("next_page", 4), ("previous_page", 4), ("back", 0)])
def test_page_commands(window, command, expected):
    main_window, api = window

    create_command({"command": command}).execute(api, main_window.ui)

    assert (api.get_page(SERIAL), _tab_page(main_window)) == (expected, expected)


def test_form_shows_and_changes_page_action(qtbot, window):
    main_window, api = window
    _select_button(qtbot, main_window)
    page_action = _form_widget(main_window, "page_action")
    switch_page = _form_widget(main_window, "switch_page")

    assert [page_action.itemText(i) for i in range(page_action.count())] == [
        "Go to page",
        "Next page",
        "Previous page",
        "Back",
    ]
    assert page_action.currentText() == "Next page"
    assert not switch_page.isEnabled()

    page_action.setCurrentIndex(page_action.findText("Back"))
    assert api.get_button_switch_page_action(SERIAL, 0, 0) == "back"
    assert switch_page.isEnabled()

    page_action.setCurrentIndex(page_action.findText("Previous page"))
    assert api.get_button_switch_page_action(SERIAL, 0, 0) == "previous"
    assert not switch_page.isEnabled()

    page_action.setCurrentIndex(page_action.findText("Go to page"))
    assert api.get_button_switch_page_action(SERIAL, 0, 0) == ""
    assert switch_page.isEnabled()


def test_form_is_disabled_without_selected_button(window):
    main_window, _api = window

    assert not _form_widget(main_window, "page_action").isEnabled()
    assert not _form_widget(main_window, "switch_page").isEnabled()
