# streamdeck-linux-gui (personal fork)

**English** · [Deutsch](README-de.md)

A user interface for the Elgato Stream Deck on Linux, with extra functions for scripts, for switching pages and for AI assistants.

> [!IMPORTANT]
> **This is a fork of [streamdeck-linux-gui](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui).** It is not affiliated with the original project. Thanks to its authors and contributors, whose work this is built on.
>
> **This fork is developed with AI.** The changes compared to the original are written by AI (Claude Code).
>
> **It exists because of a personal need.** There is no support, no roadmap and no promise that it is suitable for anyone else. If you are looking for the stable original, please use [streamdeck-linux-gui](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui).

![The main window with an example layout](docs/art/fork-window.png)

The original is [in maintenance mode](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui/discussions/203) and does not accept new features. It recommends [StreamController](https://github.com/StreamController/StreamController) and [OpenDeck](https://github.com/nekename/OpenDeck) as alternatives.

## What it can do

From the original:

* Buttons with an icon, text or both, also with animated GIFs
* Run commands, press hotkeys and write text
* Several pages, several states per button and several Stream Decks
* Change the brightness and dim the display automatically
* Export and import the configuration

Added in this fork:

* Set colors, font size and text alignment from the command line
* Change many buttons with one command
* Read the values of buttons and pages, and get a reply to each command
* Buttons for the next page, the previous page and back
* Page numbers in the button text
* Move, copy and clear buttons, with undo
* Save a picture of a page, even if it is not shown
* Switch the display off with a button
* Show short texts and colored bars on buttons, for example for counters and running programs
* Let AI assistants work with the buttons, through an [MCP server](#mcp-server-for-ai-assistants)

## Installation

These steps install this fork. PyPI, the AUR and distribution packages contain the original. Remove it first, because both use the same names.

1. Install `git`, [pipx](https://pipx.pypa.io/) and the library `hidapi` with your package manager. Python 3.10 to 3.14 is needed.

2. Allow access to the Stream Deck:

   ```bash
   sudo curl -o /etc/udev/rules.d/60-streamdeck.rules https://raw.githubusercontent.com/hnsstrk/streamdeck-linux-gui-fork/fork/udev/60-streamdeck.rules
   sudo udevadm control --reload
   sudo udevadm trigger
   ```

3. Install the program and start it:

   ```bash
   pipx install "git+https://github.com/hnsstrk/streamdeck-linux-gui-fork@v4.1.5+fork.5"
   streamdeck
   ```

`streamdeck -n` starts it without showing the window. To start it at login, create a [systemd service](docs/installation/systemd.md).

The MCP server is optional and needs [one more package](#mcp-server-for-ai-assistants).

This fork is used on Arch Linux with KDE Plasma. Other distributions are not tested.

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

![A button page with colors, text and page numbers set by commands](docs/art/fork-deck.png)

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
| `text`, `command`, `write` | text |
| `keys` | keys to press, like `ctrl+alt+t` |
| `brightness_change` | -100 to 100, or 0 for none |
| `switch_state` | number of an existing button state, counted from 1, or 0 for none |
| `icon` | path of an existing file |
| `background_color`, `font_color` | `#rrggbb` |
| `font_size` | 6 to 72, or 0 for the default |
| `text_vertical_align` | `top`, `middle-top`, `middle`, `middle-bottom` or `bottom` |
| `text_horizontal_align` | `left`, `center` or `right` |
| `switch_page` | number of an existing page, counted from 1, or 0 for none |
| `switch_page_action` | `next`, `previous` or `back`; empty for "Go to page" |

An optional `state` selects the button state to change, counted from 0. An empty string resets a text field. All entries are checked first. If one of them is invalid, no button is changed.

### Moving, drawing and pressing buttons

```bash
# Move complete buttons, also to other pages. Reads a JSON list from stdin
streamdeckc --action MOVE_BUTTONS <<'EOF'
[
  {"from": {"page": 0, "button": 3}, "to": {"page": 2, "button": 5}},
  {"from": {"page": 0, "button": 4}, "to": {"page": 0, "button": 6}, "swap": true}
]
EOF

# Save a picture of a page, or of one button with --button. The page does not have to be shown
streamdeckc --action GET_IMAGE --page 2 --output page.png

# Do the same as a key press
streamdeckc --action PRESS_BUTTON --page 0 --button 3
```

The moves run one after the other. A target has to be empty, unless `swap` is set: then both buttons change places. If one move is invalid, no button is moved. Buttons that open a page still open the same page number afterwards.

### Copying, clearing and undo

```bash
# Copy complete buttons. Without overwrite, the target has to be empty
streamdeckc --action COPY_BUTTONS <<'EOF'
[{"from": {"page": 0, "button": 3}, "to": {"page": 2, "button": 5}, "overwrite": true}]
EOF

# Empty buttons. --undoable remembers the change
streamdeckc --action CLEAR_BUTTONS --undoable <<'EOF'
[{"page": 2, "button": 5}]
EOF

# Take back the last change that was sent with --undoable
streamdeckc --action UNDO

# Add a page, or remove an empty one. --force also removes a page with buttons
streamdeckc --action ADD_PAGE
streamdeckc --action REMOVE_PAGE --page 3

# Add or remove a button state
streamdeckc --action ADD_BUTTON_STATE --page 0 --button 3
streamdeckc --action REMOVE_BUTTON_STATE --page 0 --button 3 --state 1
```

`--undoable` works with all commands in this section, and with `SET_BUTTONS`, `MOVE_BUTTONS` and `SET_STATE`. The program remembers up to 20 changes until it ends. `UNDO` does nothing if one of the buttons was changed by something else since then, unless you add `--force`.

### Sleep, badges and marks

```bash
# Switch the display off and on again. The next key press also switches it on, and does nothing else
streamdeckc --action SLEEP
streamdeckc --action WAKE

# Show short texts in the corner of buttons, for example counters. --toggle removes them if there are any
streamdeckc --action SET_BADGES --toggle <<'EOF'
[{"page": 0, "button": 3, "text": "12"}, {"page": 0, "button": 4, "text": "7"}]
EOF

# Show a colored bar at the left edge of buttons, for example for running programs
streamdeckc --action SET_MARKS <<'EOF'
[{"page": 0, "button": 3, "color": "#4ade80"}]
EOF
```

Put `streamdeckc --action SLEEP` into the command of a button to get a sleep button. For brighter and darker buttons, use "Change Brightness" of the original.

Each `SET_BADGES` replaces all badges, each `SET_MARKS` all marks, and an empty list removes them. A badge has 1 to 6 characters. Badges and marks are drawn over the button, do not change it, do not affect each other and are gone after a restart.

### MCP server for AI assistants

With the optional program `streamdeck-linux-gui-mcp`, AI assistants that support the [Model Context Protocol](https://modelcontextprotocol.io) can work with the buttons of the running program. It needs Python 3.11 or newer and the package `mcp`. An example with pipx and Claude Code:

```bash
pipx inject streamdeck-linux-gui "mcp>=2.4,<3"
claude mcp add streamdeck -- "$(pipx environment --value PIPX_LOCAL_VENVS)/streamdeck-linux-gui/bin/streamdeck-linux-gui-mcp"
```

| Tool | What it does |
|---|---|
| `get_page`, `get_button`, `find_buttons` | read a page or all states of a button, or search all pages |
| `render_page` | returns a picture of a page or a button |
| `set_appearance` | changes text, icon, colors, font size and alignment |
| `move_buttons`, `copy_buttons`, `clear_buttons` | move, copy and empty buttons, also on other pages |
| `undo` | takes back the last changes made through the server |
| `add_page`, `remove_page` | add and remove pages |
| `add_button_state`, `remove_button_state`, `show_button_state` | work with buttons that have several states |
| `set_brightness`, `sleep`, `set_badges` | brightness, display off, badges |
| `show_page` | shows a page on the Stream Deck |
| `set_action` | changes what a button does (command, keys, text, page, state, brightness), only with `--allow-actions` |
| `press_button` | presses a button, only with `--allow-press` |

The last two can start any program, so they are off by default. Both need the current command of the button and do nothing if it is a different one. They also ask the client to confirm each call with you, but whether that happens is up to the client. The assistant sees the texts and commands of your buttons, so don't keep passwords in them.

### Reply and exit code

By default, `streamdeckc` only sends the command and does not report whether it worked. With `--reply`, it waits, prints the reply as JSON and exits with 1 if the command failed. Commands that return something or work on several buttons always do this.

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

Command names are lowercase here. For `set_buttons`, the list goes into the field `buttons`, for `move_buttons` into `moves`, for `copy_buttons` into `copies`, for `clear_buttons` into `buttons`, for `set_badges` into `badges` and for `set_marks` into `marks`. The options `undoable`, `toggle` and `force` are fields with `true`. `get_image` returns the PNG file in the field `image`, encoded with base64. `press_button` takes an optional `expected_command` and does nothing if the button has another command. The commands that already exist in the original, and those for colors and font size, also need the field `deck`, and `page` if they change a button. Both can be `null`.

#### Views

`show_view` covers the current page with finished pictures, for example to show the state of a program. No page is changed or saved. Each entry in `buttons` has the fields `button` and `image` (a PNG file, encoded with base64), and optionally `command` and `close`. With `"close": true`, a key press also closes the view. Buttons without an entry stay black and do nothing.

The view closes with `hide_view`, on a page switch, or after `timeout` seconds (10 by default). To keep it open or to change it, send it again before that with `"renew": true`. Then only changed buttons are drawn, and a view that was closed on the Stream Deck stays closed; the reply says `"open": false`. These two commands only exist on the socket.

### Compatibility with the original

The Python package, the commands (`streamdeck`, `streamdeckc`) and the configuration file have the same names as in the original, so install only one of the two. The version of this fork ends in `+fork.N`.

The configuration file has the same format version as in the original. The only new field, `switch_page_action`, is written only if it is set. The original ignores it, uses `switch_page` instead and drops the field when it saves.

## Help

* [How to enter commands, keys and text](docs/index.md#help)
* [Troubleshooting](docs/troubleshooting.md)
* If **Press Keys** or **Write Text** does nothing, check the access to `uinput`. The udev rules from the installation allow it.
* Scripts need a first line such as `#!/bin/bash`.
* If the Stream Deck is not found, unplug it and plug it in again, or try another USB port.

Please do not report problems with this fork to the original project.

## License

[MIT](LICENSE), like the original.
