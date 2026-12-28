# taurin

<!-- TOC -->
* [taurin](#taurin)
  * [Features](#features)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

taurin is a Tauri-based desktop utility application built with Rust backend and Preact frontend.

## Features

- Global shortcut to toggle the application window
- AI-powered monitor explanation (screenshot analysis via OpenAI-compatible API)
- Realtime translation of the desktop audio with an overlay
- GitHub repository creation from a CSV file
- Spotify currently playing overlay
- Voice input transcribed locally with Whisper (desktop only)
- tmux silence overlay
- Window position reset from the Settings page
- Auto-start and auto-update support
- Chrome Native Messaging host (`dev.kaidotio.taurin`)
- Persistent settings via tauri-plugin-store

## Usage

| Feature | Requirement |
|---------|-------------|
| GitHub repository creation | A CSV file with a `repository,description,visibility` header |
| Voice input | The CUDA build and an NVIDIA GPU |
| Auto-update | Google sign-in through tauri-releases and a clock within 5 minutes of it, except in hippocampus-dev/hippocampus builds |

## Development

```sh
$ make dev
```

`npm run dev:cuda` runs the desktop application with voice input, which only the CUDA build has, and needs a CUDA toolkit with `nvcc` on `PATH`:

```sh
$ npm run dev:cuda
```
