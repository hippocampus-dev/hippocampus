.DEFAULT_GOAL := dev

ENTRYPOINT := $(dir $(abspath $(firstword $(MAKEFILE_LIST))))
MODEL_DIRECTORY ?= $(HOME)/.cache/neocr
TORCH_BACKEND ?= cu130
RECOGNIZER ?= paddleocr-vl-1.8-stockmark-ocr-lightonocr
BENCHMARK_DIRECTORY ?= $(HOME)/.cache/neocr-benchmark

.PHONY: fmt
fmt:
	@uvx ruff format

.PHONY: lint
lint:
	@uvx ruff check --fix

.PHONY: all
all: fmt lint
	@

.PHONY: e2e
e2e:
	@./e2e.sh $(RECOGNIZERS)

.PHONY: install
install:
	@uv sync --frozen --extra $(TORCH_BACKEND)

# Rootless Docker maps the container's root, not its nonroot user, to the invoking user who owns MODEL_DIRECTORY
.PHONY: download
download:
	@docker build -t neocr-downloader $(ENTRYPOINT)downloader
	@mkdir -p $(MODEL_DIRECTORY)
	@docker run --rm --user 0:0 --mount type=bind,src=$(MODEL_DIRECTORY),dst=/home/nonroot neocr-downloader

.PHONY: download-benchmark
download-benchmark:
	@./benchmark/download.sh $(BENCHMARK_DIRECTORY)
	@docker build -t neocr-benchmark $(ENTRYPOINT)benchmark

.PHONY: predict
predict: install
	@BENCHMARK_DIRECTORY=$(BENCHMARK_DIRECTORY) RECOGNIZER=$(RECOGNIZER) uv run --extra $(TORCH_BACKEND) -- python -m benchmark.predict

.PHONY: score
score: install
	@BENCHMARK_DIRECTORY=$(BENCHMARK_DIRECTORY) RECOGNIZER=$(RECOGNIZER) uv run --extra $(TORCH_BACKEND) -- python -m benchmark.score

.PHONY: dev
dev: install
	@RECOGNIZER=$(RECOGNIZER) watchexec -N -c -rw $(ENTRYPOINT) --stop-signal SIGKILL uv run --extra $(TORCH_BACKEND) -- python main.py
