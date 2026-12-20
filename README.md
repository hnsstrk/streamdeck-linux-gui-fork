# streamdeck-linux-gui (personal fork)

> [!IMPORTANT]
> **This is a fork of [streamdeck-linux-gui](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui).** It is not affiliated with the original project. Thanks to its authors and contributors, whose work this is built on.
>
> **This fork is developed with AI.** The changes compared to the original are written by AI (Claude Code).
>
> **It exists because of a personal need.** There is no support, no roadmap and no promise that it is suitable for anyone else. If you are looking for the stable original, please use [streamdeck-linux-gui](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui).

## What is different in this fork

Based on version 4.1.5 of the original. The changes of each version are listed in the [changelog](CHANGELOG.md#changes-in-this-fork).

### Page action

The setting "Page action" of a button controls how it switches the page:

* **Go to page**: opens the page set in "Switch Page", as in the original.
* **Next page** and **Previous page**: switch between all pages that have a button with one of these two actions. After the last of these pages comes the first one again. Pages without such a button are skipped, so they can be used as subpages.
* **Back**: returns to the page from which a subpage was opened. This also works over several levels. The way back is not saved, and selecting a page in the window clears it. If there is no page to return to, the button opens the page set in "Switch Page", or the first of the next/previous pages if that page does not exist. If there is none either, the page stays the same and a warning is shown.

### Page numbers in the button text

`{page}` and `{pages}` in the text of a button are replaced by the page number and the number of pages, for example `{page}/{pages}`. On pages with a next or previous button, only those pages are counted. On all other pages, all pages are counted.

### Commands

`streamdeckc` has these additional commands:

```bash
# Background color and font color, as #rrggbb
streamdeckc --action SET_BACKGROUND_COLOR --page 0 --button 3 --color "#8b1a1a"
streamdeckc --action SET_FONT_COLOR --page 0 --button 3 --color "#ffffff"

# Font size, from 6 to 72
streamdeckc --action SET_FONT_SIZE --page 0 --button 3 --size 18

# Horizontal text alignment: left, center or right
streamdeckc --action SET_HORIZONTAL_ALIGNMENT --page 0 --button 3 --alignment left

# Page action of a button: goto, next, previous or back
streamdeckc --action SET_SWITCH_PAGE_ACTION --page 0 --button 7 --page-action next

# Switch the page like a button with this page action
streamdeckc --action NEXT_PAGE
streamdeckc --action PREVIOUS_PAGE
streamdeckc --action BACK

# Print the values of a button or of a whole page as JSON
streamdeckc --action GET_BUTTON --page 0 --button 3
streamdeckc --action GET_PAGE --page 0
```

Pages and buttons are counted from 0. Only the value `switch_page` is counted from 1, like "Switch Page" in the window, and 0 means that it is not set. Without `--page`, the active page is used. Changes are saved in the configuration and apply to the current state of a button.

`GET_PAGE` also returns the active page (`current_page`), the existing pages (`pages`) and the pages that next and previous switch between (`page_cycle`).

`SET_BUTTONS` changes many buttons at once. It reads a JSON list from stdin:

```bash
streamdeckc --action SET_BUTTONS <<'EOF'
[
  {"page": 0, "button": 3, "text": "Mail", "background_color": "#8b1a1a", "font_size": 18},
  {"page": 0, "button": 4, "text": "Music", "switch_page": 2}
]
EOF
```

Each entry needs `button`. Without `page`, the active page is used. Fields that are not listed in an entry stay as they are. These fields can be set:

| Field | Value |
|---|---|
| `text`, `command` | text |
| `icon` | path of an existing file |
| `background_color`, `font_color` | `#rrggbb` |
| `font_size` | 6 to 72, or 0 for the default |
| `text_vertical_align` | `top`, `middle-top`, `middle`, `middle-bottom` or `bottom` |
| `text_horizontal_align` | `left`, `center` or `right` |
| `switch_page` | number of an existing page, counted from 1, or 0 for none |
| `switch_page_action` | `next`, `previous` or `back`; empty for "Go to page" |

An empty string resets a field, except for `font_size` and `switch_page`. All entries are checked first. If one of them is invalid, no button is changed.

### Reply and exit code

By default, `streamdeckc` only sends the command and does not report whether it worked. With `--reply`, it waits, prints the reply as JSON and exits with 1 if the command failed. `SET_BUTTONS`, `GET_BUTTON` and `GET_PAGE` always do this.

```bash
streamdeckc --action SET_TEXT --page 0 --button 3 --text "Mail" --reply
```

If a required option such as `--button` is missing, `streamdeckc` prints an error and sends nothing, but still exits with 0.

### Socket

Scripts can also send commands directly to the Unix socket `streamdeck_ui.sock` in the directory for temporary files (usually `/tmp`). A message is a 4-byte length (little endian) followed by that many bytes of JSON. Each connection takes one command. With `"reply": true`, the reply is sent in the same format: `"ok": true` and the result, or `"ok": false` and an `error`.

```python
import json, os, socket, tempfile

command = {"command": "get_button", "page": 0, "button": 3, "reply": True}

with socket.socket(socket.AF_UNIX) as sock:
    sock.connect(os.path.join(tempfile.gettempdir(), "streamdeck_ui.sock"))
    data = json.dumps(command).encode()
    sock.sendall(len(data).to_bytes(4, "little") + data)
    with sock.makefile("rb") as stream:
        size = int.from_bytes(stream.read(4), "little")
        print(json.loads(stream.read(size)))
```

Command names are lowercase here. For `set_buttons`, the list goes into the field `buttons`. The commands that already exist in the original, and those for colors and font size, also need the field `deck`, and `page` if they change a button. Both can be `null`.

### Compatibility with the original

The Python package, the commands (`streamdeck`, `streamdeckc`) and the configuration file have the same names as in the original, so install only one of the two. The version of this fork ends in `+fork.N`.

The configuration file has the same format version as in the original. The only new field, `switch_page_action`, is written only if it is set. The original ignores it, uses `switch_page` instead and drops the field when it saves.

The rest of this README comes from the original project and is adapted only where it would be wrong for this fork.

_________________

[![streamdeck_ui - Linux compatible UI for the Elgato Stream Deck](docs/art/logo_large.png)](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui)
_________________

[![License](https://img.shields.io/github/license/mashape/apistatus.svg)](LICENSE)
[![Imports: isort](https://img.shields.io/badge/%20imports-isort-%231674b1?style=flat&labelColor=ef8336)](https://timothycrosley.github.io/isort/)

_________________

**streamdeck-linux-gui** A Linux compatible UI for the Elgato Stream Deck.

The original project is itself a fork and drop-in replacement for [streamdeck_ui](https://github.com/timothycrosley/streamdeck-ui), which was abandoned after its original owner disappeared.

> [!WARNING]
> THE ORIGINAL PROJECT IS IN MAINTENANCE MODE ONLY! This is its notice:
> Pull requests for critical bug fixes, dependency updates or documentation are accepted to keep the application functional; however, no new features will be accepted.
> Further information on this decision is available on [GitHub Discussions](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui/discussions/203).
>
> We recommend that you search for an alternative application. In particular, we recommend:
> - [StreamController](https://github.com/StreamController/StreamController): "An elegant Linux app for the Elgato Stream Deck with support for plugins"
> - [OpenDeck](https://github.com/nekename/OpenDeck): "Linux software for the Stream Deck with support for original Elgato Stream Deck plugins"

All credit to the orignal authors, and the many contributors to the project.

![Streamdeck UI Usage Example](docs/art/example.gif)

## Key Features

* **Linux Compatible**: Enables usage of Stream Deck devices (Original, MK2, Mini and XL) on Linux.
* **Multi-device**: Enables connecting and configuring multiple Stream Decks on one computer.
* **Brightness Control**: Supports controlling the brightness from both the configuration UI and buttons on the device itself.
* **Configurable Button Display**: Icons + Text, Icon Only, and Text Only configurable per button on the Stream Deck.
* **Multi-Action Support**: Run commands, write text and press hotkey combinations at the press of a single button on your Stream Deck.
* **Button Pages**: streamdeck_ui supports multiple pages of buttons and dynamically setting up buttons to switch between those pages.
* **Auto Reconnect**: Automatically and gracefully reconnects, in the case the device is unplugged and replugged in.
* **Import/Export**: Supports saving and restoring Stream Deck configuration.
* **Drag/Drop**: Move buttons by simply drag and drop.
* **Drag/Drop Image**: Configure a button image by dragging it from your file manager onto the button.
* **Auto Dim**: Configure the Stream Deck to automatically dim the display after a period of time. A button press wakes it up again.
* **Animated icons**: Use an animated gif to liven things up a bit.
* **Runs under systemd**: Run automatically in the background as a systemd --user service.
* **Stream Deck Pedal**: Supports actions when pressing pedals.

# Documentation

Communication with the Stream Deck is powered by the [Python Elgato Stream Deck Library](https://github.com/abcminiuser/python-elgato-streamdeck#python-elgato-stream-deck-library).

The documentation of the original project is available at [https://streamdeck-linux-gui.github.io/streamdeck-linux-gui/](https://streamdeck-linux-gui.github.io/streamdeck-linux-gui/)

## Installation

PyPI, the AUR, distribution packages and the [precooked scripts](#precooked-scripts) install the original, not this fork. To install this fork, set up the dependencies and udev rules with the guide for your distribution below, but skip the step that installs the application itself, because it installs the original. Then clone this repository and run in its directory:

```bash
python -m build --wheel --no-isolation
python -m installer -p $HOME/.local dist/*.whl
```

This needs the Python packages `build`, `installer` and `poetry-core`. Remove the original first.

## Installation Guides

These guides were written for the original project:

* [Arch/Manjaro](docs/installation/arch.md)
* [CentOS](docs/installation/centos.md)
* [Fedora](docs/installation/fedora.md)
* [NixOS](docs/installation/nixos.md)
* [openSUSE](docs/installation/opensuse.md)
* [Ubuntu/Mint](docs/installation/ubuntu.md)

Once you're up and running, consider installing a [systemd service](docs/installation/systemd.md).

> Use the [troubleshooting](docs/troubleshooting.md) guide or [search](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui/issues?q=is%3Aissue) the issues of the original project for guidance. If you cannot find the issue there, please try searching on the original at [streamdeck_ui](https://github.com/timothycrosley/streamdeck-ui/issues?q=is%3Aissue++).

### Precooked Scripts

These scripts install the original, not this fork. There are scripts for setting up streamdeck_ui on [Debian/Ubuntu](scripts/ubuntu_install.sh) and [Fedora](scripts/fedora_install.sh).

## Updating Documentation

Documentation is powered by mkdocs-material, and its on the [docs](docs/) folder. Install it with `pip install mkdocs-material` and run `mkdocs serve` to see the changes locally.

## Development & Contributions

This fork has no support and no process for contributions or feature requests. Please do not report problems with this fork to the original project.

If a problem also occurs in the original, it belongs there: see its [issues](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui/issues), [discussions](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui/discussions) and [contributing guide](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui/blob/main/docs/contributing/contributing-guide.md).

## Known issues

* There is no pip package of this fork. Please install from source.
* Streamdeck uses [evdev](https://python-evdev.readthedocs.io/) with `uinput` for simulating **Key Presses** and **Write Text**. If these actions do not work, verify your `uinput` permissions and udev setup from the installation guides.
* **Key Press** or **Write Text** does not work on Fedora (outside of the streamdeck itself), which is not particularly useful. However, still do a lot with the **Command** feature.
* Some users have reported that the Stream Deck device does not work on all on specific USB ports, as it draws quite a bit of power and/or has [strict bandwidth requirements](https://github.com/timothycrosley/streamdeck-ui/issues/69#issuecomment-715887397). Try a different port.
* If you are executing a shell script from the Command feature - remember to add the shebang at the top of your file, for the language in question. `#!/bin/bash` or `#!/usr/bin/python3` etc. The streamdeck may appear to lock up if you don't under some distros.
