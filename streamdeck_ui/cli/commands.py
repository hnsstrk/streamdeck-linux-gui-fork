import re
import typing as tp

from streamdeck_ui.api import StreamDeckServer
from streamdeck_ui.model import PAGE_ACTION_BACK, PAGE_ACTION_NEXT, PAGE_ACTION_PREVIOUS
from streamdeck_ui.ui_main import Ui_MainWindow

MIN_FONT_SIZE = 6
MAX_FONT_SIZE = 72


def is_valid_color(color: tp.Any) -> bool:
    return isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color) is not None


def is_valid_font_size(size: tp.Any) -> bool:
    return isinstance(size, int) and MIN_FONT_SIZE <= size <= MAX_FONT_SIZE


class Command(tp.Protocol):
    def execute(self, api: StreamDeckServer, ui: tp.Any) -> None:
        pass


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
        if api.get_page(deck_id) == self.page_index:
            return
        api.set_page(deck_id, self.page_index)
        if deck_id == selected_deck_id:
            select_page_tab(ui, self.page_index)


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


class SetButtonSwitchPageActionCommand:
    def __init__(self, cfg):
        self.deck_index = cfg.get("deck")
        self.page_index = cfg.get("page")
        self.button_index = cfg["button"]
        self.action = cfg["action"]

    def execute(self, api: StreamDeckServer, ui):
        deck_id = get_deck_id(ui, self.deck_index)
        page = api.get_page(deck_id) if self.page_index is None else self.page_index
        api.set_button_switch_page_action(deck_id, page, self.button_index, self.action)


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
        if api.get_button_state(deck_id, page_id, self.button_index) == self.button_state_index:
            return
        api.set_button_state(deck_id, page_id, self.button_index, self.button_state_index)
        ui.button_states.setCurrentIndex(self.button_state_index)
        ui.redraw_button(self.button_index)  # type: ignore [attr-defined]


class SetBrightnessCommand:
    def __init__(self, cfg):
        self.deck_index = cfg["deck"]
        self.brightness = cfg["value"]

    def execute(self, api: StreamDeckServer, ui):
        deck_id = ui.device_list.itemData(ui.device_list.currentIndex())
        if self.deck_index is not None and ui.device_list.itemData(self.deck_index) is not None:
            deck_id = ui.device_list.itemData(self.deck_index)
        api.set_brightness(deck_id, self.brightness)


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
        api.set_button_text_vertical_align(deck_id, self.page_index, self.button_index, self.button_text_alignment)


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
        api.set_button_font_size(deck_id, self.page_index, self.button_index, self.button_font_size)


def create_command(cfg: dict) -> tp.Optional[Command]:
    if cfg["command"] == "set_page":
        return SetPageCommand(cfg)
    elif cfg["command"] in SwitchPageCommand.ACTIONS:
        return SwitchPageCommand(cfg)
    elif cfg["command"] == "set_switch_page_action":
        return SetButtonSwitchPageActionCommand(cfg)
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
