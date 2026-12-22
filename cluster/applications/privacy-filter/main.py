import asyncio
import concurrent.futures
import contextlib
import datetime
import http
import logging
import typing

import fastapi
import opentelemetry.exporter.otlp.proto.grpc.trace_exporter
import opentelemetry.exporter.prometheus
import opentelemetry.instrumentation.fastapi
import opentelemetry.metrics
import opentelemetry.sdk.metrics
import opentelemetry.sdk.resources
import opentelemetry.sdk.trace.export
import opentelemetry.trace
import prometheus_client
import pythonjsonlogger.jsonlogger

import privacy_filter.cancellation
import privacy_filter.model
import privacy_filter.redactor
import privacy_filter.settings
import privacy_filter.telemetry

s = privacy_filter.settings.Settings()

# One inference already spreads over every core
executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)

global_redactor: privacy_filter.redactor.Redactor | None = None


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

    global global_redactor
    global_redactor = await asyncio.get_running_loop().run_in_executor(
        executor, privacy_filter.redactor.Redactor, s.model_directory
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
        privacy_filter.telemetry.logger.error(e, exc_info=True)
        return fastapi.responses.PlainTextResponse(
            http.HTTPStatus.INTERNAL_SERVER_ERROR.phrase,
            status_code=http.HTTPStatus.INTERNAL_SERVER_ERROR,
        )


def get_redactor() -> privacy_filter.redactor.Redactor:
    if global_redactor is None:
        raise fastapi.HTTPException(http.HTTPStatus.SERVICE_UNAVAILABLE)
    return global_redactor


@app.post("/v1/redact")
async def redact(
    body: privacy_filter.model.RedactRequest,
    request: fastapi.Request,
    redactor: privacy_filter.redactor.Redactor = fastapi.Depends(get_redactor),
) -> privacy_filter.model.RedactResponse:
    """Returns the text with the personal data and secrets of `categories` found in it replaced."""
    async with privacy_filter.cancellation.cancel_on_disconnect(request):
        return privacy_filter.model.RedactResponse(
            text=await asyncio.get_running_loop().run_in_executor(
                executor, redactor.redact, body.text, body.categories
            )
        )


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
