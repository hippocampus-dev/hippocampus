import asyncio
import collections.abc
import concurrent.futures
import contextlib
import datetime
import http
import io
import logging
import threading
import typing

import fastapi
import opentelemetry.context
import opentelemetry.exporter.otlp.proto.grpc.trace_exporter
import opentelemetry.exporter.prometheus
import opentelemetry.instrumentation.fastapi
import opentelemetry.metrics
import opentelemetry.sdk.metrics
import opentelemetry.sdk.resources
import opentelemetry.sdk.trace.export
import opentelemetry.trace
import PIL.Image
import PIL.ImageOps
import prometheus_client
import pypdfium2
import pythonjsonlogger.jsonlogger

import neocr.cancellation
import neocr.loading
import neocr.model
import neocr.recognizer
import neocr.settings
import neocr.telemetry

s = neocr.settings.Settings()

# Inference saturates the GPU, and PDFium allows one thread at a time: https://pypdfium2.readthedocs.io/en/stable/python_api.html#incompatibility-with-threading
executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
# Held through a whole request, so no other request's page runs between its pages
lock = asyncio.Lock()

global_recognizer: neocr.recognizer.Recognizer | None = None


async def startup():
    class JsonFormatter(pythonjsonlogger.jsonlogger.JsonFormatter):
        def __init__(self, *args, **kwargs):
            # https://opentelemetry.io/docs/specs/otel/logs/data-model/
            super().__init__(*args, **kwargs, rename_fields={"message": "body"})

        def add_fields(
            self,
            log_record: dict[str, typing.Any],
            record: logging.LogRecord,
            message_dict: dict[str, typing.Any],
        ):
            now = datetime.datetime.now()
            log_record["name"] = record.name
            log_record["time"] = now.isoformat()
            log_record["severitytext"] = record.levelname

            super().add_fields(log_record, record, message_dict)

    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    if s.is_debug():
        handler.setFormatter(
            logging.Formatter(
                "time=%(asctime)s name=%(name)s severitytext=%(levelname)s body=%(message)s traceid=%(traceid)s spanid=%(spanid)s",
                defaults={"traceid": "", "spanid": ""},
            )
        )
    logging.basicConfig(level=s.convert_log_level(), handlers=[handler])
    provider = opentelemetry.sdk.trace.TracerProvider(
        resource=opentelemetry.sdk.resources.OTELResourceDetector().detect(),
    )
    processor = opentelemetry.sdk.trace.export.BatchSpanProcessor(
        opentelemetry.exporter.otlp.proto.grpc.trace_exporter.OTLPSpanExporter(),
    )
    provider.add_span_processor(processor)
    opentelemetry.trace.set_tracer_provider(provider)

    opentelemetry.metrics.set_meter_provider(
        opentelemetry.sdk.metrics.MeterProvider(
            metric_readers=[opentelemetry.exporter.prometheus.PrometheusMetricReader()],
        )
    )

    global global_recognizer
    global_recognizer = await asyncio.get_running_loop().run_in_executor(
        executor,
        neocr.loading.load_recognizer,
        s.config_file,
        s.recognizer,
        s.model_directory,
        s.device,
    )


@contextlib.asynccontextmanager
async def lifespan(_app: fastapi.FastAPI):
    await startup()
    yield
    executor.shutdown(wait=False, cancel_futures=True)


app = fastapi.FastAPI(lifespan=lifespan)
opentelemetry.instrumentation.fastapi.FastAPIInstrumentor.instrument_app(app)


@app.middleware("http")
async def override_server_error_middleware(request: fastapi.Request, call_next):
    try:
        return await call_next(request)
    except Exception as e:
        neocr.telemetry.logger.error(e, exc_info=True)
        return fastapi.responses.PlainTextResponse(
            http.HTTPStatus.INTERNAL_SERVER_ERROR.phrase,
            status_code=http.HTTPStatus.INTERNAL_SERVER_ERROR,
        )


def get_recognizer() -> neocr.recognizer.Recognizer:
    if global_recognizer is None:
        raise fastapi.HTTPException(http.HTTPStatus.SERVICE_UNAVAILABLE)
    return global_recognizer


# FastAPI validates a dependant's form fields only after its dependencies, so the lock is taken later by what this yields
async def hold_lock(
    request: fastapi.Request,
) -> collections.abc.AsyncIterator[
    collections.abc.Callable[[], collections.abc.Awaitable[None]]
]:
    held = False

    async def acquire() -> None:
        nonlocal held
        async with neocr.cancellation.cancel_on_disconnect(request):
            await lock.acquire()
        held = True

    try:
        yield acquire
    finally:
        if held:
            lock.release()


