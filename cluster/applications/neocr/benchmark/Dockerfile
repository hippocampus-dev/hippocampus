# syntax=docker/dockerfile:1.4

FROM python:3.11-trixie
LABEL org.opencontainers.image.source="https://github.com/hippocampus-dev/hippocampus"

RUN echo "nonroot:x:65532:65532::/home/nonroot:/usr/sbin/nologin" >> /etc/passwd
RUN echo "nonroot:x:65532:" >> /etc/group
RUN mkdir /home/nonroot && chown nonroot:nonroot /home/nonroot

# CDM renders formulas with pdflatex and ImageMagick, and Chinese ones with CJK.sty: https://github.com/opendatalab/OmniDocBench/blob/main/metrics/cdm/README.md
RUN --mount=type=cache,target=/var/cache/apt/archives --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update -y && \
    apt-get upgrade -y && \
    apt-get install -y --no-install-recommends git texlive-full imagemagick ghostscript fonts-noto-cjk

ARG OMNIDOCBENCH_COMMIT=f814e8de2062c63bf14ad003055ffadd3dc832e9
RUN git init -q /opt/OmniDocBench && \
    git -C /opt/OmniDocBench remote add origin https://github.com/opendatalab/OmniDocBench.git && \
    git -C /opt/OmniDocBench fetch -q --depth 1 origin ${OMNIDOCBENCH_COMMIT} && \
    git -C /opt/OmniDocBench checkout -q FETCH_HEAD
# pyproject.toml of OmniDocBench pins numpy 1.24.4 but leaves the pyarrow and datasets evaluate pulls in to resolve to releases that need numpy 2
RUN --mount=type=cache,target=/root/.cache/pip pip install -e /opt/OmniDocBench "pyarrow==15.0.2" "datasets==2.21.0"

RUN mkdir /work && chown nonroot:nonroot /work
WORKDIR /work
USER 65532

ENV PYTHONUNBUFFERED=1
ENV HF_HOME=/tmp/huggingface
# The per-formula images CDM draws otherwise, which nothing reads
ENV CDM_SAVE_VIS=0
ENTRYPOINT ["python", "/opt/OmniDocBench/pdf_validation.py", "--config", "/work/end2end.yaml"]
