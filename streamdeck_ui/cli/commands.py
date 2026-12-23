import base64
import io
import os
import re
import shlex
import typing as tp
from copy import deepcopy

from streamdeck_ui.api import StreamDeckServer, ViewButton, empty_button, is_empty
from streamdeck_ui.display.picture_filter import PictureFilter
from streamdeck_ui.model import (
    PAGE_ACTION_BACK,
    PAGE_ACTION_NEXT,
    PAGE_ACTION_PREVIOUS,
    PAGE_ACTIONS,
)
from streamdeck_ui.modules.keyboard import parse_keys_as_keycodes
from streamdeck_ui.ui_main import Ui_MainWindow

MIN_FONT_SIZE = 6
MAX_FONT_SIZE = 72
VERTICAL_ALIGNMENTS = ("", "top", "middle-top", "middle", "middle-bottom", "bottom")
HORIZONTAL_ALIGNMENTS = ("", "left", "center", "right")


def is_valid_color(color: tp.Any) -> bool:
    return isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color) is not None


def is_valid_font_size(size: tp.Any) -> bool:
    return isinstance(size, int) and MIN_FONT_SIZE <= size <= MAX_FONT_SIZE


def is_existing_file(path: tp.Any) -> bool:
    return isinstance(path, str) and os.path.isfile(os.path.expanduser(path))


def is_valid_keys(keys: tp.Any) -> bool:
    if not isinstance(keys, str):
        return False
    try:
        parse_keys_as_keycodes(keys)
    except Exception:
        return False
    return True


MAX_BADGE_LENGTH = 6


# The fields of set_buttons, how to check them and the description of valid values. They have the same names as in
# the configuration file. The value for "not set" is valid too, so values of get_button can be written back.
BUTTON_FIELDS: tp.Dict[str, tp.Tuple[tp.Callable[[tp.Any], bool], str]] = {
    "icon": (lambda value: value == "" or is_existing_file(value), "an existing file or empty"),
    "text": (lambda value: isinstance(value, str), "a string"),
    "background_color": (lambda value: value == "" or is_valid_color(value), "in the format #rrggbb or empty"),
    "font_color": (lambda value: value == "" or is_valid_color(value), "in the format #rrggbb or empty"),
    "font_size": (
        lambda value: type(value) is int and (value == 0 or is_valid_font_size(value)),
        f"an integer from {MIN_FONT_SIZE} to {MAX_FONT_SIZE} or 0",
    ),
    "text_vertical_align": (
        lambda value: value in VERTICAL_ALIGNMENTS,
        "empty, top, middle-top, middle, middle-bottom or bottom",
    ),
    "text_horizontal_align": (lambda value: value in HORIZONTAL_ALIGNMENTS, "empty, left, center or right"),
    "command": (lambda value: isinstance(value, str), "a string"),
    "keys": (is_valid_keys, "valid key names like ctrl+alt+t, or empty"),
    "write": (lambda value: isinstance(value, str), "a string"),
    "brightness_change": (
        lambda value: type(value) is int and -100 <= value <= 100,
        "an integer from -100 to 100",
    ),
    "switch_state": (lambda value: type(value) is int, "an integer"),
    "switch_page": (lambda value: type(value) is int, "an integer"),
    "switch_page_action": (lambda value: value in ("", *PAGE_ACTIONS), "empty, next, previous or back"),
}


class Command(tp.Protocol):
    def execute(self, api: StreamDeckServer, ui: tp.Any) -> tp.Optional[dict]:
        """Runs the command. The returned values are part of the reply."""


def select_page_tab(ui, page: int) -> None:
    """Selects the tab of a page. Tab positions and page numbers differ if pages were removed."""
    for tab_index in range(ui.pages.count()):
        if ui.pages.widget(tab_index).property("page_id") == page:
            ui.pages.setCurrentIndex(tab_index)
            break


