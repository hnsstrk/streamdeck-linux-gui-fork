# This file is no longer in use

This file is no longer in use and is kept only for historical reasons.
All changes (including pre-releases) are now visible in the github release page [here](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui/releases)

# Changes in this fork

The releases of this fork are listed here. Everything below is the history of the original project.

## 4.1.5+fork.5 - 23 December 2026

### Features

- `show_view` and `hide_view` on the command socket cover the current page with finished pictures, without changing
  or saving a page. The view closes on a page switch, with a button, or when the program behind it stops renewing it.

### Fixes

- The cache for frames in the format of the device has a limit. It kept every picture that was ever shown.

## 4.1.5+fork.4 - 20 December 2026

### Features

- `SET_MARKS` shows a colored bar at the left edge of buttons without changing them, for example for programs that
  are running. Marks and badges do not affect each other.

## 4.1.5+fork.3 - 20 December 2026

### Features

- An optional MCP server, `streamdeck-linux-gui-mcp`. With it, AI assistants can read, find, draw, change and move
  buttons. Changing actions and pressing buttons has to be allowed with an option each.
- `MOVE_BUTTONS` moves complete buttons with all their states, also to other pages.
- `GET_IMAGE` saves a picture of a page or a button. The page does not have to be shown.
- `PRESS_BUTTON` does the same as a key press.
- `COPY_BUTTONS`, `CLEAR_BUTTONS`, `ADD_PAGE`, `REMOVE_PAGE`, `ADD_BUTTON_STATE` and `REMOVE_BUTTON_STATE`.
- `UNDO` takes back changes that were sent with `--undoable`.
- `SLEEP` switches the display off. The next key press only switches it on again.
- `SET_BADGES` shows short texts in the corner of buttons without changing them.
- `SET_BUTTONS` also sets keys, text to write, brightness and state switches, and works on any button state.
- `streamdeck_ui.cli.client` is a client for the command socket that only needs the standard library.

## 4.1.5+fork.2 - 20 December 2026

### Features

- Buttons can switch to the next or previous page, or back to the page they were opened from ("Page action").
  Next and previous switch between the pages which have such a button.
- `{page}` and `{pages}` in a button text show the page number and the number of pages. Pages with a next or
  previous button count only those pages.
- New commands: `NEXT_PAGE`, `PREVIOUS_PAGE`, `BACK`, `SET_SWITCH_PAGE_ACTION`, `SET_HORIZONTAL_ALIGNMENT`,
  `SET_BUTTONS`, `GET_BUTTON` and `GET_PAGE`.
- `SET_BUTTONS` changes many buttons at once. It checks everything first, saves once and draws each button once.
- The command socket replies on request, with `--reply` or `"reply": true`.

### Fixes

- Commands run in the main thread, so they no longer collide with key presses or use the window from another thread.
- The command socket reads large messages completely and drops clients that stop sending.
- Commands for missing pages, buttons or button states are rejected. Before, they created such a page.
- `SET_PAGE` selects the right tab if a page was removed.
- `SET_STATE` no longer changes the state of another button that is selected in the window.
- A button which switches both page and state changes the state on its own page.
- Setting a color, font or font size to its default again does not save and draw anymore.
- The program no longer freezes if the Stream Deck is unplugged while a button is drawn.

### Compatibility

- The configuration file keeps its version. The new field `switch_page_action` is only written if it is set. The
  original project ignores it, uses `switch_page` instead and drops the field when it saves.

## 4.1.5+fork.1 - 20 December 2026

- New commands: `SET_BACKGROUND_COLOR`, `SET_FONT_COLOR` and `SET_FONT_SIZE`.

# Upgrade

To upgrade to the latest version, run:

```bash
python -m pip install streamdeck-ui --user --upgrade
```

> Note you may have to use `python3`, `python3.10` etc. depending on your operating system and Python version.

# Change log

## 2.0.16 - TBD

## Features

- Added ~ path expansion for icons.

## Fixes

- Fix error when pressing Streamdeck Pedal.

