# confidant

<!-- TOC -->
* [confidant](#confidant)
  * [Features](#features)
  * [Requirements](#requirements)
  * [Usage](#usage)
    * [Switch](#switch)
    * [Keys](#keys)
    * [Confine](#confine)
  * [Development](#development)
<!-- TOC -->

confidant is a resident desktop utility that switches windows and confines the pointer on its own hotkeys.

## Features

- [x] Switch between the windows on the current monitor on X11
- [x] Switch between the windows on the current monitor on Windows
- [x] Confine the pointer to the monitor showing it on X11 until the key is pressed again
- [x] Confine the pointer to the monitor showing it on Windows until the key is pressed again

## Requirements

| Platform | Requirement |
|----------|-------------|
| X11 | RandR 1.5, XFixes 5, XKB, `fc-match`, and a window manager publishing `_NET_CLIENT_LIST_STACKING` and honoring `_NET_ACTIVE_WINDOW` |
| Windows | Running at an integrity level no lower than the windows it switches to |

## Usage

Run `confidant` in the desktop session, giving each key as an X11 keycode on X11 and as a virtual-key code on Windows, where a key another client already grabs on X11 fails the start.

```sh
$ confidant --confine-key 191 --confine-modifier control
```

### Switch

Ctrl+Alt with `--switch-key`, Tab by default, lists the windows on the current monitor in stacking order, or in the order they were shown with `--linear`.

### Keys

| Key | Action |
|-----|--------|
| `--switch-key` | Select the next window |
| Shift with `--switch-key` | Select the previous window |
| Escape | Close the list without switching |
| Releasing Alt | Switch to the selected window |

### Confine

`--confine-key`, Pause by default, held with exactly the `--confine-modifier` keys confines the pointer to the monitor showing it until it is pressed again.

## Development

```sh
$ make dev
```