def get_deck_id(ui, deck_index: tp.Optional[int]) -> str:
    """Returns the serial number of a deck, or of the selected deck if there is no index"""
    deck_id = ui.device_list.itemData(ui.device_list.currentIndex() if deck_index is None else deck_index)
    if deck_id is None:
        raise ValueError("no Stream Deck attached" if deck_index is None else f"the deck {deck_index} does not exist")
    return deck_id


class SetPageCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]

    def execute(self, api: StreamDeckServer, ui):
        selected_deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        deck_id = selected_deck_id
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        api.check_page(deck_id, self.page_index)
        if api.get_page(deck_id) != self.page_index:
            api.set_page(deck_id, self.page_index)
            if deck_id == selected_deck_id:
                select_page_tab(ui, self.page_index)
        return {"page": self.page_index}


class SwitchPageCommand:
    ACTIONS = {"next_page": PAGE_ACTION_NEXT, "previous_page": PAGE_ACTION_PREVIOUS, "back": PAGE_ACTION_BACK}

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.action = self.ACTIONS[cfg["command"]]

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        page = api.switch_page(deck_id, self.action)
        if deck_id == get_deck_id(ui, None):
            select_page_tab(ui, page)
        return {"page": page}


class SetButtonSwitchPageActionCommand:
    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.page_index = cfg.get("page")
        self.button_index = cfg["button"]
        self.action = cfg["action"]

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        page = api.get_page(deck_id) if self.page_index is None else self.page_index
        api.check_button(deck_id, page, self.button_index)
        api.set_button_switch_page_action(deck_id, page, self.button_index, self.action)


class SetButtonsCommand:
    """Sets fields of many buttons. Everything is checked before the first button is changed."""

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.buttons = cfg["buttons"]
        if not isinstance(self.buttons, list):
            raise ValueError("buttons must be a list")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        changes: tp.Dict[tp.Tuple[int, int, tp.Optional[int]], dict] = {}
        for index, entry in enumerate(self.buttons):
            try:
                page, button, state, values = self._check_entry(api, deck_id, entry)
            except ValueError as error:
                raise ValueError(f"buttons[{index}]: {error}") from error
            changes.setdefault((page, button, state), {}).update(values)
        return {"changed": api.set_buttons(deck_id, changes)}

    @staticmethod
    def _check_entry(api: StreamDeckServer, deck_id: str, entry: tp.Any) -> tp.Tuple[int, int, int, dict]:
        if not isinstance(entry, dict):
            raise ValueError("must be an object")
        values = {field: value for field, value in entry.items() if field not in ("page", "button", "state")}
        page = entry.get("page")
        if page is None:
            page = api.get_page(deck_id)
        button = entry.get("button")
        state = entry.get("state")
        api.check_button(deck_id, page, button, state)  # type: ignore [arg-type]
        if state is None:
            state = api.get_button_state(deck_id, page, button)  # type: ignore [arg-type]
        for field, value in values.items():
            if field not in BUTTON_FIELDS:
                raise ValueError(f"unknown field {field!r}")
            is_valid, description = BUTTON_FIELDS[field]
            if not is_valid(value):
                raise ValueError(f"{field} must be {description}: {value!r}")
        switch_page = values.get("switch_page")
        if switch_page and switch_page - 1 not in api.get_pages(deck_id):
            raise ValueError(f"switch_page must be 0 or the number of an existing page: {switch_page}")
        switch_state = values.get("switch_state")
        if switch_state and switch_state - 1 not in api.get_button_states(deck_id, page, button):  # type: ignore
            raise ValueError(f"switch_state must be 0 or the number of an existing button state: {switch_state}")
        return page, button, state, values  # type: ignore [return-value]


class GetButtonCommand:
    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.page_index = cfg.get("page")
        self.button_index = cfg["button"]

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        page = api.get_page(deck_id) if self.page_index is None else self.page_index
        api.check_button(deck_id, page, self.button_index)
        states = sorted(api.get_button_copy(deck_id, page, self.button_index).states)
        return {
            "button": api.get_button_values(deck_id, page, self.button_index),
            "states": [api.get_button_values(deck_id, page, self.button_index, state) for state in states],
        }


