# rust_de_llama

<!-- TOC -->
* [rust_de_llama](#rust_de_llama)
  * [Features](#features)
  * [Requirements](#requirements)
  * [Development](#development)
<!-- TOC -->

rust_de_llama is a Rust HTTP server that provides an OpenAI-compatible chat completion and speech synthesis API powered by llama.cpp.

## Features

- [x] `POST /v1/chat/completions`, with spoken replies for `modalities: ["text", "audio"]`
- [x] `POST /v1/audio/speech` from `[audio_pipelines]` in `models/models.toml`
- [x] Speech from text
- [ ] Speech from the thinker's hidden states

## Requirements

The CPU build targets `x86-64-v3`; override it for older hardware with `RUST_DE_LLAMA_MARCH` at build time:

```sh
$ export RUST_DE_LLAMA_MARCH=x86-64-v2
```

`make dev` builds the `cuda` feature, which needs a CUDA toolkit; `CUDACXX` selects an `nvcc` other than the one on `PATH`:

```sh
$ export CUDACXX=/opt/cuda/bin/nvcc
```

## Development

```sh
$ make dev
```
