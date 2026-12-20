import json

import pytest

from streamdeck_ui.config import read_state_from_config, write_state_to_config

BUTTON = {
    "text": "Grüße\n{page}",
    "icon": "/icon.png",
    "keys": "ctrl+a",
    "write": "text",
    "command": "true",
    "brightness_change": 10,
    "switch_page": 3,
    "switch_state": 0,
    "text_vertical_align": "top",
    "text_horizontal_align": "left",
    "font": "",
    "font_color": "#ffff00",
    "font_size": 12,
    "background_color": "#cc0000",
}


def _config(button: dict) -> str:
    return json.dumps(
        {
            "state": {
                "DL4XXXXXX": {
                    "buttons": {"0": {"0": {"state": 1, "states": {"0": button, "1": button}}}, "4": {}},
                    "display_timeout": 1800,
                    "brightness": 90,
                    "brightness_dimmed": 0,
                    "rotation": 0,
                    "page": 4,
                }
            },
            "streamdeck_ui_version": 2,
        },
        indent=4,
    )


def _round_trip(tmp_path, content: str) -> str:
    config_file = tmp_path / "config.json"
    config_file.write_text(content)
    write_state_to_config(str(config_file), read_state_from_config(str(config_file)))
    return config_file.read_text()


def test_file_without_page_action_is_unchanged(tmp_path):
    content = _config(BUTTON)

    assert _round_trip(tmp_path, content) == content


@pytest.mark.parametrize("action", ["next", "previous", "back"])
def test_page_action_is_kept(tmp_path, action):
    content = _config({**BUTTON, "switch_page_action": action})

    assert json.loads(_round_trip(tmp_path, content)) == json.loads(content)


@pytest.mark.parametrize("action", ["", "sideways", None])
def test_unknown_page_action_is_dropped(tmp_path, action):
    content = _config({**BUTTON, "switch_page_action": action})

    assert _round_trip(tmp_path, content) == _config(BUTTON)