class GetPageCommand:
    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.page_index = cfg.get("page")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        page = api.get_page(deck_id) if self.page_index is None else self.page_index
        api.check_page(deck_id, page)
        return {
            "page": page,
            "current_page": api.get_page(deck_id),
            "pages": api.get_pages(deck_id),
            "page_cycle": api.get_page_cycle(deck_id),
            "brightness": api.get_brightness(deck_id),
            "badges": len(api.get_badges(deck_id)),
            "multi_state_buttons": [
                button
                for button in range(api.decks_by_serial[deck_id].key_count())
                if len(api.get_button_copy(deck_id, page, button).states) > 1
            ],
            "buttons": [
                api.get_button_values(deck_id, page, button)
                for button in range(api.decks_by_serial[deck_id].key_count())
            ],
        }


class MoveButtonsCommand:
    """Moves complete buttons, also to other pages. Everything is checked before the first button is moved."""

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.moves = cfg["moves"]
        if not isinstance(self.moves, list):
            raise ValueError("moves must be a list")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        moves = []
        for index, entry in enumerate(self.moves):
            try:
                moves.append(self._check_entry(api, deck_id, entry))
            except ValueError as error:
                raise ValueError(f"moves[{index}]: {error}") from error
        api.move_buttons(deck_id, moves)
        if deck_id == get_deck_id(ui, None):
            ui.reload_buttons()
        return {"moved": len(moves)}

    @staticmethod
    def _check_entry(api: StreamDeckServer, deck_id: str, entry: tp.Any) -> tp.Tuple[tp.Any, tp.Any, bool]:
        if not isinstance(entry, dict):
            raise ValueError("must be an object")
        unknown = set(entry) - {"from", "to", "swap"}
        if unknown:
            raise ValueError(f"unknown field {min(unknown)!r}")
        swap = entry.get("swap", False)
        if not isinstance(swap, bool):
            raise ValueError(f"swap must be true or false: {swap!r}")
        source, target = (check_place(api, deck_id, entry.get(name), name) for name in ("from", "to"))
        return source, target, swap


def check_place(api: StreamDeckServer, deck_id: str, place: tp.Any, name: str) -> tp.Tuple[int, int]:
    if not isinstance(place, dict) or set(place) != {"page", "button"}:
        raise ValueError(f"{name} must be an object with page and button")
    api.check_button(deck_id, place["page"], place["button"])
    return place["page"], place["button"]


def reload_window(ui, deck_id: str) -> None:
    if deck_id == get_deck_id(ui, None):
        ui.reload_buttons()


class CopyButtonsCommand:
    """Copies complete buttons, also to other pages"""

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.copies = cfg["copies"]
        if not isinstance(self.copies, list):
            raise ValueError("copies must be a list")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        new: tp.Dict[tp.Tuple[int, int], tp.Any] = {}
        for index, entry in enumerate(self.copies):
            try:
                if not isinstance(entry, dict) or not {"from", "to"} <= set(entry) <= {"from", "to", "overwrite"}:
                    raise ValueError("must be an object with from, to and optionally overwrite")
                source = check_place(api, deck_id, entry["from"], "from")
                target = check_place(api, deck_id, entry["to"], "to")
                overwrite = entry.get("overwrite", False)
                if not isinstance(overwrite, bool):
                    raise ValueError(f"overwrite must be true or false: {overwrite!r}")
                if not overwrite and not is_empty(new.get(target) or api.get_button_copy(deck_id, *target)):
                    raise ValueError(f"the button {target[1]} on page {target[0]} is not empty, set overwrite")
            except ValueError as error:
                raise ValueError(f"copies[{index}]: {error}") from error
            new[target] = api.get_button_copy(deck_id, *source)
        api.place_buttons(deck_id, new)
        reload_window(ui, deck_id)
        return {"copied": len(self.copies)}


