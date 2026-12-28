# neocr

<!-- TOC -->
* [neocr](#neocr)
  * [Features](#features)
  * [Usage](#usage)
    * [Recognizers](#recognizers)
    * [Recognizer comparison](#recognizer-comparison)
  * [Development](#development)
    * [Benchmarking](#benchmarking)
    * [E2E Testing](#e2e-testing)
  * [Deployment](#deployment)
<!-- TOC -->

neocr is a FastAPI server that reads the text, tables, formulas and charts of images and PDFs into blocks with their bounding boxes.

## Features

- [x] OCR of images and PDFs into blocks in reading order

## Usage

`/docs` describes the fields of `/v1/ocr`.
`PDF_DPI` (by default 400), `PAGE_BATCH_SIZE` (by default 8) and `MAX_UPLOAD_SIZE` (by default 32MiB) set the PDF rendering resolution, the pages read together and the largest upload.

```sh
$ curl -sSf -F document=@minutes.png http://127.0.0.1:8080/v1/ocr
```

### Recognizers

`RECOGNIZER` names the entry of `config.yaml` the server loads.

| `type` | Models |
|--------|--------|
| `lightonocr` | [LightOnOCR-3-4B](https://huggingface.co/lightonai/LightOnOCR-3-4B) |
| `paddleocr-vl` | [PP-DocLayoutV4](https://huggingface.co/PaddlePaddle/PP-DocLayoutV4_safetensors), then [PaddleOCR-VL-1.8](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8) for each region |
| `stockmark-ocr` | [Stockmark-OCR](https://huggingface.co/stockmark/Stockmark-OCR) |
| `fallback` | the recognizers `recognizers` names, in turn until one does not stop short |
| `kana` | `recognizer`, then `japanese` again on pages where the first wrote Japanese |
| `figures` | `recognizer`, then `figures` on the pictures the first leaves empty |

| Field | Applies to | Effect |
|-------|------------|--------|
| `model` | `lightonocr`, `paddleocr-vl`, `stockmark-ocr` | the model's directory under `MODEL_DIRECTORY` |
| `layout_model` | `paddleocr-vl` | the layout model's directory under `MODEL_DIRECTORY` |
| `max_new_tokens` | `lightonocr`, `paddleocr-vl`, `stockmark-ocr` | the most tokens generated per page or region |
| `longest_edge` | `lightonocr` | the longest edge in pixels a page is shrunk to, by default 2048 |
| `temperature`, `top_p` | `lightonocr` | sampling parameters, by default 0.2 and 0.9 |
| `threshold` | `paddleocr-vl` | the lowest layout score kept, by default 0.3 |
| `gpu_memory_utilization` | `lightonocr`, `paddleocr-vl`, `stockmark-ocr` | the share of GPU memory vLLM takes |
| `vllm` | `lightonocr`, `paddleocr-vl`, `stockmark-ocr` | extra keyword arguments of [`vllm.LLM`](https://docs.vllm.ai/en/latest/api/vllm/index.html#vllm.LLM), such as `quantization: fp8` |
| `dtype` | `lightonocr`, `paddleocr-vl`, `stockmark-ocr` | `bfloat16` (default), `float16` or `float32` |
| `recognizers` | `fallback` | two or more entries of `config.yaml` |
| `recognizer`, `japanese` | `kana` | the entries reading every page and reading Japanese pages again |
| `pattern` | `kana` | the regular expression marking a page as Japanese, by default hiragana and katakana |
| `kanji_share` | `kana` | the share of Japanese-only kanji forms marking a page as Japanese, by default 0.04, or 0 to use `pattern` alone |
| `recognizer`, `figures` | `figures` | the entries reading every page and reading the pictures |
| `categories` | `figures` | the block categories read again, by default `chart`, `image` and `figure` |

A `fallback`, `kana` or `figures` keeps every model it names loaded at once, so `paddleocr-vl-1.8-stockmark-ocr-lightonocr` takes up to 17.9GiB of GPU memory.

### Recognizer comparison

Measured with `make predict` and `make score` on an NVIDIA RTX 4000 SFF Ada (20GB).
Overall is OmniDocBench's score over every page of OmniDocBench-JASyn (518) and OmniDocBench (1,651), or over the 200 pages `SAMPLE=200` picks where marked, leaving out images, charts and figures.
CER is over the 100 pages of JSSODa-test `SAMPLE=100` picks, lower being better.
Time per page is the time for a batch of 32 pages divided among them.

| Models | `type` | Weights license | Commercial use | OmniDocBench-JASyn Overall | JSSODa-test CER | OmniDocBench Overall | Time per page |
|--------|--------|-----------------|----------------|----------------------------|-----------------|----------------------|---------------|
| PP-DocLayoutV4 and PaddleOCR-VL-1.8, then Stockmark-OCR where they write kana, and LightOnOCR-3-4B in FP8 for the pictures they leave empty | `figures` | Apache-2.0 | Yes | 93.33 | 0.09% | 98.15 among 200 | 1.1–4.9s |
| PP-DocLayoutV4 and PaddleOCR-VL-1.8, then Stockmark-OCR where they write kana | `kana` | Apache-2.0 | Yes | 93.20 | 0.09% | 98.16 among 200 | 0.9–1.9s |
| Stockmark-OCR | `stockmark-ocr` | Apache-2.0 | Yes | 92.93, stopping short on 2 pages | 0.09% | 84.91 among 200, stopping short on 11 pages | 0.7–3.0s |
| PP-DocLayoutV4 and PaddleOCR-VL-1.8, then LightOnOCR-3-4B where they stop short | `fallback` | Apache-2.0 | Yes | 88.49 | | | 3.0s |
| PP-DocLayoutV4, then PaddleOCR-VL-1.8 | `paddleocr-vl` | Apache-2.0 | Yes | 88.20, stopping short on 15 pages | 0.54% | 98.16 among 200 | 0.3–1.1s |
| PP-DocLayoutV3, then PaddleOCR-VL-1.6 | none, removed | Apache-2.0 | Yes | 84.13 | 3.1% | | 6s |
| Qwen3.5-OCR-JP-2B | none, removed | Apache-2.0 | Yes | 77.41 | 19.2% | | 16–33s |
| LightOnOCR-3-4B | `lightonocr` | Apache-2.0 | Yes | 85.91, stopping short on 24 pages | 1.70% | 87.83 among 200, stopping short on 20 pages | 3.3–18.8s |
| PP-DocLayoutV4, then Qwen3.5-OCR-JP-2B for each region but tables and formulas | none, removed | Apache-2.0 | Yes | behind PaddleOCR-VL-1.8 alone among 50 pages | | | 27s |
| MinerU2.5-Pro | none, not added | Apache-2.0 | Yes | not compared | | | |
| Chandra OCR 2 | none, not added | modified OpenRAIL-M | Only for research, personal use and organizations under $2M in funding or revenue | not compared | | | |

## Development

`make download` fetches the models into `MODEL_DIRECTORY` (by default `~/.cache/neocr`).

```sh
$ make download
$ make dev
$ make dev RECOGNIZER=lightonocr
```

### Benchmarking

| Target | Effect |
|--------|--------|
| `make download-benchmark` | fetches OmniDocBench, OmniDocBench-JASyn and JSSODa-test into `BENCHMARK_DIRECTORY` (by default `~/.cache/neocr-benchmark`) and builds the `neocr-benchmark` image |
| `make predict` | reads `DATASET` (`omnidocbench`, `omnidocbench-jasyn` or `jssoda`) through `RECOGNIZER`, `SAMPLE` pages if set |
| `make score` | scores what `make predict` read |

```sh
$ make download-benchmark
$ DATASET=omnidocbench-jasyn SAMPLE=100 make predict score
```

### E2E Testing

`make e2e` sends sample images to `/v1/ocr` through each recognizer, or those `RECOGNIZERS` names, and writes the responses to `results/{name}/`.

```sh
$ make e2e
$ make e2e RECOGNIZERS=lightonocr
```

## Deployment

`cluster/manifests/neocr` serves pods in the mesh `paddleocr-vl-1.8-stockmark-ocr-lightonocr` by default and `lightonocr` with `?recognizer=lightonocr`, answering 504 after 600 seconds and reading the models from `/srv/nfs/.cache/neocr` on the minikube host.

```sh
$ make download MODEL_DIRECTORY=/srv/nfs/.cache/neocr
$ curl -sSf -F document=@minutes.png 'http://neocr.neocr.svc.cluster.local/v1/ocr?recognizer=lightonocr'
```
