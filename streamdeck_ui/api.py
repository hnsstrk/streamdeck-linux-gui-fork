"""Defines the Python API for interacting with the StreamDeck Configuration UI"""

import os
import threading
from copy import deepcopy
from dataclasses import asdict, dataclass
from functools import partial
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple, Union

from PIL import Image
from PIL.ImageQt import ImageQt
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage, QPixmap
from StreamDeck.Devices import StreamDeck
from StreamDeck.Transport.Transport import TransportError

from streamdeck_ui.config import (
    DEFAULT_BACKGROUND_COLOR,
    DEFAULT_FONT,
    DEFAULT_FONT_COLOR,
    DEFAULT_FONT_SIZE,
    FONTS_PATH,
    STATE_FILE,
    read_state_from_config,
    write_state_to_config,
)
from streamdeck_ui.dimmer import Dimmer
from streamdeck_ui.display.background_color_filter import BackgroundColorFilter
from streamdeck_ui.display.badge_filter import BadgeFilter
from streamdeck_ui.display.display_grid import VIEW_PAGE, DisplayGrid
from streamdeck_ui.display.filter import Filter
from streamdeck_ui.display.image_filter import ImageFilter
from streamdeck_ui.display.mark_filter import MarkFilter
from streamdeck_ui.display.picture_filter import PictureFilter
from streamdeck_ui.display.text_filter import TextFilter
from streamdeck_ui.logger import logger
from streamdeck_ui.model import (
    CONTENT_FIELDS,
    PAGE_ACTION_BACK,
    PAGE_ACTION_NEXT,
    PAGE_ACTIONS,
    ButtonMultiState,
    ButtonState,
    DeckState,
)
from streamdeck_ui.stream_deck_monitor import StreamDeckMonitor

STORED_DEFAULTS: Dict[str, Tuple[Union[str, int], Union[str, int]]] = {
    "font_color": (DEFAULT_FONT_COLOR, ""),
    "background_color": (DEFAULT_BACKGROUND_COLOR, ""),
    "font_size": (DEFAULT_FONT_SIZE, 0),
}
"Default values and what is stored instead, to not pollute .streamdeck_ui.json with entries of the default value"

INVISIBLE_FIELDS = {
    "command",
    "switch_page",
    "switch_page_action",
    "switch_state",
    "keys",
    "write",
    "brightness_change",
}
"Fields of set_buttons which don't change how the button looks"


def _stored_value(field: str, value: Any) -> Any:
    default, stored_default = STORED_DEFAULTS.get(field, (None, None))
    return stored_default if value == default else value


class KeySignalEmitter(QObject):
    key_pressed = Signal(str, int, bool)


class StreamDeckSignalEmitter(QObject):
    attached = Signal(dict)
    "A signal that is raised whenever a new StreamDeck is attached."
    detached = Signal(str)
    "A signal that is raised whenever a StreamDeck is detached. "
    cpu_changed = Signal(str, int)


def empty_button() -> ButtonMultiState:
    return ButtonMultiState(states={0: ButtonState()})


def is_empty(button: ButtonMultiState) -> bool:
    """Returns whether a button shows nothing and does nothing"""
    return not any(getattr(state, field) for state in button.states.values() for field in CONTENT_FIELDS)


MAX_UNDO_STEPS = 20


@dataclass
class UndoStep:
    buttons: Dict[Tuple[int, int], Tuple[ButtonMultiState, ButtonMultiState]]
    """The buttons before and after the change, by page and button"""
    removed_pages: Set[int]
    """Pages which the change removed"""
    added_pages: Set[int]
    """Pages which the change added"""


@dataclass
class ViewButton:
    """A button of a view: a finished picture, and what a key press does"""

    image: bytes
    command: str = ""
    close: bool = False
    "Whether a key press closes the view"


@dataclass
class View:
    buttons: Dict[int, ViewButton]
    was_asleep: bool
    timer: Optional[threading.Timer] = None