class ClearButtonsCommand:
    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.buttons = cfg["buttons"]
        if not isinstance(self.buttons, list):
            raise ValueError("buttons must be a list")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        places = {check_place(api, deck_id, place, f"buttons[{index}]") for index, place in enumerate(self.buttons)}
        api.place_buttons(deck_id, {place: empty_button() for place in places})
        reload_window(ui, deck_id)
        return {"cleared": len(places)}


class AddPageCommand:
    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        page = min(set(range(len(api.get_pages(deck_id)) + 1)) - set(api.get_pages(deck_id)))
        buttons = {button: empty_button() for button in range(api.decks_by_serial[deck_id].key_count())}
        api.change_pages(deck_id, add={page: buttons})
        if deck_id == get_deck_id(ui, None):
            ui.reload_pages()
        return {"page": page}


class RemovePageCommand:
    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.page_index = cfg["page"]
        self.force = cfg.get("force", False)

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        api.check_page(deck_id, self.page_index)
        if self.force is not True:
            used = [
                button
                for button in sorted(api.state[deck_id].buttons[self.page_index])
                if not is_empty(api.get_button_copy(deck_id, self.page_index, button))
            ]
            if used:
                raise ValueError(f"the page {self.page_index} is not empty, set force to remove it: buttons {used}")
        api.change_pages(deck_id, remove=[self.page_index])
        if deck_id == get_deck_id(ui, None):
            ui.reload_pages()
        return {"removed": self.page_index, "current_page": api.get_page(deck_id)}


class ChangeStatesCommand:
    """Adds or removes a button state"""

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.page_index = cfg.get("page")
        self.button_index = cfg["button"]
        self.state_index = cfg["state"] if cfg["command"] == "remove_button_state" else None

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        page = api.get_page(deck_id) if self.page_index is None else self.page_index
        api.check_button(deck_id, page, self.button_index, self.state_index)
        button = api.get_button_copy(deck_id, page, self.button_index)
        if self.state_index is None:
            state = min(set(range(len(button.states) + 1)) - set(button.states))
            button.states[state] = type(button.states[button.state])()
        else:
            if len(button.states) == 1:
                raise ValueError("the last button state cannot be removed")
            state = self.state_index
            del button.states[state]
            if button.state == state:
                button.state = min(button.states)
        api.place_buttons(deck_id, {(page, self.button_index): button})
        reload_window(ui, deck_id)
        return {"state": state, "states": sorted(button.states)}


class SetBadgesCommand:
    """Shows short texts on buttons without changing the buttons"""

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.badges = cfg["badges"]
        self.toggle = cfg.get("toggle", False)
        if not isinstance(self.badges, list):
            raise ValueError("badges must be a list")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        badges = {}
        for index, entry in enumerate(self.badges):
            try:
                if not isinstance(entry, dict) or set(entry) != {"page", "button", "text"}:
                    raise ValueError("must be an object with page, button and text")
                api.check_button(deck_id, entry["page"], entry["button"])
                text = entry["text"]
                if not isinstance(text, str) or not 0 < len(text) <= MAX_BADGE_LENGTH or not text.isprintable():
                    raise ValueError(f"text must have 1 to {MAX_BADGE_LENGTH} characters in one line: {text!r}")
            except ValueError as error:
                raise ValueError(f"badges[{index}]: {error}") from error
            badges[(entry["page"], entry["button"])] = text
        if self.toggle is True and api.get_badges(deck_id):
            badges = {}
        api.set_badges(deck_id, badges)
        if deck_id == get_deck_id(ui, None):
            ui.redraw_buttons()
        return {"badges": len(badges)}


class SetMarksCommand:
    """Shows colored bars on buttons without changing the buttons"""

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.marks = cfg["marks"]
        if not isinstance(self.marks, list):
            raise ValueError("marks must be a list")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        marks = {}
        for index, entry in enumerate(self.marks):
            try:
                if not isinstance(entry, dict) or set(entry) != {"page", "button", "color"}:
                    raise ValueError("must be an object with page, button and color")
                api.check_button(deck_id, entry["page"], entry["button"])
                color = entry["color"]
                if not color or not is_valid_color(color):
                    raise ValueError(f"invalid color: {color!r}")
            except ValueError as error:
                raise ValueError(f"marks[{index}]: {error}") from error
            marks[(entry["page"], entry["button"])] = color
        api.set_marks(deck_id, marks)
        if deck_id == get_deck_id(ui, None):
            ui.redraw_buttons()
        return {"marks": len(marks)}


class ShowViewCommand:
    """Covers the current page with finished pictures. The view is never saved and closes by itself when the program
    that shows it stops renewing it."""

    MAX_TIMEOUT_SECOND = 3600

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.buttons = cfg["buttons"]
        self.timeout = cfg.get("timeout", 10)
        self.renew = cfg.get("renew") is True
        if not isinstance(self.buttons, list):
            raise ValueError("buttons must be a list")
        if type(self.timeout) not in (int, float) or not 0 < self.timeout <= self.MAX_TIMEOUT_SECOND:
            raise ValueError(f"timeout must be a number of seconds up to {self.MAX_TIMEOUT_SECOND}: {self.timeout!r}")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        if self.renew and not api.has_view(deck_id):
            # It was closed on the deck in the meantime and must not come back
            return {"open": False}
        buttons: tp.Dict[int, ViewButton] = {}
        for index, entry in enumerate(self.buttons):
            try:
                button = self._place(api, deck_id, entry, buttons)
                buttons[button] = self._button(entry)
            except (ValueError, OSError) as error:
                raise ValueError(f"buttons[{index}]: {error}") from error
        api.show_view(deck_id, buttons, self.timeout)
        return {"open": True}

    @staticmethod
    def _place(api: StreamDeckServer, deck_id: str, entry, used) -> int:
        if not isinstance(entry, dict) or not {"button", "image"} <= set(entry) <= {
            "button",
            "image",
            "command",
            "close",
        }:
            raise ValueError("must be an object with button, image and optionally command and close")
        button = entry["button"]
        if type(button) is not int or not 0 <= button < api.decks_by_serial[deck_id].key_count():
            raise ValueError(f"the button {button!r} does not exist")
        if button in used:
            raise ValueError(f"the button {button} is there twice")
        return button

    @staticmethod
    def _button(entry) -> ViewButton:
        image, command, close = entry["image"], entry.get("command", ""), entry.get("close", False)
        if not isinstance(image, str) or not isinstance(command, str) or type(close) is not bool:
            raise ValueError("image and command must be texts, close must be true or false")
        shlex.split(command)
        data = base64.b64decode(image, validate=True)
        PictureFilter(data)
        return ViewButton(data, command, close)


class HideViewCommand:
    """Shows the page below a view again"""

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")

    def execute(self, api: StreamDeckServer, ui):
        return {"closed": api.hide_view(get_deck_id(ui, self.deck_index))}


class SleepCommand:
    """Switches the display off, or on again"""

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.sleep = cfg["command"] == "sleep"

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        if self.sleep:
            api.sleep(deck_id)
        else:
            api.reset_dimmer(deck_id)


class UndoCommand:
    """Takes back the last command that was sent with undoable"""

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.force = cfg.get("force", False)

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        step = api.undo(deck_id, self.force is True)
        if deck_id == get_deck_id(ui, None):
            if step.added_pages or step.removed_pages:
                ui.reload_pages()
            else:
                ui.reload_buttons()
        return {
            "buttons": [{"page": page, "button": button} for page, button in sorted(step.buttons)],
            "restored_pages": sorted(step.removed_pages),
            "removed_pages": sorted(step.added_pages),
        }


