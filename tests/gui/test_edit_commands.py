from copy import deepcopy

from streamdeck_ui import gui
from streamdeck_ui.cli.commands import run_command
from tests.common import STREAMDECK_SERIAL as SERIAL


def _tabs(ui):
    return [ui.pages.widget(index).property("page_id") for index in range(ui.pages.count())]


def test_window_follows_added_and_removed_pages(api_and_window):
    main_window, api = api_and_window
    ui = main_window.ui
    before = deepcopy(api.state[SERIAL].buttons)
    pages = _tabs(ui)

    new = run_command({"command": "add_page", "undoable": True}, api, ui)["page"]
    assert _tabs(ui) == sorted([*pages, new])
    run_command({"command": "undo"}, api, ui)
    assert _tabs(ui) == pages

    # A selected button on the page must not be used afterwards
    gui.selected_button = gui.main_window.ui.pages.currentWidget().findChildren(gui.DraggableButton)[0]
    current = api.get_page(SERIAL)
    run_command({"command": "remove_page", "page": current, "force": True, "undoable": True}, api, ui)
    assert _tabs(ui) == [page for page in pages if page != current]
    assert ui.pages.currentWidget().property("page_id") == api.get_page(SERIAL)
    assert gui.selected_button is None

    run_command({"command": "undo"}, api, ui)
    assert _tabs(ui) == pages
    assert api.state[SERIAL].buttons == before


def test_badges_update_the_window(api_and_window):
    main_window, api = api_and_window
    badge = {"page": 0, "button": 0, "text": "5"}
    assert run_command({"command": "set_badges", "badges": [badge]}, api, main_window.ui) == {"badges": 1}
