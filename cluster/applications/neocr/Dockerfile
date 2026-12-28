# syntax=docker/dockerfile:1.4

FROM python:3.14-slim-bookworm AS builder

RUN --mount=type=cache,target=/root/.cache/pip pip install uv

WORKDIR /opt/builder
COPY pyproject.toml uv.lock /opt/builder/

ARG TORCH_BACKEND=cu130
RUN uv export --frozen --no-hashes --no-dev --format requirements-txt --emit-index-url --extra ${TORCH_BACKEND} > requirements.txt

FROM python:3.14-slim-bookworm
LABEL org.opencontainers.image.source="https://github.com/hippocampus-dev/hippocampus"

RUN echo "nonroot:x:65532:65532::/home/nonroot:/usr/sbin/nologin" >> /etc/passwd
RUN echo "nonroot:x:65532:" >> /etc/group
RUN mkdir /home/nonroot && chown nonroot:nonroot /home/nonroot

RUN --mount=type=cache,target=/var/cache/apt/archives --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update -y && \
    apt-get upgrade -y && \
    apt-get install -y --no-install-recommends libgomp1 gcc libc6-dev

COPY --link --from=builder /opt/builder/requirements.txt /opt/neocr/requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip pip install --upgrade --no-deps -r /opt/neocr/requirements.txt

COPY main.py /opt/neocr/main.py
COPY neocr /opt/neocr/neocr
COPY config.yaml /etc/neocr/config.yaml

USER 65532

ENV PYTHONPATH="/opt/neocr"
ENV PYTHONUNBUFFERED=1
# Triton compiles its CUDA driver module and kernels with gcc into ~/.triton on first use
ENV TRITON_HOME=/tmp
# vLLM writes its configuration and compiled graphs under ~/.config/vllm and ~/.cache/vllm: https://docs.vllm.ai/en/latest/configuration/env_vars.html
ENV VLLM_CONFIG_ROOT=/tmp/vllm
ENV VLLM_CACHE_ROOT=/tmp/vllm
# FlashInfer, which vLLM samples with, makes its workspace under ~/.cache otherwise
ENV FLASHINFER_WORKSPACE_BASE=/tmp
# https://docs.vllm.ai/en/latest/usage/usage_stats.html
ENV VLLM_NO_USAGE_STATS=1
ENTRYPOINT ["python", "/opt/neocr/main.py"]