class GetImageCommand:
    """Returns how a page or a button looks, as a PNG image encoded with base64"""

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.page_index = cfg.get("page")
        self.button_index = cfg.get("button")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        page = api.get_page(deck_id) if self.page_index is None else self.page_index
        if self.button_index is None:
            api.check_page(deck_id, page)
        else:
            api.check_button(deck_id, page, self.button_index)
        image = api.render_image(deck_id, page, self.button_index)
        data = io.BytesIO()
        image.save(data, "PNG")
        return {
            "page": page,
            "width": image.width,
            "height": image.height,
            "image": base64.b64encode(data.getvalue()).decode(),
        }


class PressButtonCommand:
    """Does what a key press does. The button does not have to be on the current page."""

    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.page_index = cfg.get("page")
        self.button_index = cfg["button"]
        self.expected_command = cfg.get("expected_command")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        page = api.get_page(deck_id) if self.page_index is None else self.page_index
        api.check_button(deck_id, page, self.button_index)
        command = api.get_button_values(deck_id, page, self.button_index)["command"]
        if self.expected_command is not None and self.expected_command != command:
            raise ValueError("the button has another command than expected, nothing was pressed")
        # A key press on a dimmed deck only wakes it up, but this one is always meant for the button
        api.reset_dimmer(deck_id)
        ui.press_button(deck_id, page, self.button_index)
        return {"page": page, "button": self.button_index}


class SetButtonStateCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]
        self.button_index = cfg["button"]
        self.button_state_index = cfg["state"]

    def execute(self, api: StreamDeckServer, ui: Ui_MainWindow):
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        page_id = api.get_page(deck_id) if self.page_index is None else self.page_index
        api.check_button(deck_id, page_id, self.button_index, self.button_state_index)
        if api.get_button_state(deck_id, page_id, self.button_index) == self.button_state_index:
            return
        api.set_button_state(deck_id, page_id, self.button_index, self.button_state_index)
        # The tabs belong to the selected button, which may be another one
        target = {
            "deck_id": deck_id,
            "page_id": page_id,
            "button_id": self.button_index,
            "button_state_id": self.button_state_index,
        }
        for tab_index in range(ui.button_states.count()):
            tab = ui.button_states.widget(tab_index)
            if all(tab.property(name) == value for name, value in target.items()):
                ui.button_states.setCurrentIndex(tab_index)
                break
        ui.redraw_button(self.button_index)  # type: ignore [attr-defined]


class SetBrightnessCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.brightness = cfg["value"]

    def execute(self, api: StreamDeckServer, ui):
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        if type(self.brightness) is not int or not 0 <= self.brightness <= 100:
            raise ValueError(f"the brightness must be an integer from 0 to 100: {self.brightness!r}")
        api.reset_dimmer(deck_id)
        api.set_brightness(deck_id, self.brightness)
        return {"brightness": self.brightness}


class SetButtonTextCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]
        self.button_index = cfg["button"]
        self.button_text = cfg["text"]

    def execute(self, api: StreamDeckServer, ui):
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        if self.page_index is None:
            self.page_index = api.get_page(deck_id)
        api.check_button(deck_id, self.page_index, self.button_index)
        api.set_button_text(deck_id, self.page_index, self.button_index, self.button_text)


class SetButtonTextAlignmentCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]
        self.button_index = cfg["button"]
        self.button_text_alignment = cfg["alignment"]

    def execute(self, api: StreamDeckServer, ui):
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        if self.page_index is None:
            self.page_index = api.get_page(deck_id)
        api.check_button(deck_id, self.page_index, self.button_index)
        api.set_button_text_vertical_align(deck_id, self.page_index, self.button_index, self.button_text_alignment)


class SetButtonTextHorizontalAlignmentCommand:
    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.page_index = cfg.get("page")
        self.button_index = cfg["button"]
        self.alignment = cfg["alignment"]
        if self.alignment not in HORIZONTAL_ALIGNMENTS:
            raise ValueError(f"alignment must be empty, left, center or right: {self.alignment!r}")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        page = api.get_page(deck_id) if self.page_index is None else self.page_index
        api.check_button(deck_id, page, self.button_index)
        api.set_button_text_horizontal_align(deck_id, page, self.button_index, self.alignment)


class SetButtonWriteCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]
        self.button_index = cfg["button"]
        self.button_write = cfg["write"]

    def execute(self, api: StreamDeckServer, ui):
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        if self.page_index is None:
            self.page_index = api.get_page(deck_id)
        api.check_button(deck_id, self.page_index, self.button_index)
        api.set_button_write(deck_id, self.page_index, self.button_index, self.button_write)


class SetButtonCmdCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]
        self.button_index = cfg["button"]
        self.button_cmd = cfg["button_cmd"]

    def execute(self, api: StreamDeckServer, ui):
        print(self.button_cmd)
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        if self.page_index is None:
            self.page_index = api.get_page(deck_id)
        api.check_button(deck_id, self.page_index, self.button_index)
        api.set_button_command(deck_id, self.page_index, self.button_index, self.button_cmd)


class SetButtonKeysCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]
        self.button_index = cfg["button"]
        self.button_keys = cfg["button_keys"]

    def execute(self, api: StreamDeckServer, ui):
        print(self.button_keys)
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        if self.page_index is None:
            self.page_index = api.get_page(deck_id)
        api.check_button(deck_id, self.page_index, self.button_index)
        api.set_button_keys(deck_id, self.page_index, self.button_index, self.button_keys)


class SetButtonIconCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]
        self.button_index = cfg["button"]
        self.icon_path = cfg["icon"]

    def execute(self, api: StreamDeckServer, ui):
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        if self.page_index is None:
            self.page_index = api.get_page(deck_id)
        api.check_button(deck_id, self.page_index, self.button_index)
        api.set_button_icon(deck_id, self.page_index, self.button_index, self.icon_path)


class ClearButtonIconCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]
        self.button_index = cfg["button"]

    def execute(self, api: StreamDeckServer, ui):
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        if self.page_index is None:
            self.page_index = api.get_page(deck_id)
        api.check_button(deck_id, self.page_index, self.button_index)
        api.set_button_icon(deck_id, self.page_index, self.button_index, "")


class SetButtonBackgroundColorCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]
        self.button_index = cfg["button"]
        self.button_background_color = cfg["color"]
        # the api saves the value before it is rendered, so reject invalid values here
        if not is_valid_color(self.button_background_color):
            raise ValueError(f"color must be in the format #rrggbb: {self.button_background_color!r}")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        if self.page_index is None:
            self.page_index = api.get_page(deck_id)
        api.check_button(deck_id, self.page_index, self.button_index)
        api.set_button_background_color(deck_id, self.page_index, self.button_index, self.button_background_color)


class SetButtonFontColorCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]
        self.button_index = cfg["button"]
        self.button_font_color = cfg["color"]
        # the api saves the value before it is rendered, so reject invalid values here
        if not is_valid_color(self.button_font_color):
            raise ValueError(f"color must be in the format #rrggbb: {self.button_font_color!r}")

    def execute(self, api: StreamDeckServer, ui):
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        if self.page_index is None:
            self.page_index = api.get_page(deck_id)
        api.check_button(deck_id, self.page_index, self.button_index)
        api.set_button_font_color(deck_id, self.page_index, self.button_index, self.button_font_color)


class SetButtonFontSizeCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.page_index = cfg["page"]
        self.button_index = cfg["button"]
        self.button_font_size = cfg["size"]
        # the api saves the value before it is rendered, so reject invalid values here
        if not is_valid_font_size(self.button_font_size):
            raise ValueError(
                f"font size must be an integer from {MIN_FONT_SIZE} to {MAX_FONT_SIZE}: {self.button_font_size!r}"
            )

    def execute(self, api: StreamDeckServer, ui):
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        if self.page_index is None:
            self.page_index = api.get_page(deck_id)
        api.check_button(deck_id, self.page_index, self.button_index)
        api.set_button_font_size(deck_id, self.page_index, self.button_index, self.button_font_size)


