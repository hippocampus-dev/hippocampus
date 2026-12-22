.DEFAULT_GOAL := dev

ENTRYPOINT := $(dir $(abspath $(firstword $(MAKEFILE_LIST))))
MODEL_DIRECTORY ?= $(HOME)/.cache/privacy-filter

.PHONY: fmt
fmt:
	@uvx ruff format

.PHONY: lint
lint:
	@uvx ruff check --fix

.PHONY: all
all: fmt lint
	@

.PHONY: install
install:
	@uv sync --frozen

# Rootless Docker maps the container's root, not its nonroot user, to the invoking user who owns MODEL_DIRECTORY
.PHONY: download
download:
	@docker build -t privacy-filter-downloader $(ENTRYPOINT)downloader
	@mkdir -p $(MODEL_DIRECTORY)
	@docker run --rm --user 0:0 --mount type=bind,src=$(MODEL_DIRECTORY),dst=/home/nonroot privacy-filter-downloader

.PHONY: dev
dev: install
	@watchexec -N -c -rw $(ENTRYPOINT) --stop-signal SIGKILL uv run -- python main.py

.PHONY: FORCE
FORCE:
