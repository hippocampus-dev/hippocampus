# teleput

<!-- TOC -->
* [teleput](#teleput)
  * [Features](#features)
  * [Requirements](#requirements)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

teleput is a keyboard and mouse sharing tool that forwards input from an X11 host to a Wayland, X11 or Windows host on the LAN, shares clipboard text with a Wayland or X11 host and lends the X11 host's microphone to it.

## Features

- [x] Mutual TLS with certificates pinned at pairing time
- [x] Move between the hosts by crossing the shared screen edge
- [x] Lock the pointer to the current host with `--lock-key`, Scroll Lock by default
- [x] One client on each edge given to `--edge`
- [x] Keyboard, mouse buttons, absolute pointer motion and wheel
- [x] Clients with more than one screen region
- [x] Clipboard text in both directions
- [ ] Clipboard text large enough for X11 to transfer it with INCR
- [x] The server's microphone as a `teleput microphone` source on every client

## Requirements

| Side | Requirement |
|------|-------------|
| Server | X11 with XInput 2.2, XFixes and XKB, and `pw-record` |
| Client on Wayland | The RemoteDesktop portal with `ConnectToEIS`, the Clipboard portal or `zwlr_data_control_manager_v1`, and `pw-cat` |
| Client on X11 | X11 with XTest and XFixes, and `pw-cat` |
| Client on Windows | An integrity level no lower than the windows it controls |

Both sides must use the same keyboard layout.

## Usage

Run the server in the X11 session and the client in the Wayland, X11 or Windows session with the server's address.

```sh
$ teleput server --edge right
$ teleput client arch.local:24801
```

The first connection pairs the two machines after each side asks to confirm that the fingerprints printed as `peer` and `this machine` match.
To pair again after a certificate changes, delete the pin file under `$XDG_CONFIG_HOME/teleput/` (`%APPDATA%\teleput\` on Windows) on the side that rejects the peer and restart it.
The client on Wayland asks for the RemoteDesktop permission on its first run.

## Development

Building the Windows client on Linux takes the `x86_64-w64-mingw32-gcc` cross compiler and the `x86_64-pc-windows-gnu` target.

```sh
$ rustup target add x86_64-pc-windows-gnu
$ cargo build --release -p teleput --target x86_64-pc-windows-gnu
```