COMMANDS: tp.Dict[str, tp.Callable[[dict], Command]] = {
    "move_buttons": MoveButtonsCommand,
    "copy_buttons": CopyButtonsCommand,
    "clear_buttons": ClearButtonsCommand,
    "add_page": AddPageCommand,
    "remove_page": RemovePageCommand,
    "add_button_state": ChangeStatesCommand,
    "remove_button_state": ChangeStatesCommand,
    "set_badges": SetBadgesCommand,
    "set_marks": SetMarksCommand,
    "show_view": ShowViewCommand,
    "hide_view": HideViewCommand,
    "sleep": SleepCommand,
    "wake": SleepCommand,
    "undo": UndoCommand,
    "get_image": GetImageCommand,
    "press_button": PressButtonCommand,
}

UNDOABLE = {
    "set_buttons",
    "move_buttons",
    "copy_buttons",
    "clear_buttons",
    "add_page",
    "remove_page",
    "add_button_state",
    "remove_button_state",
    "set_state",
}


def create_command(cfg: dict) -> tp.Optional[Command]:
    if cfg["command"] in COMMANDS:
        return COMMANDS[cfg["command"]](cfg)
    if cfg["command"] == "set_page":
        return SetPageCommand(cfg)
    elif cfg["command"] in SwitchPageCommand.ACTIONS:
        return SwitchPageCommand(cfg)
    elif cfg["command"] == "set_switch_page_action":
        return SetButtonSwitchPageActionCommand(cfg)
    elif cfg["command"] == "set_buttons":
        return SetButtonsCommand(cfg)
    elif cfg["command"] == "get_button":
        return GetButtonCommand(cfg)
    elif cfg["command"] == "get_page":
        return GetPageCommand(cfg)
    elif cfg["command"] == "set_horizontal_alignment":
        return SetButtonTextHorizontalAlignmentCommand(cfg)
    elif cfg["command"] == "set_brightness":
        return SetBrightnessCommand(cfg)
    elif cfg["command"] == "set_text":
        return SetButtonTextCommand(cfg)
    elif cfg["command"] == "set_alignment":
        return SetButtonTextAlignmentCommand(cfg)
    elif cfg["command"] == "set_write":
        return SetButtonWriteCommand(cfg)
    elif cfg["command"] == "set_cmd":
        return SetButtonCmdCommand(cfg)
    elif cfg["command"] == "set_keys":
        return SetButtonKeysCommand(cfg)
    elif cfg["command"] == "set_icon":
        return SetButtonIconCommand(cfg)
    elif cfg["command"] == "clear_icon":
        return ClearButtonIconCommand(cfg)
    elif cfg["command"] == "set_state":
        return SetButtonStateCommand(cfg)
    elif cfg["command"] == "set_background_color":
        return SetButtonBackgroundColorCommand(cfg)
    elif cfg["command"] == "set_font_color":
        return SetButtonFontColorCommand(cfg)
    elif cfg["command"] == "set_font_size":
        return SetButtonFontSizeCommand(cfg)
    return None


def run_command(cfg: tp.Any, api: StreamDeckServer, ui) -> dict:
    """Creates and runs a command. Returns the values for the reply."""
    if not isinstance(cfg, dict):
        raise ValueError("the command must be a JSON object")
    try:
        command = create_command(cfg)
    except KeyError as error:
        raise ValueError(f"missing field {error}") from error
    if command is None:
        raise ValueError(f"unknown command {cfg['command']!r}")
    if cfg.get("undoable") is not True:
        return command.execute(api, ui) or {}
    if cfg["command"] not in UNDOABLE:
        raise ValueError(f"{cfg['command']} cannot be undone")
    deck_id = get_deck_id(ui, cfg.get("deck"))
    before = deepcopy(api.state[deck_id].buttons)
    result = command.execute(api, ui) or {}
    api.remember_for_undo(deck_id, before)
    return result
