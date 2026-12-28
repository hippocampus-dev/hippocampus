# autocomfy

<!-- TOC -->
* [autocomfy](#autocomfy)
  * [Features](#features)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

autocomfy is a web UI for automated ComfyUI workflow execution with result browsing and labeling.

## Features

- Auto-execute ComfyUI workflows in infinite or fixed-count mode
- Real-time progress tracking
- Gallery of generated images, videos and audio
- Filter results by workflow or label
- Label results as good/bad with an optional reason
- View generation prompts alongside results
- Prompt generation via an OpenAI-compatible API from a concept and good-labeled examples

## Usage

Runs as an always-on Docker Compose service at http://autocomfy.127.0.0.1.nip.io (via Envoy), driving the ComfyUI that `setup/hyperv-host/wsl.sh` runs on hyperv-host.

```sh
$ docker compose up autocomfy
```

## Development

```sh
$ export COMFYUI_URL=http://127.0.0.1:8188
$ make dev
```