@app.post("/v1/ocr")
async def ocr(
    request: fastapi.Request,
    document: fastapi.UploadFile = fastapi.File(
        description=f"An image, whose frames are pages in a multi-page TIFF, or a PDF whose pages are rendered at {s.pdf_dpi} DPI, or as large as {PIL.Image.MAX_IMAGE_PIXELS:,} pixels where a page would exceed it, before they are read, up to {s.max_upload_size:,} bytes"
    ),
    recognizer: neocr.recognizer.Recognizer = fastapi.Depends(get_recognizer),
    acquire_lock: collections.abc.Callable[
        [], collections.abc.Awaitable[None]
    ] = fastapi.Depends(hold_lock),
) -> neocr.model.Result:
    """Returns the blocks of each page of the image or PDF in reading order, with their categories, boxes and contents."""
    data = await document.read(s.max_upload_size + 1)
    if len(data) > s.max_upload_size:
        raise fastapi.HTTPException(
            http.HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            f"{document.filename} exceeds {s.max_upload_size} bytes",
        )
    await acquire_lock()
    cancelled = threading.Event()

    def run_in_context(otel_context: opentelemetry.context.Context):
        opentelemetry.context.attach(otel_context)
        image = None
        pdf = None
        # GetHeaderOffset finds the header at any offset up to 1024: https://pdfium.googlesource.com/pdfium/+/refs/heads/main/core/fpdfapi/parser/fpdf_parser_utility.cpp
        if b"%PDF" in data[: 1024 + len(b"%PDF")]:
            try:
                pdf = pypdfium2.PdfDocument(data)
                pdf.init_forms()
            except pypdfium2.PdfiumError as e:
                raise fastapi.HTTPException(
                    http.HTTPStatus.BAD_REQUEST,
                    f"{document.filename} is not a valid PDF",
                ) from e
        else:
            try:
                image = PIL.Image.open(io.BytesIO(data))
            except (OSError, PIL.Image.DecompressionBombError) as e:
                raise fastapi.HTTPException(
                    http.HTTPStatus.BAD_REQUEST,
                    f"{document.filename} is neither a PDF nor a valid image",
                ) from e
        pages = []
        # Closed here rather than by the garbage collector, which may run on another thread
        try:
            # Each frame of a multi-page TIFF is a page, while the further frames of a camera's MPO JPEG are previews of the first
            if pdf is not None:
                count = len(pdf)
            elif image.format == "TIFF":
                count = image.n_frames
            else:
                count = 1
            for first in range(0, count, s.page_batch_size):
                page_images = []
                for index in range(first, min(first + s.page_batch_size, count)):
                    if pdf is None:
                        try:
                            image.seek(index)
                            # NewSubfileType marks a reduced-resolution copy with bit 0 and a transparency mask with bit 2 (TIFF 6.0, section 8)
                            if (
                                image.format == "TIFF"
                                and image.tag_v2.get(254, 0) & 0b101
                            ):
                                continue
                            foreground = PIL.ImageOps.exif_transpose(image).convert(
                                "RGBA"
                            )
                        except OSError as e:
                            raise fastapi.HTTPException(
                                http.HTTPStatus.BAD_REQUEST,
                                f"{document.filename} is neither a PDF nor a valid image",
                            ) from e
                        # Laid on white as PDFium renders a PDF
                        page_images.append(
                            PIL.Image.alpha_composite(
                                PIL.Image.new("RGBA", foreground.size, "white"),
                                foreground,
                            ).convert("RGB")
                        )
                    else:
                        page = pdf[index]
                        width, height = page.get_size()
                        # Bounded as PIL bounds the images it opens, which a large page such as A0 exceeds at PDF_DPI
                        bitmap = page.render(
                            scale=min(
                                s.pdf_dpi / 72,
                                (PIL.Image.MAX_IMAGE_PIXELS / (width * height)) ** 0.5,
                            )
                        )
                        page_images.append(bitmap.to_pil().convert("RGB"))
                        bitmap.close()
                results = recognizer.recognize_pages(page_images, cancelled)
                if cancelled.is_set():
                    break
                for page_image, (blocks, truncated, name) in zip(
                    page_images, results, strict=True
                ):
                    pages.append(
                        neocr.model.Page(
                            page_number=len(pages) + 1,
                            recognizer=name,
                            width=page_image.width,
                            height=page_image.height,
                            blocks=blocks,
                            truncated=truncated,
                        )
                    )
        finally:
            if pdf is not None:
                pdf.close()
        return neocr.model.Result(recognizer=s.recognizer, pages=pages)

    try:
        async with neocr.cancellation.cancel_on_disconnect(request):
            return await asyncio.get_running_loop().run_in_executor(
                executor, run_in_context, opentelemetry.context.get_current()
            )
    except asyncio.CancelledError:
        cancelled.set()
        raise


@app.get("/healthz")
def health() -> str:
    return "OK"


@app.get("/metrics")
def metrics() -> fastapi.Response:
    return fastapi.Response(
        prometheus_client.generate_latest(),
        media_type=prometheus_client.CONTENT_TYPE_LATEST,
    )


if __name__ == "__main__":
    if s.is_debug():
        import dotenv

        dotenv.load_dotenv(override=True)

    import uvicorn

    uvicorn.run(
        app,
        host=s.host,
        port=s.port,
        log_level=s.convert_log_level(),
        timeout_keep_alive=s.idle_timeout,
        timeout_graceful_shutdown=s.termination_grace_period_seconds,
        access_log=False,
    )
