# syntax=docker/dockerfile:1.4

FROM python:3.14-slim-bookworm
LABEL org.opencontainers.image.source="https://github.com/hippocampus-dev/hippocampus"

RUN echo "nonroot:x:65532:65532::/home/nonroot:/usr/sbin/nologin" >> /etc/passwd
RUN echo "nonroot:x:65532:" >> /etc/group
RUN mkdir -p /home/nonroot/.cache && chown -R nonroot:nonroot /home/nonroot

RUN --mount=type=cache,target=/var/cache/apt/archives --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update -y && \
    apt-get upgrade -y && \
    apt-get install -y --no-install-recommends git build-essential python3-dev libglfw3-dev libgles2-mesa-dev pkg-config ffmpeg

USER 65532

WORKDIR /home/nonroot

# docker-compose/comfyui/custom_nodes/idle_unload.py reads ComfyUI internals, so confirm it still frees VRAM after changing this version
RUN git clone https://github.com/comfyanonymous/ComfyUI -b v0.12.3 --depth 1 /home/nonroot/ComfyUI

WORKDIR /home/nonroot/ComfyUI

# The xformers 0.0.35 wheel is built for torch 2.10.0+cu128 and cannot load its C++/CUDA extensions on any other torch
RUN --mount=type=cache,target=/home/nonroot/.cache/pip,uid=65532,gid=65532 \
    pip install torch==2.10.0 torchvision==0.25.0 torchaudio==2.10.0 --index-url https://download.pytorch.org/whl/cu128 && \
    pip install -r requirements.txt xformers==0.0.35

RUN git clone https://github.com/ltdrdata/ComfyUI-Manager /home/nonroot/ComfyUI/custom_nodes/comfyui-manager

ENTRYPOINT ["python", "main.py"]
CMD ["--listen", "0.0.0.0", "--port", "8188"]
