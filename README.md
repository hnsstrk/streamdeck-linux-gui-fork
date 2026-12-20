# streamdeck-linux-gui (personal fork)

> [!IMPORTANT]
> **This is a fork of [streamdeck-linux-gui](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui).** It is not affiliated with the original project. Thanks to its authors and contributors, whose work this is built on.
>
> **This fork is developed with AI.** The changes compared to the original are written by AI (Claude Code).
>
> **It exists because of a personal need.** There is no support, no roadmap and no promise that it is suitable for anyone else. If you are looking for the stable original, please use [streamdeck-linux-gui](https://github.com/streamdeck-linux-gui/streamdeck-linux-gui).

## What is different in this fork

Based on version 4.1.5 of the original. `streamdeckc` can also change the colors and the font size of a button:

```bash
# Background color, as #rrggbb
streamdeckc --action SET_BACKGROUND_COLOR --page 0 --button 3 --color "#8b1a1a"

# Font color, as #rrggbb
streamdeckc --action SET_FONT_COLOR --page 0 --button 3 --color "#ffffff"

# Font size, from 6 to 72
streamdeckc --action SET_FONT_SIZE --page 0 --button 3 --size 18
```

Pages and buttons are counted from 0. Without `--page`, the active page is used. The values are saved in the configuration.

The Python package, the commands (`streamdeck`, `streamdeckc`) and the configuration file have the same names as in the original, so install only one of the two. The version of this fork ends in `+fork.N`.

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
