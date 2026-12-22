---
paths:
  - "**/*.py"
---

* Follow PEP 8 style guide
* Use full module paths like `collections.abc.Mapping` instead of `from collections.abc import Mapping`
* API services and Slack bots: Use `context_logging` + OpenTelemetry
* Batch jobs and workers: Use `pythonjsonlogger.jsonlogger.JsonFormatter` (JSON in production, plain `logging.Formatter` when `is_debug()`); copy the `JsonFormatter` + handler block from an existing worker `main.py`
* Settings: use `pydantic_settings.BaseSettings` with `SettingsConfigDict(extra="allow", env_file=".env")`, `is_debug()` (`sys.prefix != sys.base_prefix`) and `convert_log_level()` methods; copy from an existing `{package}/settings.py`
* Read a list-valued setting from a comma-separated environment variable through the `inject()` hook in `cluster/applications/bot/bot/settings.py` - pydantic-settings otherwise parses it as JSON
* Use `model.py` (singular) for Pydantic model files, not `models.py`
* FastAPI endpoints a client calls by reading `/docs`, not those whose contract an external API or Slack defines nor `/healthz` and `/metrics`: explain each request or response field whose name and type do not carry its meaning in `description=` of `pydantic.Field` or of the `fastapi` parameter function declaring it (`Form`, `File`, `Header`, `Query`), and the endpoint in a one-sentence docstring (`cluster/applications/neocr/neocr/model.py`, `cluster/applications/meegeren/main.py`) - `/docs`, and the MCP tools `fastapi_mcp` builds from it, are generated from the declarations that validate the request, so the explanation changes with the field, while a copy anywhere else is rechecked by nothing
* FastAPI handlers performing expensive non-streaming downstream calls (LLM/embedding APIs, S3 round-trips): wrap the expensive section with `cancel_on_disconnect(request)` so client disconnect cancels the task; copy `cancellation.py` from an existing adopter (e.g., `cluster/applications/embedding-gateway/embedding_gateway/cancellation.py`)
* Do NOT wrap a handler whose response is the write itself (`/upsert` in `cluster/applications/memory-bank/main.py`, `cluster/applications/embedding-retrieval/main.py` and `cluster/applications/lancer/main.py`) - `_upsert` in `cluster/applications/memory-bank/memory_bank/datastore/qdrant.py` deletes each category's existing memory before writing the merged chunks, so a disconnect between the two loses that memory, and `upsert` in `cluster/applications/embedding-retrieval-loader/embedding_retrieval_loader/wikipedia.py` resends the same batch after its 300-second timeout, so a write that outlasts it is cancelled on every attempt
* Do NOT wrap SSE/streaming handlers that use `sse_buffer` resumability — the producer task is intentionally detached via `_track_background_task`
* Long-lived processes driving Playwright (exporters, renderers): do DOM traversal inside a single `page.evaluate()` rather than walking `ElementHandle`s — memory growth scales with the number of Playwright API calls per page, and disposing handles, relaunching the browser or recycling the `sync_playwright()` context do not reclaim it (example: `cluster/applications/realtime-search-exporter/main.py`)
* Do NOT add periodic `gc.collect()`/`malloc_trim()` against that growth — the client captures a Python stack on every call with no option to disable it, so fewer API calls only lowers the rate and they reclaim nothing on top
* Run an `atheris` target feeding arbitrary input to a function that parses bytes or strings arriving from outside the process (a network peer, a file, a request body) whenever you write or change it, importing that function's module inside `with atheris.instrument_imports():`, catching in it only the exceptions the function raises by design and keeping each input that failed it as a plain `unittest` case rather than committing the target or the `crash-*` file it writes that input to - input from there can be malformed in ways no hand-written test case anticipates, atheris feeds a module imported outside that block blind random input without reporting it, and it reports every exception escaping the target as a crash, so one that lets the function's own rejection through stops at the first malformed input
* Assert in that target, where the code also encodes what it decodes, that re-encoding the decoded value and decoding it again yields the same value, and that decoding the encoding of a value built from the input that the encoder accepts yields that value - a target that only calls the decoder catches crashes but passes a decoder and encoder that disagree, and one that only re-encodes decoded values never hands the encoder a value the decoder does not produce, such as a string whose length the encoder miscounts
* Give code that coordinates coroutines through state they share (deduplicating calls, caching across callers, racing or limiting requests) a `unittest.IsolatedAsyncioTestCase` test asserting its invariant whenever you write or change it, with `loop_factory = staticmethod(functools.partial(looptime.new_event_loop, idle_timeout=1))` - looptime advances the loop's clock without waiting whenever no task is ready, which makes timers deterministic, and a test whose tasks all wait on anything but a timer hangs instead of failing unless `idle_timeout` turns the wait into an error

## Reference

If setting up observability for a new service:
  Read: `.claude/reference/python/observability.md`

If writing tests:
  Read: `.claude/reference/python/testing.md`

If implementing HTTP client with aiohttp or httpx:
  Read: `.claude/reference/python/http-client.md`
