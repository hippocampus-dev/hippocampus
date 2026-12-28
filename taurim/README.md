# taurim

<!-- TOC -->
* [taurim](#taurim)
  * [Features](#features)
  * [Requirements](#requirements)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

taurim is a Tauri-based Android utility application.

## Features

- Multi-timer with card stack UI and swipe navigation
- Background foreground service timer with alarm notifications
- Voice control to stop the ringing alarm
- Timer group save/load
- Wake-on-LAN, on demand or daily at a set time
- Auto-update in release builds

## Requirements

- Android Studio or Android SDK Command Line Tools
- NDK (Side by side) via SDK Manager
- Java Development Kit (JDK) 25+

## Usage

```sh
$ export ANDROID_HOME=~/Android/Sdk
$ make android-init
$ $ANDROID_HOME/platform-tools/adb pair <ip>:<pairing-port> <pairing-code>
$ $ANDROID_HOME/platform-tools/adb connect <ip>:<port>
$ make android-dev
```

| Step | On the phone |
|------|--------------|
| Show Developer options | Tap Build number under Settings > About phone seven times |
| Turn on Wireless debugging | Developer options > Wireless debugging |
| `adb pair`, once per phone | Wireless debugging > Pair device with pairing code shows `<ip>:<pairing-port>` and `<pairing-code>` |
| `adb connect`, only when `adb devices` lists no phone | The Wireless debugging screen shows `<ip>:<port>`, which changes each time Wireless debugging is turned on |

`make android-dev` installs the debug build as `kaidotio.github.io.debug`, beside the released `kaidotio.github.io` rather than over it.

Auto-update needs taurim to be allowed to install unknown apps and, where tauri-releases serves the update, Google sign-in with a device clock within 5 minutes of tauri-releases.

## Development

```sh
$ make dev
```
