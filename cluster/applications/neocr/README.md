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

- [x] `POST /v1/ocr` returns the blocks of each page of an image or a PDF in reading order as JSON, each with its category, its bounding box in pixels of the page and its content

## Usage

`/docs` describes the field `/v1/ocr` takes and those it returns, `PDF_DPI` (by default 400) setting the resolution PDF pages are rendered at, `PAGE_BATCH_SIZE` (by default 8) how many pages are held in memory to be read together, and `MAX_UPLOAD_SIZE` (by default 32MiB) the largest `document` it takes.

```sh
$ curl -sSf -F document=@minutes.png http://127.0.0.1:8080/v1/ocr
```

```json
{
  "recognizer": "lightonocr",
  "pages": [
    {
      "page_number": 1,
      "recognizer": "lightonocr",
      "width": 1240,
      "height": 1754,
      "blocks": [
        {"category": "title", "bbox": [98, 109, 384, 175], "format": "markdown", "content": "# 会議議事録", "continued": false},
        {"category": "table", "bbox": [99, 398, 1002, 610], "format": "html", "content": "<table>...</table>", "continued": false}
      ],
      "truncated": false
    }
  ]
}
```

### Recognizers

`RECOGNIZER` names the entry of `config.yaml` the server loads, one for each process.

| `type` | Models | Weights license | Bounding boxes |
|--------|--------|-----------------|----------------|
| `lightonocr` | [LightOnOCR-3-4B](https://huggingface.co/lightonai/LightOnOCR-3-4B) | Apache-2.0 | given with each block by the model itself |
| `paddleocr-vl` | [PP-DocLayoutV4](https://huggingface.co/PaddlePaddle/PP-DocLayoutV4_safetensors), then [PaddleOCR-VL-1.8](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8) for each region it finds, reading again with the simplified Chinese forms of kanji suppressed the regions where it wrote them on a page where it wrote kana | Apache-2.0 | those of the regions the layout model finds, or around the text regions it reads together |
| `stockmark-ocr` | [Stockmark-OCR](https://huggingface.co/stockmark/Stockmark-OCR), reading Japanese pages | Apache-2.0 | given with each block by the model itself |
| `fallback` | the recognizers `recognizers` names, each reading a page the one before it stopped short on | those of the recognizer that read the page | those of the recognizer that read the page |
| `kana` | the recognizer `recognizer` names, then the one `japanese` names reading again a page where the first wrote what `pattern` matches or enough kanji in forms only Japanese writes | those of the recognizer that read the page | those of the recognizer that read the page |
| `figures` | the recognizer `recognizer` names, then the one `figures` names reading each block of `categories` the first leaves empty, cut out of the page | those of the recognizers that read the page and its pictures | those of the recognizer that read the page |

| Field | Applies to | Effect |
|-------|------------|--------|
| `model` | `lightonocr`, `paddleocr-vl`, `stockmark-ocr` | the model's directory under `MODEL_DIRECTORY` |
| `layout_model` | `paddleocr-vl` | the layout model's directory under `MODEL_DIRECTORY` |
| `max_new_tokens` | `lightonocr`, `paddleocr-vl`, `stockmark-ocr` | bounds the tokens generated for a page with `lightonocr` and `stockmark-ocr`, by default 4096 and 8192, and for each region or text regions read together with `paddleocr-vl`, by default 4096 |
| `longest_edge` | `lightonocr` | shrinks the page to fit this many pixels before reading it, by default 2048 |
| `temperature`, `top_p` | `lightonocr` | samples the tokens, by default at 0.2 and 0.9 |
| `threshold` | `paddleocr-vl` | leaves out regions scored lower, by default 0.3 |
| `gpu_memory_utilization` | `lightonocr`, `paddleocr-vl`, `stockmark-ocr` | the share of the GPU's memory vLLM takes for the model generating text before it reads a page, by default 0.6, 0.2 and 0.25 |
| `vllm` | `lightonocr`, `paddleocr-vl`, `stockmark-ocr` | keyword arguments of [`vllm.LLM`](https://docs.vllm.ai/en/latest/api/vllm/index.html#vllm.LLM) added to those neocr gives it, replacing any of the same name, such as `quantization: fp8` loading the weights in 8-bit floating point, which for LightOnOCR-3-4B take 5.2GiB of GPU memory |
| `recognizers` | `fallback` | the names of two or more entries of `config.yaml`, read in turn until one does not stop short |
| `recognizer`, `japanese` | `kana` | the names of the entry of `config.yaml` reading every page and of the one reading again those where it wrote Japanese |
| `pattern` | `kana` | the regular expression the text of a page read again matches, by default hiragana and katakana |
| `kanji_share` | `kana` | the smallest share of its kanji written in forms of JIS X 0208 that neither GB 2312 nor Big5 with the ETEN extensions holds at which a page is read again, by default 0.04, or 0 to read again only what `pattern` matches |
| `recognizer`, `figures` | `figures` | the names of the entry of `config.yaml` reading every page and of the one reading the pictures it leaves empty |
| `categories` | `figures` | the categories of the blocks read again, by default `chart`, `image` and `figure` |
| `dtype` | `lightonocr`, `paddleocr-vl`, `stockmark-ocr` | loads the models generating text in `bfloat16` by default, or in `float16` or `float32` |

The models of every recognizer a `fallback`, a `kana` or a `figures` names stay loaded together, which for `paddleocr-vl-1.8-stockmark-ocr-lightonocr` takes up to 17.9GiB of the 20GB GPU `### Recognizer comparison` names while it reads OmniDocBench-JASyn, most of it the shares `gpu_memory_utilization` gives its three models generating text.

### Recognizer comparison

`make predict` and `make score` on an NVIDIA RTX 4000 SFF Ada (20GB) gave the results below, Overall being OmniDocBench's with formulas scored by CDM over every page of OmniDocBench-JASyn (518) and of OmniDocBench (1,651) or over the 200 pages of OmniDocBench `SAMPLE=200` picks where so marked, with the blocks of images, charts and figures left out as OmniDocBench scores no text of them, and lower CER being better over the 100 pages of JSSODa-test `SAMPLE=100` picks, left blank where not measured, and Time per page the time `make predict` took for the 32 pages it hands the recognizer at once, divided among them, which `fallback` reads one by one.

| Models | `type` | Weights license | Commercial use | OmniDocBench-JASyn Overall | JSSODa-test CER | OmniDocBench Overall | Time per page |
|--------|--------|-----------------|----------------|----------------------------|-----------------|----------------------|---------------|
| PP-DocLayoutV4 and PaddleOCR-VL-1.8, then Stockmark-OCR where they write kana, and LightOnOCR-3-4B in FP8 for the pictures they leave empty | `figures` | Apache-2.0 | Yes | 93.33 | 0.09% | 98.15 among 200 | 1.1–4.9s |
| PP-DocLayoutV4 and PaddleOCR-VL-1.8, then Stockmark-OCR where they write kana | `kana` | Apache-2.0 | Yes | 93.20 | 0.09% | 98.16 among 200, no page reaching Stockmark-OCR | 0.9–1.9s with pages reaching Stockmark-OCR |
| Stockmark-OCR | `stockmark-ocr` | Apache-2.0 | Yes | 92.93, stopping short on 2 pages | 0.09% | 84.91 among 200, with tables at 74.34 and stopping short on 11 pages | 0.7–3.0s |
| PP-DocLayoutV4 and PaddleOCR-VL-1.8, then LightOnOCR-3-4B where they stop short | `fallback` | Apache-2.0 | Yes | 88.49 | | | 3.0s |
| PP-DocLayoutV4, then PaddleOCR-VL-1.8 | `paddleocr-vl` | Apache-2.0 | Yes | 88.20, stopping short on 15 pages | 0.54%, 2.5% in four horizontal columns | 98.16 among 200 | 0.3–1.1s |
| PP-DocLayoutV3, then PaddleOCR-VL-1.6 | none, removed | Apache-2.0 | Yes | 84.13 | 3.1% | | 6s |
| Qwen3.5-OCR-JP-2B | none, removed | Apache-2.0 | Yes | 77.41, writing diagrams out as Mermaid until stopped on 54 pages | 19.2%, 110% in three vertical columns | | 16–33s |
| LightOnOCR-3-4B | `lightonocr` | Apache-2.0 | Yes | 85.91, stopping short on 24 pages | 1.70% | 87.83 among 200, with tables at 77.85 and stopping short on 20 pages | 3.3–18.8s |
| PP-DocLayoutV4, then Qwen3.5-OCR-JP-2B for each region but tables and formulas | none, removed | Apache-2.0 | Yes | behind PaddleOCR-VL-1.8 alone among 50 pages | | | 27s |
| MinerU2.5-Pro | none, not added | Apache-2.0 | Yes | not compared, as it needs `mineru-vl-utils` on top of `transformers` | | | |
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
| `make download-benchmark` | fetches OmniDocBench, OmniDocBench-JASyn, JSSODa-test and the evaluation code of JSSODa into `BENCHMARK_DIRECTORY` (by default `~/.cache/neocr-benchmark`), and builds `neocr-benchmark`, an image of 17GB holding the evaluation code of OmniDocBench and the TeX Live its CDM renders formulas with |
| `make predict` | reads the pages of `DATASET` (`omnidocbench`, `omnidocbench-jasyn` or `jssoda`) through `RECOGNIZER` into `predictions/{DATASET}/{RECOGNIZER}/` under `BENCHMARK_DIRECTORY`, `SAMPLE` of them chosen by the hash of their names where it is set, `BATCH_SIZE` (by default 32) at a time, skipping the pages already read there |
| `make score` | scores what `make predict` read, `jssoda` with the evaluation code of JSSODa and the others in `neocr-benchmark`, into `predictions/{DATASET}/{RECOGNIZER}.score/summary.json` under `BENCHMARK_DIRECTORY` |

```sh
$ make download-benchmark
$ DATASET=omnidocbench-jasyn SAMPLE=100 make predict score
```

### E2E Testing

`make e2e` sends images of Japanese documents on Wikimedia Commons to `/v1/ocr` through each recognizer and writes what each returns to `results/{name}/`.
`RECOGNIZERS` narrows them to the recognizers it names, separated by spaces.

```sh
$ make e2e
$ make e2e RECOGNIZERS=lightonocr
```

## Deployment

`cluster/manifests/neocr` runs `paddleocr-vl-1.8-stockmark-ocr-lightonocr` and `lightonocr` each as its own Knative Service scaling to zero, routes the requests a pod in the mesh sends to `http://neocr.neocr.svc.cluster.local` with `?recognizer=lightonocr` to `lightonocr` and any other to `paddleocr-vl-1.8-stockmark-ocr-lightonocr`, answers 504 to a request still being read after 600 seconds, and reads the models from `/srv/nfs/.cache/neocr` on the minikube host.

```sh
$ make download MODEL_DIRECTORY=/srv/nfs/.cache/neocr
$ curl -sSf -F document=@minutes.png 'http://neocr.neocr.svc.cluster.local/v1/ocr?recognizer=lightonocr'
```
