from unittest.mock import patch

from streamdeck_ui.cli.commands import run_command
from streamdeck_ui.gui import handle_keypress
from tests.common import STREAMDECK_SERIAL as SERIAL


def test_command_and_key_press_do_the_same(api_and_window):
    main_window, api = api_and_window
    api.dimmers[SERIAL].reset.return_value = False
    api.state[SERIAL].buttons[0][1].states[0].command = "program --option 'a b'"

    with patch("streamdeck_ui.gui.Popen") as popen:
        handle_keypress(main_window.ui, SERIAL, 1, True)
        run_command({"command": "press_button", "page": 0, "button": 1}, api, main_window.ui)

    assert [call.args[0] for call in popen.call_args_list] == [["program", "--option", "a b"]] * 2


def test_command_works_on_a_dimmed_deck(api_and_window):
    main_window, api = api_and_window
    api.dimmers[SERIAL].reset.return_value = True
    api.state[SERIAL].buttons[0][1].states[0].command = "program"

    with patch("streamdeck_ui.gui.Popen") as popen:
        handle_keypress(main_window.ui, SERIAL, 1, True)
        popen.assert_not_called()
        run_command({"command": "press_button", "button": 1}, api, main_window.ui)

    popen.assert_called_once()


def test_move_updates_the_selected_button(api_and_window):
    main_window, api = api_and_window
    move = {"from": {"page": 0, "button": 0}, "to": {"page": 1, "button": 0}, "swap": True}

    assert run_command({"command": "move_buttons", "moves": [move]}, api, main_window.ui) == {"moved": 1}
