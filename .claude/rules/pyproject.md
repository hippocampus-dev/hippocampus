---
paths:
  - "**/pyproject.toml"
---

* Put a `.python-version` written by `uv python pin {major}.{minor}` beside every `pyproject.toml` that declares `requires-python`, at the {major}.{minor} of its `requires-python` lower bound - `requires-python` only bounds the range, so where nothing in it is installed uv takes the newest managed interpreter, which is what `bin/colabofy.sh` meets on Colab since it runs uv with `UV_MANAGED_PYTHON="1"` and ships only the directory it runs from, and `pydantic-core` 2.41.5 then fails to build from source on 3.15
* Source every package of an accelerator extra (`cu130`) that the CPU PyTorch index also publishes from that extra's own PyTorch index or from a wheel URL, never from PyPI (`cluster/applications/neocr/pyproject.toml`'s `[tool.uv.sources]`) - the Dockerfile's `uv export --emit-index-url --extra ${TORCH_BACKEND}` writes the CPU index as an `--extra-index-url` as well, and a pin without a local version (`torchvision==0.29.2`) is satisfied by `0.29.2+cpu`, which pip then installs, so the GPU image runs on CPU builds while `uv lock` and `docker build` both pass