class StreamDeckServer:
    """A StreamDeckServer represents the core server logic for interacting and
    managing multiple Stream Decks.
    """

    decks_by_serial: Dict[str, StreamDeck.StreamDeck] = {}
    "Lookup with serial number -> StreamDeck"

    decks_map_id_to_serial: Dict[str, str] = {}
    "Lookup with device.id -> serial number"

    state: Dict[str, DeckState] = {}
    "The data structure holding configuration for all Stream Decks by serial number"

    key_event_lock: threading.Lock
    "Lock to serialize key press events"

    lock: threading.Lock = threading.Lock()
    "Lock to coordinate polling, updates etc to Stream Decks"

    display_handlers: Dict[str, DisplayGrid] = {}
    "Lookup with serial number for each Stream Deck display handler"

    dimmers: Dict[str, Dimmer] = {}
    "Lookup with serial number for each Stream Deck dimmer"

    monitor: Optional[StreamDeckMonitor] = None
    "Monitors for Stream Deck(s) attached to the computer"

    plugevents = StreamDeckSignalEmitter()
    "Use the connect method on the attached and detached methods to subscribe"

    streamdeck_keys = KeySignalEmitter()
    "Use the connect method on the key_pressed signal to subscribe"

    def __init__(self) -> None:
        self.decks_by_serial: Dict[str, StreamDeck.StreamDeck] = {}

        # REVIEW: Should we use the same lock as the display? What exactly
        # are we protecting? The UI is signaled via message passing.
        self.key_event_lock = threading.Lock()
        self.display_handlers: Dict[str, DisplayGrid] = {}

        self.lock: threading.Lock = threading.Lock()
        self.dimmers: Dict[str, Dimmer] = {}

        # REVIEW: Should we just create one signal emitter for
        # plug events and key signals?
        self.streamdeck_keys = KeySignalEmitter()
        self.plugevents = StreamDeckSignalEmitter()

        self._page_origins: Dict[str, List[int]] = {}
        "Pages to go back to, by serial number. Only kept in memory"
        self._page_numbers: Dict[str, Dict[int, Tuple[int, int]]] = {}
        "Values of the {page} and {pages} placeholders at the last rendering, by serial number and page"
        self._badges: Dict[str, Dict[Tuple[int, int], str]] = {}
        "Badges by serial number, page and button. Only kept in memory"

        self._marks: Dict[str, Dict[Tuple[int, int], str]] = {}
        "Colors of the marks by serial number, page and button. Only kept in memory"
        self._undo_steps: Dict[str, List[UndoStep]] = {}

        self._views: Dict[str, View] = {}
        "Views by serial number. A view covers the current page until it is closed. Only kept in memory"
        self._view_lock = threading.RLock()
        "A view can also be closed by its timer, which runs in a thread"

    def stop_dimmer(self, serial_number: str) -> None:
        """Stops the dimmer for the given Stream Deck

        :param serial_number: The Stream Deck serial number.
        :type serial_number: str
        """
        self.dimmers[serial_number].stop()

    def reset_dimmer(self, serial_number: str) -> bool:
        """Resets the dimmer for the given Stream Deck. This means the display
        will not be dimmed and the timer starts. Reloads configuration.

        Args:
            serial_number (str): The Stream Deck serial number
        Returns:
            bool: Returns True if the dimmer had to be reset (i.e. woken up), False otherwise.
        """
        self.dimmers[serial_number].brightness = self.get_brightness(serial_number)
        self.dimmers[serial_number].brightness_dimmed = self.get_brightness_dimmed(serial_number)
        return self.dimmers[serial_number].reset()

    def toggle_dimmers(self):
        """If at least one Deck is still "on", all will be dimmed off. Otherwise,
        toggles displays on.
        """
        at_least_one = False
        for _serial_number, dimmer in self.dimmers.items():
            if not dimmer.dimmed:
                at_least_one = True
                break

        for _serial_number, dimmer in self.dimmers.items():
            if at_least_one:
                dimmer.dim()
            else:
                dimmer.dim(True)

    def _cpu_usage_callback(self, serial_number: str, cpu_usage: int):
        """An internal method that takes emits a signal on a QObject.

        :param serial_number: The Stream Deck serial number
        :type serial_number: str
        :param cpu_usage: The current CPU usage
        :type cpu_usage: int
        """
        self.plugevents.cpu_changed.emit(serial_number, cpu_usage)

    def _key_change_callback(self, serial_number: str, _deck: StreamDeck.StreamDeck, key: int, state: bool) -> None:
        """Callback whenever a key is pressed.

        Stream Deck key events fire on a background thread. Emit a signal
        to bring it back to UI thread, so we can use Qt objects for timers etc.
        Since multiple keys could fire simultaneously, we need to protect
        shared state with a lock
        """
        with self.key_event_lock:
            self.display_handlers[serial_number].set_keypress(key, state)
            self.streamdeck_keys.key_pressed.emit(serial_number, key, state)

    def get_display_timeout(self, serial_number: str) -> int:
        """Returns the amount of time in seconds before the display gets dimmed."""
        if serial_number not in self.state:
            return 0
        return self.state[serial_number].display_timeout

    def set_display_timeout(self, serial_number: str, timeout: int) -> None:
        """Sets the amount of time in seconds before the display gets dimmed."""
        if serial_number not in self.state:
            return

        if self.state[serial_number].display_timeout == timeout:
            return

        self.state[serial_number].display_timeout = timeout
        self.dimmers[serial_number].timeout = timeout

        self._save_state()

    def _save_state(self):
        self.export_config(STATE_FILE)

    def open_config(self, config_file: str):
        self.state = read_state_from_config(config_file)
        self._page_origins.clear()

    def import_config(self, config_file: str) -> None:
        self.stop()
        self.open_config(config_file)
        self._save_state()
        self.start()

    def export_config(self, output_file: str) -> None:
        write_state_to_config(output_file, self.state)

    def _on_steam_deck_attached(self, streamdeck_id: str, streamdeck: StreamDeck):
        streamdeck.open()
        streamdeck.reset()
        serial_number = streamdeck.get_serial_number()

        self.decks_map_id_to_serial[streamdeck_id] = serial_number
        self.decks_by_serial[serial_number] = streamdeck

        self.set_default_state(serial_number, streamdeck.deck_type())
        self._initialize_stream_deck_page_state(serial_number, 0, streamdeck.key_count())

        streamdeck.set_key_callback(partial(self._key_change_callback, serial_number))
        self._update_streamdeck_filters(serial_number)

        self.dimmers[serial_number] = Dimmer(
            self.get_display_timeout(serial_number),
            self.get_brightness(serial_number),
            self.get_brightness_dimmed(serial_number),
            lambda brightness: self.decks_by_serial[serial_number].set_brightness(brightness),
        )
        self.dimmers[serial_number].reset()

        self.plugevents.attached.emit(
            {
                "id": streamdeck_id,
                "serial_number": serial_number,
                "type": streamdeck.deck_type(),
                "layout": streamdeck.key_layout(),
            }
        )

    def set_default_state(self, serial_number: str, deck_type: str):
        if serial_number in self.state:
            return
        elif deck_type in self.state:
            logger.info(f"no configuration found for {serial_number}, use generic configuration for type: {deck_type}.")
            self.state[serial_number] = deepcopy(self.state[deck_type])

    def _initialize_stream_deck_page_state(self, serial_number: str, page: int, key_count: int):
        """Initializes the state for the given serial number. This allocates
        buttons and pages based on the layout.

        :param serial_number: The Stream Deck serial number
        :type serial_number: str
        :param page: The page of the Stream Deck
        :type page: int
        :param key_count: The total number of buttons on the Stream Deck
        :type key_count: int
        """
        self.state[serial_number] = self.state.setdefault(serial_number, DeckState())
        for button in range(key_count):
            self._button_state(serial_number, page, button)

    def add_new_page(self, serial_number: str):
        """Adds a new page to the Stream Deck

        :param serial_number: The Stream Deck serial number
        :type serial_number: str
        :return: The new page index
        :rtype: int
        """
        pages = self.get_pages(serial_number)
        new_page_index = self._calculate_new_index(pages)
        self._initialize_stream_deck_page_state(
            serial_number, new_page_index, self.decks_by_serial[serial_number].key_count()
        )
        self.display_handlers[serial_number].initialize_page(new_page_index)
        self._render_buttons(serial_number, self._update_page_numbers(serial_number))
        self.display_handlers[serial_number].synchronize()

        return new_page_index

    @staticmethod
    def _calculate_new_index(items: List[int]) -> int:
        """Calculates the next free index for a list of items"""
        items_set = set(items)
        max_item = max(items) if items else 0

        for item_index in range(1, max_item + 2):
            if item_index not in items_set:
                return item_index
        return max_item + 2

    def remove_page(self, serial_number: str, page: int):
        """Removes a page from the Stream Deck

        :param serial_number: The Stream Deck serial number
        :type serial_number: str
        :param page: The page index
        :type page: int
        """
        if len(self.get_pages(serial_number)) == 1:
            return

        del self.state[serial_number].buttons[page]
        self.display_handlers[serial_number].remove_page(page)
        self._page_origins[serial_number] = [
            origin for origin in self._page_origins.get(serial_number, []) if origin != page
        ]
        self._render_buttons(serial_number, self._update_page_numbers(serial_number))

    def _on_steam_deck_detached(self, deck_id: str):
        serial_number = self.decks_map_id_to_serial.get(deck_id, None)
        if serial_number:
            self._cleanup(deck_id, serial_number)
            self.plugevents.detached.emit(serial_number)

    def _cleanup(self, deck_id: str, serial_number: str):
        with self._view_lock:
            self._forget_view(serial_number)
            display_grid = self.display_handlers[serial_number]
            display_grid.stop()
            del self.display_handlers[serial_number]

        dimmer = self.dimmers[serial_number]
        dimmer.stop()
        del self.dimmers[serial_number]

        streamdeck = self.decks_by_serial[serial_number]
        try:
            if streamdeck.connected():
                streamdeck.set_brightness(50)
                streamdeck.reset()
                streamdeck.close()
        except TransportError:
            pass

        del self.decks_by_serial[serial_number]
        del self.decks_map_id_to_serial[deck_id]

    def start(self):
        if not self.monitor:
            self.monitor = StreamDeckMonitor(self.lock, self._on_steam_deck_attached, self._on_steam_deck_detached)
        self.monitor.start()

    def stop(self):
        self.monitor.stop()

    def get_deck_layout(self, serial_number: str) -> Tuple[int, int]:
        """Returns a tuple containing the number of rows and columns for the specified Stream Deck"""
        return self.decks_by_serial[serial_number].key_layout()

    def _button_state(self, serial_number: str, page: int, button: int, state: Optional[int] = None) -> ButtonState:
        multi_state = self._button_multi_state(serial_number, page, button)
        # if no state is specified, use the current state
        choose_state = state or multi_state.state
        # if the choose state is not in the states dict, add it
        multi_state.states[choose_state] = multi_state.states.setdefault(choose_state, ButtonState())
        return multi_state.states[choose_state]

    def get_button_state_object(self, serial_number: str, page: int, button: int, state: int) -> ButtonState:
        """Returns the ButtonState object for the given button"""
        return self._button_state(serial_number, page, button, state)

    def _button_multi_state(self, serial_number: str, page: int, button: int) -> ButtonMultiState:
        """Returns the ButtonMultiState for the given button"""
        # if the page is not in the pages dict, add it
        self.state[serial_number].buttons[page] = self.state[serial_number].buttons.setdefault(page, {})
        # if the button is not in the buttons dict, add it with a default state
        self.state[serial_number].buttons[page][button] = (
            self.state[serial_number]
            .buttons[page]
            .setdefault(button, ButtonMultiState(state=0, states={0: ButtonState()}))
        )
        return self.state[serial_number].buttons[page][button]

    def get_button_state(self, serial_number: str, page: int, button: int) -> int:
        """Returns the state of a button"""
        return self._button_multi_state(serial_number, page, button).state

    def get_button_states(self, serial_number: str, page: int, button: int) -> List[int]:
        """Returns the states of a button"""
        return sorted(list(self._button_multi_state(serial_number, page, button).states.keys()))

    def add_new_button_state(self, serial_number: str, page: int, button: int) -> int:
        """Adds a new button state"""
        states = self.get_button_states(serial_number, page, button)
        new_button_state_index = self._calculate_new_index(states)
        self._button_multi_state(serial_number, page, button).states[new_button_state_index] = ButtonState()
        return new_button_state_index

    def remove_button_state(self, serial_number: str, page: int, button: int, state: int) -> None:
        """Removes a button state"""
        if len(self.get_button_states(serial_number, page, button)) == 1:
            return
        del self._button_multi_state(serial_number, page, button).states[state]
        self._render_buttons(serial_number, self._update_page_numbers(serial_number))

    def set_button_state(self, serial_number: str, page: int, button: int, state: int) -> None:
        """Sets the state of a button"""
        if self.get_button_state(serial_number, page, button) != state:
            states = self.get_button_states(serial_number, page, button)
            if state in states:
                self._button_multi_state(serial_number, page, button).state = state
                self._save_state()
                self._update_button_filters(serial_number, page, button)
                display_handler = self.display_handlers[serial_number]
                display_handler.synchronize()

    def get_button_switch_state(self, serial_number: str, page: int, button: int) -> int:
        """Returns the state switch set for the specified button. 0 implies no state switch."""
        return self._button_state(serial_number, page, button).switch_state

    def set_button_switch_state(self, serial_number: str, page: int, button: int, switch_state: int) -> None:
        """Sets the state switch associated with the button"""
        if self.get_button_switch_state(serial_number, page, button) != switch_state:
            self._button_state(serial_number, page, button).switch_state = switch_state
            self._save_state()

    def check_page(self, serial_number: str, page: int) -> None:
        """Raises a ValueError if the Stream Deck is not attached or the page does not exist. The other methods
        create missing pages and buttons."""
        if serial_number not in self.display_handlers:
            raise ValueError("the Stream Deck is not attached")
        if type(page) is not int or page not in self.state[serial_number].buttons:
            raise ValueError(f"there is no page with the index {page!r}")

    def check_button(self, serial_number: str, page: int, button: int, state: Optional[int] = None) -> None:
        """Raises a ValueError if the page, the button or the button state does not exist"""
        self.check_page(serial_number, page)
        if type(button) is not int or not 0 <= button < self.decks_by_serial[serial_number].key_count():
            raise ValueError(f"there is no button with the index {button!r}")
        if state is not None and state not in self.get_button_states(serial_number, page, button):
            raise ValueError(f"there is no button state with the index {state!r}")

    def get_button_values(
        self, serial_number: str, page: int, button: int, state: Optional[int] = None
    ) -> Dict[str, Any]:
        """Returns the stored values of a state of a button, by default of the current one, without creating missing buttons"""
        multi_state = self.state[serial_number].buttons[page].get(button, ButtonMultiState(states={0: ButtonState()}))
        state = multi_state.state if state is None else state
        return {"page": page, "button": button, "state": state, **asdict(multi_state.states[state])}

    def set_buttons(self, serial_number: str, changes: Dict[Tuple[int, int, Optional[int]], Dict[str, Any]]) -> int:
        """Sets fields of many buttons at once. The state is saved once and each changed button is drawn once.

        :param serial_number: The Stream Deck serial number
        :type serial_number: str
        :param changes: The new values by ButtonState field name, for each page, button and button state. None is
        the current state. The caller has to check them, because invalid values would be saved.
        :type changes: Dict[Tuple[int, int, Optional[int]], Dict[str, Any]]
        :return: The number of buttons which were changed
        :rtype: int
        """
        changed: Set[Tuple[int, int]] = set()
        to_render: Set[Tuple[int, int]] = set()
        old_values: List[Tuple[ButtonState, str, Any]] = []

        for (page, button, state), values in changes.items():
            multi_state = self._button_multi_state(serial_number, page, button)
            button_state = multi_state.states[multi_state.state if state is None else state]
            for field, value in values.items():
                value = _stored_value(field, value)
                old_value = getattr(button_state, field)
                if value == old_value:
                    continue
                setattr(button_state, field, value)
                old_values.append((button_state, field, old_value))
                changed.add((page, button))
                if field not in INVISIBLE_FIELDS:
                    to_render.add((page, button))

        if not changed:
            return 0

        try:
            self._save_state()
        except Exception:
            for button_state, field, old_value in old_values:
                setattr(button_state, field, old_value)
            raise

        self._render_buttons(serial_number, to_render | self._update_page_numbers(serial_number))
        return len(changed)

    def _render_buttons(self, serial_number: str, buttons: Iterable[Tuple[int, int]]) -> None:
        """Draws the given buttons, each a page and a button, and waits for the display if one of them is visible"""
        visible = False
        for page, button in buttons:
            self._update_button_filters(serial_number, page, button)
            visible = visible or page == self.get_page(serial_number)
        if visible:
            self.display_handlers[serial_number].synchronize()

    def place_buttons(self, serial_number: str, new: Dict[Tuple[int, int], ButtonMultiState]) -> None:
        """Puts complete buttons with all their states on the given pages and buttons. The state is saved once. The
        caller has to check that the pages and buttons exist."""
        pages = self.state[serial_number].buttons
        old = {(page, button): pages[page].get(button) for page, button in new}
        changed = {place for place in new if new[place] != (old[place] or empty_button())}
        if not changed:
            return
        for page, button in changed:
            pages[page][button] = new[(page, button)]
        try:
            self._save_state()
        except Exception:
            for page, button in changed:
                old_button = old[(page, button)]
                if old_button is None:
                    del pages[page][button]
                else:
                    pages[page][button] = old_button
            raise
        self._render_buttons(serial_number, changed | self._update_page_numbers(serial_number))

    def get_button_copy(self, serial_number: str, page: int, button: int) -> ButtonMultiState:
        """Returns a copy of a button with all its states, or an empty button if it was never used"""
        return deepcopy(self.state[serial_number].buttons[page].get(button) or empty_button())

    def move_buttons(self, serial_number: str, moves: List[Tuple[Tuple[int, int], Tuple[int, int], bool]]) -> None:
        """Moves complete buttons with all their states, one after the other. Badges and marks move too.

        :param serial_number: The Stream Deck serial number
        :type serial_number: str
        :param moves: For each move the page and button to take, the page and button to put it, and whether to swap
        them. Without swapping, the target has to be empty. The caller has to check that the buttons exist.
        :type moves: List[Tuple[Tuple[int, int], Tuple[int, int], bool]]
        """
        new = {place: self.get_button_copy(serial_number, *place) for move in moves for place in move[:2]}
        badges = dict(self._badges.get(serial_number, {}))
        marks = dict(self._marks.get(serial_number, {}))
        for index, (source, target, swap) in enumerate(moves):
            if not swap and source != target and not is_empty(new[target]):
                raise ValueError(
                    f"moves[{index}]: the button {target[1]} on page {target[0]} is not empty, set swap to swap them"
                )
            new[source], new[target] = new[target], new[source]
            badges[source], badges[target] = badges.get(target, ""), badges.get(source, "")
            marks[source], marks[target] = marks.get(target, ""), marks.get(source, "")
        old_badges = self._badges.get(serial_number, {})
        old_marks = self._marks.get(serial_number, {})
        self._badges[serial_number] = {place: text for place, text in badges.items() if text}
        self._marks[serial_number] = {place: color for place, color in marks.items() if color}
        try:
            self.place_buttons(serial_number, new)
        except Exception:
            self._badges[serial_number] = old_badges
            self._marks[serial_number] = old_marks
            raise

    def set_badges(self, serial_number: str, badges: Dict[Tuple[int, int], str]) -> None:
        """Shows short texts in the corner of buttons, by page and button. This replaces all badges, so an empty
        dictionary removes them. They are not saved."""
        old = self._badges.get(serial_number, {})
        self._badges[serial_number] = badges
        changed = {place for place in {*old, *badges} if old.get(place) != badges.get(place)}
        self._render_buttons(serial_number, {place for place in changed if place[0] in self.get_pages(serial_number)})

    def get_badges(self, serial_number: str) -> Dict[Tuple[int, int], str]:
        return dict(self._badges.get(serial_number, {}))

    def set_marks(self, serial_number: str, marks: Dict[Tuple[int, int], str]) -> None:
        """Shows colored bars at the left edge of buttons, by page and button. This replaces all marks, so an empty
        dictionary removes them. They are not saved and do not touch the badges."""
        old = self._marks.get(serial_number, {})
        self._marks[serial_number] = marks
        changed = {place for place in {*old, *marks} if old.get(place) != marks.get(place)}
        self._render_buttons(serial_number, {place for place in changed if place[0] in self.get_pages(serial_number)})

    def get_marks(self, serial_number: str) -> Dict[Tuple[int, int], str]:
        return dict(self._marks.get(serial_number, {}))

    def show_view(self, serial_number: str, buttons: Dict[int, ViewButton], timeout: float) -> None:
        """Covers the current page with other buttons, without changing or saving a page. If a view is open, only
        the buttons that differ are drawn. The view closes after the timeout in seconds, unless this is called again."""
        with self._view_lock:
            display_handler = self.display_handlers[serial_number]
            old = self._views.get(serial_number)
            if old is None:
                was_asleep = self.dimmers[serial_number].asleep
                self.reset_dimmer(serial_number)
                display_handler.initialize_page(VIEW_PAGE)
                view = View({}, was_asleep)
            else:
                view = old
                if view.timer:
                    view.timer.cancel()
            for button in {*view.buttons, *buttons}:
                new = buttons.get(button)
                shown = view.buttons.get(button)
                if (new and new.image) != (shown and shown.image):
                    display_handler.replace(VIEW_PAGE, button, [PictureFilter(new.image)] if new else [])
            view.buttons = buttons
            view.timer = threading.Timer(timeout, self._view_timeout, (serial_number, view))
            view.timer.daemon = True
            view.timer.start()
            self._views[serial_number] = view
            if old is None:
                display_handler.set_page(VIEW_PAGE)
                display_handler.synchronize()

    def _view_timeout(self, serial_number: str, view: View) -> None:
        with self._view_lock:
            # The program may have renewed the view while this waited for the lock
            if self._views.get(serial_number) is view and view.timer is threading.current_thread():
                self.hide_view(serial_number)

    def hide_view(self, serial_number: str) -> bool:
        """Closes the view and shows the page below it. Returns whether there was a view."""
        with self._view_lock:
            view = self._forget_view(serial_number)
            if view is None:
                return False
            display_handler = self.display_handlers[serial_number]
            display_handler.set_page(self.get_page(serial_number))
            display_handler.synchronize()
            if view.was_asleep:
                self.sleep(serial_number)
            return True

    def _forget_view(self, serial_number: str) -> Optional[View]:
        view = self._views.pop(serial_number, None)
        if view and view.timer:
            view.timer.cancel()
        return view

    def has_view(self, serial_number: str) -> bool:
        return serial_number in self._views

    def press_view_button(self, serial_number: str, button: int) -> Optional[str]:
        """Returns the command of a button of the view, None if there is no view. Closes the view if the button
        does that."""
        with self._view_lock:
            view = self._views.get(serial_number)
            if view is None:
                return None
            pressed = view.buttons.get(button)
            if pressed is None:
                return ""
            if pressed.close:
                # Whoever presses a button does not want the display to go dark
                view.was_asleep = False
                self.hide_view(serial_number)
            return pressed.command

    def sleep(self, serial_number: str) -> None:
        """Switches the display off. The next key press only switches it on again."""
        self.dimmers[serial_number].brightness = self.get_brightness(serial_number)
        self.dimmers[serial_number].sleep()

    def change_pages(
        self,
        serial_number: str,
        add: Optional[Dict[int, Dict[int, ButtonMultiState]]] = None,
        remove: Iterable[int] = (),
    ) -> None:
        """Adds pages with the given buttons and removes pages, then saves once"""
        pages = self.state[serial_number].buttons
        old = dict(pages)
        removed = set(remove)
        remaining = sorted((set(pages) | set(add or {})) - removed)
        if not remaining:
            raise ValueError("the last page cannot be removed")

        display_handler = self.display_handlers[serial_number]
        for page, buttons in (add or {}).items():
            pages[page] = buttons
            display_handler.initialize_page(page)
        current = self.get_page(serial_number)
        if current in removed:
            self.set_page(serial_number, min(remaining, key=lambda page: abs(page - current)))
            self.forget_page_origins(serial_number)
        for page in removed:
            del pages[page]
        try:
            self._save_state()
        except Exception:
            pages.clear()
            pages.update(old)
            for page in add or {}:
                display_handler.remove_page(page)
            raise
        for page in removed:
            display_handler.remove_page(page)
        self._page_origins[serial_number] = [
            origin for origin in self._page_origins.get(serial_number, []) if origin not in removed
        ]
        added = {(page, button) for page, buttons in (add or {}).items() for button in buttons}
        self._render_buttons(serial_number, added | self._update_page_numbers(serial_number))

    def remember_for_undo(self, serial_number: str, before: Dict[int, Dict[int, ButtonMultiState]]) -> None:
        """Remembers how to get from the current buttons back to the given ones. Only kept in memory."""
        after = self.state[serial_number].buttons
        places = {(page, button) for pages in (before, after) for page in pages for button in pages[page]}
        buttons = {}
        for page, button in places:
            old = before.get(page, {}).get(button) or empty_button()
            new = after.get(page, {}).get(button) or empty_button()
            if old != new:
                buttons[(page, button)] = (deepcopy(old), deepcopy(new))
        step = UndoStep(buttons, set(before) - set(after), set(after) - set(before))
        if step.buttons or step.removed_pages or step.added_pages:
            steps = self._undo_steps.setdefault(serial_number, [])
            steps.append(step)
            del steps[:-MAX_UNDO_STEPS]

    def undo(self, serial_number: str, force: bool = False) -> UndoStep:
        """Takes back the last remembered change. Raises a ValueError if one of the buttons was changed since then,
        unless force is set."""
        steps = self._undo_steps.get(serial_number, [])
        if not steps:
            raise ValueError("there is nothing to undo")
        step = steps[-1]
        pages = self.state[serial_number].buttons
        if step.removed_pages & set(pages) or step.added_pages - set(pages):
            raise ValueError("pages were added or removed since then, this change cannot be undone")
        if not force:
            for (page, button), (_, new) in sorted(step.buttons.items()):
                if page in pages and (pages[page].get(button) or empty_button()) != new:
                    raise ValueError(f"the button {button} on page {page} was changed since then, set force to undo")
            for page in step.added_pages:
                for button, current in pages[page].items():
                    if (page, button) not in step.buttons and not is_empty(current):
                        raise ValueError(
                            f"the button {button} on page {page} was changed since then, set force to undo"
                        )

        if step.removed_pages or step.added_pages:
            add: Dict[int, Dict[int, ButtonMultiState]] = {
                page: {button: empty_button() for button in range(self.decks_by_serial[serial_number].key_count())}
                for page in step.removed_pages
            }
            for (page, button), (old, _) in step.buttons.items():
                if page in add:
                    add[page][button] = deepcopy(old)
            self.change_pages(serial_number, add, step.added_pages)
        rest = {place: deepcopy(old) for place, (old, _) in step.buttons.items() if place[0] in pages}
        self.place_buttons(serial_number, rest)
        steps.pop()
        return step

    def swap_buttons(self, serial_number: str, page: int, source_button: int, target_button: int) -> None:
        """Swaps the properties of the source and target buttons"""
        temp = self.state[serial_number].buttons[page][source_button]
        self.state[serial_number].buttons[page][source_button] = self.state[serial_number].buttons[page][target_button]
        self.state[serial_number].buttons[page][target_button] = temp
        self._save_state()

        # Update rendering for these two images
        self._update_button_filters(serial_number, page, source_button)
        self._update_button_filters(serial_number, page, target_button)
        display_handler = self.display_handlers[serial_number]
        display_handler.synchronize()

    def set_button_text(self, deck_id: str, page: int, button: int, text: str) -> None:
        """Set the text associated with a button"""
        if self.get_button_text(deck_id, page, button) != text:
            self._button_state(deck_id, page, button).text = text
            self._save_state()
            self._update_button_filters(deck_id, page, button)
            display_handler = self.display_handlers[deck_id]
            display_handler.synchronize()

    def get_button_text(self, deck_id: str, page: int, button: int) -> str:
        """Returns the text set for the specified button"""
        return self._button_state(deck_id, page, button).text

    def set_button_icon(self, deck_id: str, page: int, button: int, icon: str) -> None:
        """Sets the icon associated with a button"""
        if self.get_button_icon(deck_id, page, button) != icon:
            self._button_state(deck_id, page, button).icon = icon
            self._save_state()

            self._update_button_filters(deck_id, page, button)
            display_handler = self.display_handlers[deck_id]
            display_handler.synchronize()

    def get_button_text_vertical_align(self, serial_number: str, page: int, button: int) -> str:
        """Gets the vertical text alignment. Values are bottom, middle-bottom, middle, middle-top, top"""
        return self._button_state(serial_number, page, button).text_vertical_align

    def get_button_text_horizontal_align(self, serial_number: str, page: int, button: int) -> str:
        """Gets the horizontal text alignment. Values are left, center, right"""
        return self._button_state(serial_number, page, button).text_horizontal_align

    def set_button_text_horizontal_align(self, serial_number: str, page: int, button: int, alignment: str) -> None:
        """Gets the horizontal text alignment. Values are left, center, right"""
        if self.get_button_text_horizontal_align(serial_number, page, button) != alignment:
            self._button_state(serial_number, page, button).text_horizontal_align = alignment
            self._save_state()
            self._update_button_filters(serial_number, page, button)
            display_handler = self.display_handlers[serial_number]
            display_handler.synchronize()

    def set_button_text_vertical_align(self, serial_number: str, page: int, button: int, alignment: str) -> None:
        """Gets the vertical text alignment. Values are bottom, middle-bottom, middle, middle-top, top"""
        if self.get_button_text_vertical_align(serial_number, page, button) != alignment:
            self._button_state(serial_number, page, button).text_vertical_align = alignment
            self._save_state()
            self._update_button_filters(serial_number, page, button)
            display_handler = self.display_handlers[serial_number]
            display_handler.synchronize()

    def set_button_font_color(self, serial_number: str, page: int, button: int, color: str) -> None:
        """Sets the text color associated with a button"""
        color = _stored_value("font_color", color)
        if self.get_button_font_color(serial_number, page, button) != color:
            self._button_state(serial_number, page, button).font_color = color
            self._save_state()
            self._update_button_filters(serial_number, page, button)

            try:
                display_handler = self.display_handlers[serial_number]
                display_handler.synchronize()
            except KeyError:
                raise ValueError(f"Invalid serial number: {serial_number}")

    def get_button_font_color(self, serial_number: str, page: int, button: int) -> str:
        """Returns the text color set for the specified button"""
        return self._button_state(serial_number, page, button).font_color

    def set_button_background_color(self, serial_number: str, page: int, button: int, color: str) -> None:
        """Sets the background color associated with a button"""
        color = _stored_value("background_color", color)
        if self.get_button_background_color(serial_number, page, button) != color:
            self._button_state(serial_number, page, button).background_color = color
            self._save_state()
            self._update_button_filters(serial_number, page, button)

            try:
                display_handler = self.display_handlers[serial_number]
                display_handler.synchronize()
            except KeyError:
                raise ValueError(f"Invalid serial number: {serial_number}")

    def get_button_background_color(self, serial_number: str, page: int, button: int) -> str:
        """Returns the background color set for the specified button"""
        return self._button_state(serial_number, page, button).background_color

    def render_image(self, serial_number: str, page: int, button: Optional[int] = None) -> Image.Image:
        """Returns how a button looks, or the whole page if there is no button. The page does not have to be shown."""
        display_handler = self.display_handlers[serial_number]
        if button is not None:
            return display_handler.render_image(page, button).convert("RGB")

        rows, columns = self.get_deck_layout(serial_number)
        width, height = display_handler.size
        gap = width // 8
        image = Image.new("RGB", (columns * (width + gap) + gap, rows * (height + gap) + gap), "#303030")
        for index in range(rows * columns):
            row, column = divmod(index, columns)
            position = (gap + column * (width + gap), gap + row * (height + gap))
            image.paste(display_handler.render_image(page, index).convert("RGB"), position)
        return image

    def get_button_icon_pixmap(self, serial_number: str, page: int, button: int) -> Optional[QPixmap]:
        """Returns the QPixmap value for the given button (streamdeck, page, button)"""
        pil_image = self.display_handlers[serial_number].get_image(page, button)
        if pil_image:
            qt_image = ImageQt(pil_image)
            qt_image = qt_image.convertToFormat(QImage.Format.Format_ARGB32)
            return QPixmap(qt_image)
        return None

    def get_button_icon(self, serial_number: str, page: int, button: int) -> str:
        """Returns the icon path for the specified button"""
        return self._button_state(serial_number, page, button).icon

    def set_button_change_brightness(self, serial_number: str, page: int, button: int, amount: int) -> None:
        """Sets the brightness changing associated with a button"""
        if self.get_button_change_brightness(serial_number, page, button) != amount:
            self._button_state(serial_number, page, button).brightness_change = amount
            self._save_state()

    def get_button_change_brightness(self, serial_number: str, page: int, button: int) -> int:
        """Returns the brightness change set for a particular button"""
        return self._button_state(serial_number, page, button).brightness_change

    def set_button_command(self, serial_number: str, page: int, button: int, command: str) -> None:
        """Sets the command associated with the button"""
        if self.get_button_command(serial_number, page, button) != command:
            self._button_state(serial_number, page, button).command = command
            self._save_state()

    def get_button_command(self, serial_number: str, page: int, button: int) -> str:
        """Returns the command set for the specified button"""
        return self._button_state(serial_number, page, button).command

    def set_button_switch_page(self, serial_number: str, page: int, button: int, switch_page: int) -> None:
        """Sets the page switch associated with the button"""
        if self.get_button_switch_page(serial_number, page, button) != switch_page:
            self._button_state(serial_number, page, button).switch_page = switch_page
            self._save_state()

    def get_button_switch_page(self, serial_number: str, page: int, button: int) -> int:
        """Returns the page switch set for the specified button. 0 implies no page switch."""
        return self._button_state(serial_number, page, button).switch_page

    def set_button_switch_page_action(self, serial_number: str, page: int, button: int, action: str) -> None:
        """Sets how the button switches the page. Values are next, previous, back or empty to go to the page
        set by set_button_switch_page"""
        if action and action not in PAGE_ACTIONS:
            raise ValueError(f"page action must be empty or one of {', '.join(PAGE_ACTIONS)}: {action!r}")
        if self.get_button_switch_page_action(serial_number, page, button) != action:
            self._button_state(serial_number, page, button).switch_page_action = action
            self._save_state()
            self._render_buttons(serial_number, self._update_page_numbers(serial_number))

    def get_button_switch_page_action(self, serial_number: str, page: int, button: int) -> str:
        """Returns how the button switches the page. Empty implies to go to the page of get_button_switch_page."""
        return self._button_state(serial_number, page, button).switch_page_action

    def set_button_keys(self, serial_number: str, page: int, button: int, keys: str) -> None:
        """Sets the keys associated with the button"""
        if self.get_button_keys(serial_number, page, button) != keys:
            self._button_state(serial_number, page, button).keys = keys
            self._save_state()

    def set_button_font(self, serial_number: str, page: int, button: int, font: str) -> None:
        # Don't pollute .streamdeck_ui.json with entries of the default value
        if font.endswith(DEFAULT_FONT):
            font = ""
        if self.get_button_font(serial_number, page, button) != font:
            self._button_state(serial_number, page, button).font = font
            self._save_state()
            self._update_button_filters(serial_number, page, button)
            display_handler = self.display_handlers[serial_number]
            display_handler.synchronize()

    def get_button_font_size(self, serial_number: str, page: int, button: int) -> int:
        """Returns the font size set for the specified button"""
        return self._button_state(serial_number, page, button).font_size

    def set_button_font_size(self, serial_number: str, page: int, button: int, font_size: int) -> None:
        font_size = _stored_value("font_size", font_size)
        if self.get_button_font_size(serial_number, page, button) != font_size:
            self._button_state(serial_number, page, button).font_size = font_size
            self._save_state()
            self._update_button_filters(serial_number, page, button)
            display_handler = self.display_handlers[serial_number]
            display_handler.synchronize()

    def get_button_keys(self, serial_number: str, page: int, button: int) -> str:
        """Returns the keys set for the specified button"""
        return self._button_state(serial_number, page, button).keys

    def get_button_font(self, serial_number: str, page: int, button: int) -> str:
        """Returns the font set for the specified button"""
        return self._button_state(serial_number, page, button).font

    def set_button_write(self, serial_number: str, page: int, button: int, write: str) -> None:
        """Sets the text meant to be written when button is pressed"""
        if self.get_button_write(serial_number, page, button) != write:
            self._button_state(serial_number, page, button).write = write
            self._save_state()

    def get_button_write(self, serial_number: str, page: int, button: int) -> str:
        """Returns the text to be produced when the specified button is pressed"""
        return self._button_state(serial_number, page, button).write

    def set_brightness(self, serial_number: str, brightness: int) -> None:
        """Sets the brightness for every button on the deck"""
        if self.get_brightness(serial_number) != brightness:
            self.decks_by_serial[serial_number].set_brightness(brightness)
            self.state[serial_number].brightness = brightness
            self._save_state()

    def get_brightness(self, serial_number: str) -> int:
        """Gets the brightness that is set for the specified stream deck"""
        return self.state[serial_number].brightness

    def get_brightness_dimmed(self, serial_number: str) -> int:
        """Gets the percentage value of the full brightness that is used when dimming the specified
        stream deck"""
        return self.state[serial_number].brightness_dimmed

    def set_brightness_dimmed(self, serial_number: str, brightness_dimmed: int) -> None:
        """Sets the percentage value that will be used for dimming the full brightness"""
        self.state[serial_number].brightness_dimmed = brightness_dimmed
        self._save_state()

    def change_brightness(self, deck_id: str, amount: int = 1) -> None:
        """Change the brightness of the deck by the specified amount"""
        brightness = max(min(self.get_brightness(deck_id) + amount, 100), 0)
        self.set_brightness(deck_id, brightness)
        self.dimmers[deck_id].brightness = brightness
        self.dimmers[deck_id].reset()

    def get_pages(self, serial_number: str) -> List[int]:
        """Returns pages for the specified stream deck"""
        return sorted(list(self.state[serial_number].buttons.keys()))

    def get_page(self, serial_number: str) -> int:
        """Gets the current page shown on the stream deck"""
        return self.state[serial_number].page

    def get_page_cycle(self, serial_number: str) -> List[int]:
        """Returns the pages which next and previous switch between. These are the pages with a button, in any
        of its states, that switches to the next or previous page."""
        return sorted(
            page
            for page, buttons in self.state[serial_number].buttons.items()
            if any(
                state.switch_page_action and state.switch_page_action != PAGE_ACTION_BACK
                for button in buttons.values()
                for state in button.states.values()
            )
        )

    def switch_page(self, serial_number: str, action: str, switch_page: int = 0) -> int:
        """Switches the page the way a button does and returns the new page.

        :param serial_number: The Stream Deck serial number
        :type serial_number: str
        :param action: next, previous, back or empty to go to switch_page
        :type action: str
        :param switch_page: The page number, starting at 1. With back, it is used if there is no page to go back to.
        :type switch_page: int
        """
        if not action:
            if switch_page - 1 not in self.get_pages(serial_number):
                raise ValueError(f"the page {switch_page} does not exist in your current settings")
            self.set_page(serial_number, switch_page - 1)
        elif action == PAGE_ACTION_BACK:
            self._go_back(serial_number, switch_page - 1)
        else:
            cycle = self.get_page_cycle(serial_number)
            if not cycle:
                raise ValueError("there is no page with a next or previous button")
            page = self.get_page(serial_number)
            if action == PAGE_ACTION_NEXT:
                target = next((other for other in cycle if other > page), cycle[0])
            else:
                target = next((other for other in reversed(cycle) if other < page), cycle[-1])
            self.set_page(serial_number, target)
        return self.get_page(serial_number)

    def _go_back(self, serial_number: str, fallback_page: int) -> None:
        origins = self._page_origins.get(serial_number)
        if origins:
            self.set_page(serial_number, origins[-1])
            return

        if fallback_page not in self.state[serial_number].buttons:
            cycle = self.get_page_cycle(serial_number)
            if not cycle:
                raise ValueError("there is no page to go back to")
            fallback_page = cycle[0]
        self.set_page(serial_number, fallback_page)
        self.forget_page_origins(serial_number)

    def _remember_page_origin(self, serial_number: str, new_page: int) -> None:
        """Remembers the current page before switching to a page outside of the page cycle"""
        origins = self._page_origins.setdefault(serial_number, [])
        if new_page in self.get_page_cycle(serial_number):
            origins.clear()
        elif new_page in origins:
            # returning to a page that is already open, don't build a loop
            del origins[origins.index(new_page) :]
        else:
            origins.append(self.get_page(serial_number))

    def forget_page_origins(self, serial_number: str) -> None:
        """Forgets the pages to go back to"""
        self._page_origins.pop(serial_number, None)

    def set_page(self, serial_number: str, page: int) -> None:
        """Sets the current page shown on the stream deck"""
        if self.get_page(serial_number) != page:
            if page not in self.get_pages(serial_number):
                return
            self._remember_page_origin(serial_number, page)
            self.state[serial_number].page = page
            self._save_state()

        display_handler = self.display_handlers[serial_number]

        with self._view_lock:
            self._forget_view(serial_number)
            # Let the display know to process new set of pipelines
            display_handler.set_page(page)
            # Wait for at least one cycle
            display_handler.synchronize()

    def _update_streamdeck_filters(self, serial_number: str):
        """Updates the filters for all the StreamDeck buttons.

        :param serial_number: The StreamDeck serial number.
        :type serial_number: str
        """

        # if deck is not attached then do nothing
        if serial_number not in self.decks_by_serial:
            return

        pages = self.get_pages(serial_number)
        display_handler = self.display_handlers.get(
            serial_number, DisplayGrid(self.lock, self.decks_by_serial[serial_number], pages, self._cpu_usage_callback)
        )
        display_handler.set_page(self.get_page(serial_number))
        self.display_handlers[serial_number] = display_handler
        self._page_numbers[serial_number] = self._calculate_page_numbers(serial_number)

        for page, buttons in self.state[serial_number].buttons.items():
            for button in buttons:
                self._update_button_filters(serial_number, page, button)

        display_handler.start()

    def _calculate_page_numbers(self, serial_number: str) -> Dict[int, Tuple[int, int]]:
        """Returns the number and the count to show on each page. Pages in the page cycle count the cycle, all
        others count all pages."""
        pages = sorted(self.state[serial_number].buttons)
        cycle = self.get_page_cycle(serial_number)
        return {
            page: (counted.index(page) + 1, len(counted))
            for page in pages
            for counted in [cycle if page in cycle else pages]
        }

    def _update_page_numbers(self, serial_number: str) -> Set[Tuple[int, int]]:
        """Returns the buttons with page placeholders whose numbers changed, so they have to be drawn again"""
        old_numbers = self._page_numbers.get(serial_number, {})
        numbers = self._calculate_page_numbers(serial_number)
        self._page_numbers[serial_number] = numbers
        changed = set()
        for page, buttons in self.state[serial_number].buttons.items():
            if numbers[page] == old_numbers.get(page):
                continue
            for button in buttons:
                text = self._button_state(serial_number, page, button).text
                if "{page}" in text or "{pages}" in text:
                    changed.add((page, button))
        return changed

    def _update_button_filters(self, serial_number: str, page: int, button: int):
        """Sets the filters for a given button. Any previous filters are replaced.

        :param serial_number: The StreamDeck serial number
        :type serial_number: str
        :param page: The page number
        :type page: int
        :param button: The button to update
        :type button: int
        """
        display_handler = self.display_handlers[serial_number]
        button_settings = self._button_state(serial_number, page, button)
        filters: List[Filter] = []

        background_color = button_settings.background_color or DEFAULT_BACKGROUND_COLOR
        filters.append(BackgroundColorFilter(background_color))

        if button_settings.icon:
            filters.append(ImageFilter(button_settings.icon))

        if button_settings.text:
            text = button_settings.text
            if "{page}" in text or "{pages}" in text:
                number, count = self._calculate_page_numbers(serial_number)[page]
                text = text.replace("{page}", str(number)).replace("{pages}", str(count))
            font_size = button_settings.font_size or DEFAULT_FONT_SIZE
            font_color = button_settings.font_color or DEFAULT_FONT_COLOR
            font = button_settings.font or DEFAULT_FONT
            # if font is not absolute means a default font, prefix it
            if not font.startswith("/"):
                font = os.path.join(FONTS_PATH, font)
            # add fallback font logic
            filters.append(
                TextFilter(
                    text,
                    font,
                    font_size,
                    font_color,
                    button_settings.text_vertical_align,
                    button_settings.text_horizontal_align,
                )
            )

        mark = self._marks.get(serial_number, {}).get((page, button))
        if mark:
            filters.append(MarkFilter(mark))

        badge = self._badges.get(serial_number, {}).get((page, button))
        if badge:
            filters.append(BadgeFilter(badge))

        display_handler.replace(page, button, filters)