## 2.0.15 – 8 March 2023

### Features

- Added support for Stream Deck Pedal.

## 2.0.14 – 4 Mar 2023

### Features

- Ensure only one instance can run (prevents settings file corruption).
- Press `Ctrl+c` in terminal to quit.
- Supports systemd install and added documentation.

## 2.0.13 – 27 Feb 2023

### Fixes

- Requirement for Python < 3.11 removed.
- Switched to pyside6.

### Features

- Added support for a new sub-variant of the StreamDeck XL.
- Allow Stream Deck UI to start, even if virtual keyboard won't work.
- Improved troubleshooting messages.
- Updated documentation and installation guides.

## 2.0.6 – 23 Sep 2022

### Fixes

- Image drag/drop from external applications.
- Dimmer not working properly.

## 2.0.5 – 18 Sep 2022

### Features

- Support for new Stream Deck Mini.

### Fixes

- Fix install under Fedora 36 (pillow dependency version bump).

## 2.0.4 – 29 Apr 2022

### Features

- Recover from a suspend/resume cycle.

### Fixes

- Button icon stuck in pushed state when changing from page 1.
- Remove python3-xlib dependency.

## 2.0.3 – 6 Mar 2022

### Features

- UI starts up even if no Stream Deck attached.
- SVG file type support.
- Keys widget now has examples built in.
- Help menu with links to websites.
- About dialog shows application version and primary dependency versions.
- Support hex key codes in Key Press. For example, 0x74.
- Support vertical text alignment.
- New display system:
  - User interface shows same image as Stream Deck.
  - Text overlay on top of image, with automatic font outline.
  - Buttons image change when pressed (visual feedback).
  - Animated GIF support.
  - CPU indicator for display processing.

### Fixes

- Tray context menu not interrupted by window activation.

## 1.1.3 – 2 Feb 2022

### Features

- Support for Stream Deck MK.2 added.
- Remember previous image selection directory.
- Auto dim to a configurable percentage.
- Drag and drop icons onto buttons from file browser.
- Follow the settings file location if symbolic link.

### Fixes

- Works with Python 3.10 (resolves Fedora 35 install).

## 1.1.2 – April 30, 2021

### Fixes

- Regression with multi-character keys.

## 1.1.1 – April 29, 2021

### Features

- Open main window from tray with Configure… menu item.
- Dim the display from tray.
- Supports variable delay duration in Key press action.

### Fixes

- On exit, reset the display to 50% brightness.
- Documentation for Ubuntu 18.04 added.

## 1.1.0 – April 20, 2021

### Features

- Automatically dim the display after a configurable amount of time.

## 1.0.7 – April 6, 2021

### Features

- Drag and drop support for rearranging buttons around in UI.
- Launches minimized with `-n` or `--no-ui`.
- Window title has been updated to `Stream Deck UI`.
- A remove image button has been added. Cancelling during image selection no longer removes image.
- Image selection button defaults to previous image path, if there is one.
- Reset to the standby image after exiting. This makes it easy to see if streamdeck-ui is running or not.
- Supports `delay` in Key Press action to add a 0.5 second delay.
- Supports `plus` and `comma` in the Key Press action to output `+` and `,` respectively.
- Separator added between Exit and other menu items.
- Avoid unnecessary writes to settings file.
- Improved parsing of command line arguments for launching programs.

### Fixes

- Missing button image error handling added.
- Avoid losing configuration if there is an exception while writing file.
- Updated to streamdeck 0.8.4 to improve stability.
- Updated to Pillow 8.2 to improve stability and fixes JPEG artifacts.
- Fixed race condition where streamdeck buttons get scrambled.
- Fixed `core dumped` error when exiting.
- Improved error handling for invalid command or key press actions.
- Fixed black on black color issue on UI buttons.
- Removed requirement for plugdev group.
- Waits for Stream Deck to be attached on start up.

## 1.0.2 – November 25, 2019

- Updated driver requirement to enable full compatibility with XL.

## 1.0.1 – October 8, 2019

- Initial API stable release.
