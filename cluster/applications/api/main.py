import asyncio
import base64
import collections.abc
import contextlib
import datetime
import hashlib
import json
import logging
import os
import time
import typing
import uuid

import cryptography.hazmat.primitives.serialization
import cryptography.x509
import fastapi
import google.oauth2.credentials
import httpx
import openai
import openai.types.chat
import openai.types.responses
import openai.types.shared_params
import opentelemetry.context
import opentelemetry.exporter.otlp.proto.grpc.trace_exporter
import opentelemetry.exporter.prometheus
import opentelemetry.instrumentation.aiohttp_client
import opentelemetry.instrumentation.fastapi
import opentelemetry.instrumentation.httpx
import opentelemetry.instrumentation.redis
import opentelemetry.instrumentation.requests
import opentelemetry.metrics
import opentelemetry.sdk.metrics
import opentelemetry.sdk.resources
import opentelemetry.sdk.trace.export
import opentelemetry.trace
import pydantic
import pythonjsonlogger.jsonlogger
import redis
import redis.asyncio
import redis.asyncio.retry
import redis.backoff
import redis.exceptions
import sse_starlette.sse
import tiktoken

import api.agent.root_agent
import api.anthropic.adapters
import api.anthropic.model
import api.cancellation
import api.circuit_breaker
import api.realtime_group
import api.settings
import api.sse_buffer
import api.telemetry
import cortex.exceptions
import cortex.llm.openai.agent.memory
import cortex.llm.openai.model
import cortex.rate_limit

s = api.settings.Settings()

try:
    encoder: tiktoken.Encoding = tiktoken.encoding_for_model(s.model)
except KeyError:
    encoder: tiktoken.Encoding = tiktoken.get_encoding("cl100k_base")

if s.browser_proxy_certificate_authority_file is None:
    browser_arguments: list[str] = []
else:
    with open(s.browser_proxy_certificate_authority_file, "rb") as f:
        certificate = cryptography.x509.load_pem_x509_certificate(f.read())

    public_key = certificate.public_key().public_bytes(
        cryptography.hazmat.primitives.serialization.Encoding.DER,
        cryptography.hazmat.primitives.serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    # https://chromium.googlesource.com/chromium/src/+/main/services/network/public/cpp/ignore_errors_cert_verifier.h
    browser_arguments: list[str] = [
        f"--ignore-certificate-errors-spki-list={base64.b64encode(hashlib.sha256(public_key).digest()).decode()}"
    ]

_background_tasks: set[asyncio.Task] = set()


def _track_background_task(coro: collections.abc.Coroutine) -> None:
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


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

    opentelemetry.instrumentation.aiohttp_client.AioHttpClientInstrumentor().instrument(
        url_filter=lambda url: str(url.with_query(None)),
    )
    opentelemetry.instrumentation.requests.RequestsInstrumentor().instrument()
    opentelemetry.instrumentation.httpx.HTTPXClientInstrumentor().instrument()
    opentelemetry.instrumentation.redis.RedisInstrumentor().instrument()

    opentelemetry.metrics.set_meter_provider(
        opentelemetry.sdk.metrics.MeterProvider(
            metric_readers=[opentelemetry.exporter.prometheus.PrometheusMetricReader()],
        )
    )

    with api.telemetry.tracer.start_as_current_span("startup"):
        match s.memory_type:
            case cortex.llm.openai.agent.MemoryType.Redis:
                cortex.llm.openai.agent.memory.RedisMemory.Meta.database = (
                    redis.asyncio.Redis(
                        host=s.redis_host,
                        port=s.redis_port,
                        retry=redis.asyncio.retry.Retry(
                            redis.backoff.ExponentialBackoff(), 3
                        ),
                        retry_on_error=[
                            redis.exceptions.ConnectionError,
                            redis.exceptions.ReadOnlyError,
                        ],
                    )
                )
                import aredis_om

                await aredis_om.Migrator().run()


@contextlib.asynccontextmanager
async def lifespan(_app: fastapi.FastAPI):
    await startup()
    yield
    for task in list(_background_tasks):
        task.cancel()
    await asyncio.gather(*_background_tasks, return_exceptions=True)


app = fastapi.FastAPI(lifespan=lifespan)
opentelemetry.instrumentation.fastapi.FastAPIInstrumentor.instrument_app(app)


def format_reset_time(reset_timestamp: int) -> str:
    seconds_until_reset = max(0, reset_timestamp - int(time.time()))

    if seconds_until_reset < 60:
        return f"{seconds_until_reset}s"
    elif seconds_until_reset < 3600:
        minutes = seconds_until_reset // 60
        seconds = seconds_until_reset % 60
        return f"{minutes}m{seconds}s"
    else:
        hours = seconds_until_reset // 3600
        remaining = seconds_until_reset % 3600
        minutes = remaining // 60
        seconds = remaining % 60
        if minutes > 0:
            return f"{hours}h{minutes}m{seconds}s"
        else:
            return f"{hours}h{seconds}s"


def rate_limit_headers(
    rate_limit_info: cortex.rate_limit.RateLimitInfo,
) -> collections.abc.Mapping[str, str]:
    headers = {
        "X-RateLimit-Limit-Tokens": str(rate_limit_info.limit),
        "X-RateLimit-Remaining-Tokens": str(rate_limit_info.remaining),
        "X-RateLimit-Reset": format_reset_time(rate_limit_info.reset_timestamp),
    }

    if rate_limit_info.retry_after is not None:
        headers["Retry-After"] = str(rate_limit_info.retry_after)

    return headers


@app.middleware("http")
async def override_server_error_middleware(request: fastapi.Request, call_next):
    try:
        return await call_next(request)
    except cortex.exceptions.RetryableError as e:
        api.telemetry.logger.error(e)
        return fastapi.responses.JSONResponse(
            {"error": {"message": "Service Unavailable", "type": "server_error"}},
            status_code=503,
        )
    except Exception as e:
        api.telemetry.logger.error(e, exc_info=True)
        return fastapi.responses.JSONResponse(
            {"error": {"message": "Internal Server Error", "type": "server_error"}},
            status_code=500,
        )


global_processed_tokens_total: opentelemetry.metrics.Counter | None = None


def get_processed_tokens_total() -> opentelemetry.metrics.Counter:
    global global_processed_tokens_total
    if global_processed_tokens_total is None:
        global_processed_tokens_total = api.telemetry.meter.create_counter(
            "processed_tokens_total",
            description="Total number of tokens processed",
        )
    return global_processed_tokens_total


global_generated_images_total: opentelemetry.metrics.Counter | None = None


def get_generated_images_total() -> opentelemetry.metrics.Counter:
    global global_generated_images_total
    if global_generated_images_total is None:
        global_generated_images_total = api.telemetry.meter.create_counter(
            "generated_images_total",
            description="Total number of images generated",
        )
    return global_generated_images_total


global_rate_limiter: cortex.rate_limit.RateLimiter | None = None


async def get_rate_limiter() -> cortex.rate_limit.RateLimiter:
    global global_rate_limiter
    if global_rate_limiter is None:
        match s.rate_limiter_type:
            case cortex.llm.openai.agent.MemoryType.Redis:
                global_rate_limiter = cortex.rate_limit.RedisSlidingRateLimiter(
                    redis.asyncio.Redis(
                        host=s.redis_host,
                        port=s.redis_port,
                        retry=redis.asyncio.retry.Retry(
                            redis.backoff.ExponentialBackoff(), 3
                        ),
                        retry_on_error=[
                            redis.exceptions.ConnectionError,
                            redis.exceptions.ReadOnlyError,
                        ],
                    ),
                    interval_seconds=s.rate_limit_interval_seconds,
                )
            case _:
                raise NotImplementedError
    return global_rate_limiter


global_sse_buffer: api.sse_buffer.SSEBuffer | None = None


def get_sse_buffer() -> api.sse_buffer.SSEBuffer:
    global global_sse_buffer
    if global_sse_buffer is None:
        global_sse_buffer = api.sse_buffer.SSEBuffer(
            redis.asyncio.Redis(
                host=s.redis_host,
                port=s.redis_port,
                decode_responses=True,
                retry=redis.asyncio.retry.Retry(redis.backoff.ExponentialBackoff(), 3),
                retry_on_error=[
                    redis.exceptions.ConnectionError,
                    redis.exceptions.ReadOnlyError,
                ],
            ),
            ttl_seconds=s.sse_buffer_ttl_seconds,
        )
    return global_sse_buffer


global_realtime_groups: api.realtime_group.RealtimeGroupRegistry | None = None


def get_realtime_groups() -> api.realtime_group.RealtimeGroupRegistry:
    global global_realtime_groups
    if global_realtime_groups is None:
        global_realtime_groups = api.realtime_group.RealtimeGroupRegistry(
            window_seconds=s.realtime_group_window_seconds,
            backlog_seconds=s.realtime_group_backlog_seconds,
            match_threshold=s.realtime_group_match_threshold,
            sharpness_threshold=s.realtime_group_sharpness_threshold,
        )
    return global_realtime_groups


global_circuit_breaker_requests_total: opentelemetry.metrics.Counter | None = None


def get_circuit_breaker_requests_total() -> opentelemetry.metrics.Counter:
    global global_circuit_breaker_requests_total
    if global_circuit_breaker_requests_total is None:
        global_circuit_breaker_requests_total = api.telemetry.meter.create_counter(
            "circuit_breaker_requests_total",
            description="Total number of requests through the circuit breaker",
        )
    return global_circuit_breaker_requests_total


global_flex_circuit_breaker: api.circuit_breaker.RedisCircuitBreaker | None = None


def get_flex_circuit_breaker() -> api.circuit_breaker.RedisCircuitBreaker:
    global global_flex_circuit_breaker
    if global_flex_circuit_breaker is None:
        global_flex_circuit_breaker = api.circuit_breaker.RedisCircuitBreaker(
            redis.asyncio.Redis(
                host=s.redis_host,
                port=s.redis_port,
                retry=redis.asyncio.retry.Retry(redis.backoff.ExponentialBackoff(), 3),
                retry_on_error=[
                    redis.exceptions.ConnectionError,
                    redis.exceptions.ReadOnlyError,
                ],
            ),
            "flex",
            failure_threshold=s.flex_circuit_breaker_failure_threshold,
            reset_timeout_seconds=s.flex_circuit_breaker_reset_timeout_seconds,
            evaluation_window_seconds=s.flex_circuit_breaker_evaluation_window_seconds,
            latency_rate_threshold=s.flex_circuit_breaker_latency_rate_threshold,
            latency_z_score_threshold=s.flex_circuit_breaker_latency_z_score_threshold,
            latency_min_samples=s.flex_circuit_breaker_latency_min_samples,
        )
    return global_flex_circuit_breaker


class TextTypedContent(pydantic.BaseModel):
    type: typing.Literal["text"]
    text: str


class MessageContentTypedImageUrl(pydantic.BaseModel):
    url: str


class ImageUrlTypedContent(pydantic.BaseModel):
    type: typing.Literal["image_url"]
    image_url: MessageContentTypedImageUrl


class AudioTypedContent(pydantic.BaseModel):
    type: typing.Literal["audio"]
    id: str


TypedContent = TextTypedContent | ImageUrlTypedContent | AudioTypedContent


class ToolCallFunction(pydantic.BaseModel):
    name: str
    arguments: str


class ToolCall(pydantic.BaseModel):
    id: str
    type: typing.Literal["function"]
    function: ToolCallFunction


class Message(pydantic.BaseModel):
    role: str
    content: str | collections.abc.Sequence[TypedContent] | None = None
    tool_calls: collections.abc.Sequence[ToolCall] | None = None
    tool_call_id: str | None = None


class APIContext(cortex.llm.openai.agent.Context):
    user: str

    def __init__(
        self,
        context_id: str,
        memory_type: cortex.llm.openai.agent.MemoryType,
        embedding_model: cortex.llm.openai.model.EmbeddingModel,
        encoder: tiktoken.Encoding,
        user: str,
    ):
        super().__init__(context_id, memory_type, embedding_model, encoder)
        self.user = user

    @property
    def capability(self) -> cortex.llm.openai.agent.Capability:
        return cortex.llm.openai.agent.Capability.ALL

    @property
    def limit(self) -> int | None:
        return None

    async def report_progress(
        self, message: str, stage: cortex.llm.openai.agent.ProgressStage
    ):
        pass


async def provide_google_credentials(
    _context: cortex.llm.openai.agent.Context,
    _scopes: collections.abc.Sequence[str],
    _target: str,
) -> google.oauth2.credentials.Credentials | None:
    # There is no user to ask here, so the pre-issued account is all this service ever has
    return None


async def count_token(
    context: APIContext,
    rate_limiter: cortex.rate_limit.RateLimiter,
    rate_limiter_key: str,
    amount: int | None = None,
):
    prompt_tokens = context.prompt_tokens
    completion_tokens = context.completion_tokens
    embedding_tokens = context.embedding_tokens

    sum_prompt_tokens = sum(prompt_tokens.values())
    sum_completion_tokens = sum(completion_tokens.values())
    sum_embedding_tokens = sum(embedding_tokens.values())
    await rate_limiter.take(
        rate_limiter_key,
        sum_prompt_tokens + sum_completion_tokens if amount is None else amount,
    )

    api.telemetry.logger.info(
        json.dumps(
            {
                "prompt_tokens": sum_prompt_tokens,
                "completion_tokens": sum_completion_tokens,
                "embedding_tokens": sum_embedding_tokens,
                "user": context.user,
            }
        ),
    )

    for model, tokens in prompt_tokens.items():
        get_processed_tokens_total().add(
            tokens,
            attributes={
                "usage": "prompt",
                "model": model,
                "user": context.user,
            },
        )
    for model, tokens in completion_tokens.items():
        get_processed_tokens_total().add(
            tokens,
            attributes={
                "usage": "completion",
                "model": model,
                "user": context.user,
            },
        )
    for model, tokens in embedding_tokens.items():
        get_processed_tokens_total().add(
            tokens,
            attributes={
                "usage": "embedding",
                "model": model,
                "user": context.user,
            },
        )


# https://platform.openai.com/docs/api-reference/chat/create
class V1ChatCompletions(pydantic.BaseModel):
    messages: collections.abc.Sequence[Message] = pydantic.Field(
        ...,
        description="A list of messages comprising the conversation so far. [Example Python code](https://cookbook.openai.com/examples/how_to_format_inputs_to_chatgpt_models).",
    )
    model: cortex.llm.openai.model.CompletionModel | None = pydantic.Field(
        None,
        description="ID of the model to use. See the [model endpoint compatibility](https://platform.openai.com/docs/models/model-endpoint-compatibility) table for details on which models work with the Chat API. We **strongly recommend using the latest model ID** such as `gpt-3.5-turbo` for backwards compatibility with future model releases.",
    )
    reasoning_effort: openai.types.chat.ChatCompletionReasoningEffort | None = (
        pydantic.Field(
            None,
            description="Constrains effort on reasoning for reasoning models. Currently supported values are low, medium, and high. Reducing reasoning effort can result in faster responses and fewer tokens used on reasoning in a response.",
        )
    )
    verbosity: typing.Literal["low", "medium", "high"] = pydantic.Field(
        "medium",
        description="Constrains the verbosity of the model's response. Lower values will result in more concise responses, while higher values will result in more verbose responses. Currently supported values are low, medium, and high.",
    )
    stream: bool = pydantic.Field(
        False,
        description="If set, partial message deltas will be sent, like in ChatGPT. Tokens will be sent as data-only [server-sent events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events#Event_stream_format) as they become available, with the stream terminated by a data: [DONE] message. [Example Python code](https://cookbook.openai.com/examples/how_to_stream_completions).",
    )
    n: int = pydantic.Field(
        1,
        description="How many chat completion choices to generate for each input message. Note that you will be charged based on the number of generated tokens across all of the choices. Keep n as 1 to minimize costs.",
    )
    response_format: (
        openai.types.shared_params.ResponseFormatText
        | openai.types.shared_params.ResponseFormatJSONObject
        | openai.types.shared_params.ResponseFormatJSONSchema
        | None
    ) = pydantic.Field(
        None,
        description=(
            "An object specifying the format that the model must output. Compatible with GPT-4o, GPT-4o mini, GPT-4 Turbo and all GPT-3.5 Turbo models newer than gpt-3.5-turbo-1106.\n"
            "\n"
            """Setting to `{ "type": "json_schema", "json_schema": {...} }` enables Structured Outputs which guarantees the model will match your supplied JSON schema. Learn more in the Structured Outputs guide.\n"""
            "\n"
            """Setting to `{ "type": "json_object" }` enables JSON mode, which guarantees the message the model generates is valid JSON.\n"""
            "\n"
            """Important: when using JSON mode, you must also instruct the model to produce JSON yourself via a system or user message. Without this, the model may generate an unending stream of whitespace until the generation reaches the token limit, resulting in a long-running and seemingly "stuck" request. Also note that the message content may be partially cut off if finish_reason="length", which indicates the generation exceeded max_tokens or the conversation exceeded the max context length.\n"""
        ),
    )
    tools: (
        collections.abc.Sequence[openai.types.chat.ChatCompletionToolParam] | None
    ) = pydantic.Field(
        None,
        description="A list of tools the model may call. Currently, only functions are supported as a tool. Use this to provide a list of functions the model may generate JSON inputs for. A max of 128 functions are supported.",
    )
    tool_choice: (
        typing.Literal["none", "auto", "required"]
        | openai.types.chat.ChatCompletionNamedToolChoiceParam
        | None
    ) = pydantic.Field(
        None,
        description=(
            "Controls which (if any) tool is called by the model. `none` means the model will not call any tool and instead generates a message. "
            "`auto` means the model can pick between generating a message or calling one or more tools. "
            "`required` means the model must call one or more tools. "
            """Specifying a particular tool via `{"type": "function", "function": {"name": "my_function"}}` forces the model to call that tool. """
            "`none` is the default when no tools are present. `auto` is the default if tools are present."
        ),
    )
    parallel_tool_calls: bool | None = pydantic.Field(
        None,
        description="Whether to enable parallel function calling during tool use.",
    )
    service_tier: typing.Literal["auto", "default", "flex", "priority"] | None = (
        pydantic.Field(
            None,
            description="Specifies the latency tier to use for processing the request. This parameter is relevant for customers subscribed to the scale tier service. If set to 'auto', and the Project is Scale tier enabled, the system will utilize scale tier credits until they are exhausted. If set to 'auto', and the Project is not Scale tier enabled, the request will be processed using the default service tier with a lower uptime SLA and no latency guarantee. If set to 'default', the request will be processed using the default service tier with a lower uptime SLA and no latency guarantee. If set to 'flex', the request will be processed with the Flex Processing service tier. When not set, the default behavior is 'auto'. When this parameter is set, the response body will include the service_tier utilized.",
        )
    )


class ResponsesInputTextContent(pydantic.BaseModel):
    type: typing.Literal["input_text"]
    text: str


class ResponsesInputImageContent(pydantic.BaseModel):
    type: typing.Literal["input_image"]
    image_url: str | None = None
    file_id: str | None = None


ResponsesInputContent = ResponsesInputTextContent | ResponsesInputImageContent


class ResponsesInputMessage(pydantic.BaseModel):
    type: typing.Literal["message"] = "message"
    role: typing.Literal["user", "system", "developer"]
    content: str | collections.abc.Sequence[ResponsesInputContent]


class ResponsesFunctionCallOutput(pydantic.BaseModel):
    type: typing.Literal["function_call_output"]
    call_id: str
    output: str


class ResponsesOutputTextContent(pydantic.BaseModel):
    type: typing.Literal["output_text"]
    text: str
    annotations: collections.abc.Sequence[typing.Any] | None = None


ResponsesOutputContent = ResponsesOutputTextContent


class ResponsesOutputMessage(pydantic.BaseModel):
    type: typing.Literal["message"] = "message"
    role: typing.Literal["assistant"]
    content: collections.abc.Sequence[ResponsesOutputContent]
    id: str | None = None
    status: typing.Literal["in_progress", "completed", "incomplete"] | None = None


class ResponsesReasoningSummary(pydantic.BaseModel):
    type: typing.Literal["summary_text"]
    text: str


class ResponsesReasoningContent(pydantic.BaseModel):
    type: typing.Literal["reasoning_text"]
    text: str


class ResponsesReasoningItem(pydantic.BaseModel):
    type: typing.Literal["reasoning"]
    summary: collections.abc.Sequence[ResponsesReasoningSummary] | None = None
    content: collections.abc.Sequence[ResponsesReasoningContent] | None = None
    encrypted_content: str | None = None
    id: str | None = None
    status: typing.Literal["in_progress", "completed", "incomplete"] | None = None


class ResponsesFunctionCall(pydantic.BaseModel):
    type: typing.Literal["function_call"]
    name: str
    arguments: str
    call_id: str
    id: str | None = None
    status: typing.Literal["in_progress", "completed", "incomplete"] | None = None


class ResponsesCustomToolCall(pydantic.BaseModel):
    type: typing.Literal["custom_tool_call"]
    name: str
    input: str
    call_id: str
    id: str | None = None


class ResponsesCustomToolCallOutput(pydantic.BaseModel):
    type: typing.Literal["custom_tool_call_output"]
    call_id: str
    output: str


class ResponsesWebSearchCall(pydantic.BaseModel):
    type: typing.Literal["web_search_call"]
    id: str
    status: typing.Literal[
        "in_progress", "searching", "completed", "failed", "incomplete"
    ]
    action: typing.Any


ResponsesInputItem = (
    ResponsesInputMessage
    | ResponsesFunctionCallOutput
    | ResponsesOutputMessage
    | ResponsesReasoningItem
    | ResponsesFunctionCall
    | ResponsesCustomToolCall
    | ResponsesCustomToolCallOutput
    | ResponsesWebSearchCall
)


class V1Responses(pydantic.BaseModel):
    input: collections.abc.Sequence[ResponsesInputItem] = pydantic.Field(
        ...,
        description="Text, image, or file inputs to the model, used to generate a response.",
    )
    model: cortex.llm.openai.model.CompletionModel | None = pydantic.Field(
        None,
        description="Model ID used to generate the response, like gpt-5.4 or o3.",
    )
    instructions: str | None = pydantic.Field(
        None,
        description="A system (or developer) message inserted into the model's context.",
    )
    stream: bool = pydantic.Field(
        False,
        description="If set to true, the model response data will be streamed to the client.",
    )
    reasoning: openai.types.shared_params.Reasoning | None = pydantic.Field(
        None,
        description="Configuration for reasoning models. Set reasoning.effort to control how much effort the model spends on reasoning (low, medium, high). Set reasoning.summary to control the summary generation (auto, concise, detailed).",
    )
    text: openai.types.responses.ResponseTextConfigParam | None = pydantic.Field(
        None,
        description="Configuration for text output. Set text.verbosity to control the verbosity of the response (low, medium, high). Set text.format for structured output.",
    )
    tools: collections.abc.Sequence[openai.types.responses.ToolParam] | None = (
        pydantic.Field(
            None,
            description="An array of tools the model may call while generating a response.",
        )
    )
    tool_choice: (
        typing.Literal["none", "auto", "required"]
        | openai.types.responses.ToolChoiceFunctionParam
        | None
    ) = pydantic.Field(
        None,
        description="How the model should select which tool (or tools) to use when generating a response.",
    )
    parallel_tool_calls: bool | None = pydantic.Field(
        None,
        description="Whether to allow the model to run tool calls in parallel.",
    )
    service_tier: typing.Literal["auto", "default", "flex", "priority"] | None = (
        pydantic.Field(
            None,
            description="Specifies the latency tier to use for processing the request. This parameter is relevant for customers subscribed to the scale tier service. If set to 'auto', and the Project is Scale tier enabled, the system will utilize scale tier credits until they are exhausted. If set to 'auto', and the Project is not Scale tier enabled, the request will be processed using the default service tier with a lower uptime SLA and no latency guarantee. If set to 'default', the request will be processed using the default service tier with a lower uptime SLA and no latency guarantee. If set to 'flex', the request will be processed with the Flex Processing service tier. When not set, the default behavior is 'auto'. When this parameter is set, the response body will include the service_tier utilized.",
        )
    )


@app.post("/v1/chat/completions")
async def completions(
    request: fastapi.Request,
    body: V1ChatCompletions,
    cortex_mode: bool = fastapi.Header(default=False),
    x_auth_request_user: str = fastapi.Header(default="anonymous"),
):
    buffer = get_sse_buffer()
    last_event_id = request.headers.get("last-event-id")

    if last_event_id is not None and body.stream:
        try:
            stream_id, secret, entry_id = api.sse_buffer.decode_event_id(last_event_id)
        except ValueError:
            return fastapi.responses.JSONResponse(
                {"error": {"message": "Bad Request", "type": "invalid_request_error"}},
                status_code=400,
            )

        status = await buffer.get_status(stream_id)
        if status is None:
            return fastapi.responses.JSONResponse(
                {"error": {"message": "Gone", "type": "invalid_request_error"}},
                status_code=410,
            )

        rate_limiter = await get_rate_limiter()
        rate_limiter_key = x_auth_request_user
        rate_limit_info = await rate_limiter.remaining(
            rate_limiter_key, s.rate_limit_per_interval
        )

        return sse_starlette.sse.EventSourceResponse(
            buffer.events(stream_id, secret, entry_id),
            headers=rate_limit_headers(rate_limit_info),
        )

    context = APIContext(
        context_id=uuid.uuid4().hex,
        memory_type=s.memory_type,
        embedding_model=s.embedding_model,
        encoder=encoder,
        user=x_auth_request_user,
    )

    rate_limiter = await get_rate_limiter()
    rate_limiter_key = x_auth_request_user
    limit = context.limit or s.rate_limit_per_interval

    rate_limit_info = await rate_limiter.remaining(rate_limiter_key, limit)

    if rate_limit_info.is_exceeded:
        retry_after = max(1, rate_limit_info.reset_timestamp - int(time.time()))
        rate_limit_info.retry_after = retry_after

        return fastapi.responses.JSONResponse(
            {"error": {"message": "Too Many Requests", "type": "rate_limit_error"}},
            status_code=429,
            headers=rate_limit_headers(rate_limit_info),
        )

    try:
        if cortex_mode:
            instructions = [
                "Your task is to deliver a concise and accurate response to a user's query."
                "Your answer must be precise, of high-quality, and written by an expert."
                "It is EXTREMELY IMPORTANT to directly answer the query."
                'NEVER say "based on the search results" or start your answer with a heading or title.'
                "Get straight to the point."
                "Your answer must be written in the same language as the query, even if language preference is different."
                "If you don't know the answer or the premise is incorrect, explain why. If the results are empty or unhelpful, answer the query as well as you can with existing knowledge."
                "## Guidelines\n"
                "If there is insufficient information to answer the question, consider attempting the following options.\n"
                "1. Retry a function with different arguments.\n"
                "2. Try another function.\n"
                "3. Ask a question to the user.\n"
                "4. Do nothing.\n"
                "Priority from top to bottom.\n"
                "## Metadata\n"
                f"Now: {datetime.datetime.now().astimezone().isoformat()}\n"
            ]
            if s.system_prompt is not None:
                instructions.append(s.system_prompt)

            messages = []
            if len(instructions) > 0:
                system_message = {"role": "system", "content": "\n".join(instructions)}
                messages.append(system_message)

            for message in body.messages:
                messages.append(message.model_dump(exclude_none=True))

            if len(messages) == 0:
                return

            await context.acquire_budget(s.loop_budget)

            import playwright.async_api

            async with playwright.async_api.async_playwright() as playwright_driver:
                if s.chrome_devtools_protocol_url is not None:
                    browser = await playwright_driver.chromium.connect_over_cdp(
                        s.chrome_devtools_protocol_url
                    )
                else:
                    proxy = None
                    if s.browser_proxy_url:
                        proxy = {"server": s.browser_proxy_url}
                    elif os.getenv("HTTPS_PROXY"):
                        proxy = {"server": os.getenv("HTTPS_PROXY"), "bypass": "*"}
                    browser = await playwright_driver.chromium.launch(
                        proxy=proxy, args=browser_arguments
                    )
                responses = await asyncio.gather(
                    *[
                        api.agent.root_agent.RootAgent(
                            browser=browser,
                            github_token=s.github_token,
                            slack_token=s.slack_bot_token,
                            google_credentials=google.oauth2.credentials.Credentials.from_authorized_user_info(
                                {
                                    "client_id": s.google_client_id,
                                    "client_secret": s.google_client_secret,
                                    "refresh_token": s.google_pre_issued_refresh_token,
                                    "token_uri": "https://accounts.google.com/o/oauth2/token",
                                    "scopes": cortex.GOOGLE_OAUTH_SCOPES,
                                }
                            ),
                            google_credentials_provider=provide_google_credentials,
                            model=body.model or s.model,
                            reasoning_effort=body.reasoning_effort,
                            verbosity=body.verbosity,
                            encoder=context.encoder,
                        ).chat_completion_loop(
                            messages,
                            context,
                            response_format=body.response_format,
                            stream=body.stream,
                            tools=body.tools or (),
                        )
                        for _ in range(body.n)
                    ]
                )

            if body.stream:
                stream_id = uuid.uuid4().hex
                secret = await buffer.open(stream_id)

                async def _consume_cortex_stream() -> None:
                    try:
                        async with buffer.produce(stream_id, secret):

                            async def wrapper(index, response):
                                try:
                                    async for r in response:
                                        for choice in r.choices:
                                            choice.index = index
                                            if choice.delta.content is not None:
                                                context.increment_completion_tokens(
                                                    body.model or s.model,
                                                    len(
                                                        context.encoder.encode(
                                                            choice.delta.content
                                                        )
                                                    ),
                                                )
                                            if choice.delta.refusal is not None:
                                                context.increment_completion_tokens(
                                                    body.model or s.model,
                                                    len(
                                                        context.encoder.encode(
                                                            choice.delta.refusal
                                                        )
                                                    ),
                                                )
                                            if choice.delta.tool_calls is not None:
                                                context.increment_completion_tokens(
                                                    body.model or s.model,
                                                    len(
                                                        context.encoder.encode(
                                                            json.dumps(
                                                                [
                                                                    tool_call.model_dump(
                                                                        exclude_none=True
                                                                    )
                                                                    for tool_call in choice.delta.tool_calls
                                                                ],
                                                                ensure_ascii=False,
                                                                separators=(",", ":"),
                                                            ),
                                                            disallowed_special=(),
                                                        )
                                                    ),
                                                )
                                        yield r.json()
                                except (
                                    httpx.RemoteProtocolError,
                                    httpx.ReadTimeout,
                                    openai.APIConnectionError,
                                ) as e:
                                    raise cortex.exceptions.RetryableError(e) from e
                                except openai.APIError as e:
                                    match e.code:
                                        case "server_error" | "rate_limit_exceeded":
                                            raise cortex.exceptions.RetryableError(
                                                e
                                            ) from e
                                    raise e

                            tasks = [
                                wrapper(index, response)
                                for index, response in enumerate(responses)
                            ]
                            queue = {
                                asyncio.create_task(task.__anext__()): task
                                for task in tasks
                            }

                            while queue:
                                done, _ = await asyncio.wait(
                                    queue.keys(),
                                    return_when=asyncio.FIRST_COMPLETED,
                                )

                                for future in done:
                                    task = queue.pop(future)
                                    try:
                                        await buffer.append(
                                            stream_id, secret, await future
                                        )
                                        queue[asyncio.create_task(task.__anext__())] = (
                                            task
                                        )
                                    except StopAsyncIteration:
                                        continue

                            await buffer.append(stream_id, secret, "[DONE]")
                            await count_token(context, rate_limiter, rate_limiter_key)
                    except Exception as e:
                        api.telemetry.logger.error(e, exc_info=True)

                _track_background_task(_consume_cortex_stream())
                return sse_starlette.sse.EventSourceResponse(
                    buffer.events(stream_id, secret),
                    headers=rate_limit_headers(rate_limit_info),
                )
            else:
                response = None
                for index, r in enumerate(responses):
                    if response is None:
                        response = r
                    else:
                        for choice in r.choices:
                            choice.index = index
                        response.choices.extend(r.choices)
                        response.usage.completion_tokens += r.usage.completion_tokens

                context.increment_completion_tokens(
                    body.model or s.model, response.usage.completion_tokens
                )

                await count_token(context, rate_limiter, rate_limiter_key)

                return fastapi.responses.JSONResponse(
                    response.model_dump(), headers=rate_limit_headers(rate_limit_info)
                )
        else:
            model = body.model or s.model

            context.increment_prompt_tokens(
                model,
                len(
                    context.encoder.encode(
                        "".join(
                            json.dumps(
                                message.model_dump(exclude_none=True),
                                ensure_ascii=False,
                                separators=(",", ":"),
                            )
                            for message in body.messages
                        )
                    )
                ),
            )

            async def _create_chat_completion(
                service_tier: str | None,
            ):
                return await cortex.llm.openai.AsyncOpenAI(
                    http_client=httpx.AsyncClient(
                        timeout=None,
                        mounts={
                            "http://": httpx.AsyncHTTPTransport(
                                proxy=os.getenv("HTTP_PROXY")
                            ),
                            "https://": httpx.AsyncHTTPTransport(
                                proxy=os.getenv("HTTPS_PROXY")
                            ),
                        },
                        verify=os.getenv("SSL_CERT_FILE"),
                    ),
                ).chat.completions.create(
                    model=model.replace(".", "")
                    if os.getenv("OPENAI_API_TYPE") == "azure"
                    else model,
                    reasoning_effort=model.forced_reasoning_effort(
                        body.reasoning_effort
                    ),
                    verbosity=body.verbosity
                    if model.verbosity_supported
                    else openai._types.NOT_GIVEN,
                    messages=[
                        message.model_dump(exclude_none=True)
                        for message in body.messages
                    ],
                    n=body.n,
                    response_format=body.response_format
                    if body.response_format is not None
                    else openai._types.NOT_GIVEN,
                    tools=body.tools
                    if body.tools is not None
                    else openai._types.NOT_GIVEN,
                    tool_choice=body.tool_choice
                    if body.tool_choice is not None
                    else openai._types.NOT_GIVEN,
                    parallel_tool_calls=body.parallel_tool_calls
                    if body.parallel_tool_calls is not None
                    else openai._types.NOT_GIVEN,
                    service_tier=service_tier
                    if service_tier is not None
                    else openai._types.NOT_GIVEN,
                    stream=body.stream,
                )

            if body.service_tier == "flex":
                try:
                    async with get_flex_circuit_breaker().call(
                        segment=f"{model}:{body.reasoning_effort if body.reasoning_effort is not None else 'unspecified'}",
                    ):
                        try:
                            response = await _create_chat_completion("flex")
                        except (
                            openai.InternalServerError,
                            openai.APIConnectionError,
                            openai.RateLimitError,
                        ) as e:
                            get_circuit_breaker_requests_total().add(
                                1, {"name": "flex", "result": "failure"}
                            )
                            raise api.circuit_breaker.CircuitBreakerFailure() from e
                    get_circuit_breaker_requests_total().add(
                        1, {"name": "flex", "result": "success"}
                    )
                except api.circuit_breaker.CircuitBreakerOpen:
                    get_circuit_breaker_requests_total().add(
                        1, {"name": "flex", "result": "rejected"}
                    )
                    response = await _create_chat_completion(
                        s.flex_circuit_breaker_fallback_tier
                    )
                except (
                    openai.InternalServerError,
                    openai.APIConnectionError,
                    openai.RateLimitError,
                ) as e:
                    raise cortex.exceptions.RetryableError(e) from e
            else:
                response = await _create_chat_completion(body.service_tier)

            if body.stream:
                stream_id = uuid.uuid4().hex
                secret = await buffer.open(stream_id)

                async def _consume_chat_stream() -> None:
                    try:
                        async with buffer.produce(stream_id, secret):
                            try:
                                async for r in response:
                                    for choice in r.choices:
                                        if choice.delta.content is not None:
                                            context.increment_completion_tokens(
                                                model,
                                                len(
                                                    context.encoder.encode(
                                                        choice.delta.content
                                                    )
                                                ),
                                            )
                                        if choice.delta.refusal is not None:
                                            context.increment_completion_tokens(
                                                model,
                                                len(
                                                    context.encoder.encode(
                                                        choice.delta.refusal
                                                    )
                                                ),
                                            )

                                    await buffer.append(stream_id, secret, r.json())
                            except (
                                httpx.RemoteProtocolError,
                                httpx.ReadTimeout,
                                openai.APIConnectionError,
                            ) as e:
                                raise cortex.exceptions.RetryableError(e) from e
                            except openai.APIError as e:
                                match e.code:
                                    case "server_error" | "rate_limit_exceeded":
                                        raise cortex.exceptions.RetryableError(e) from e
                                raise e
                            await buffer.append(stream_id, secret, "[DONE]")

                            await count_token(context, rate_limiter, rate_limiter_key)
                    except Exception as e:
                        api.telemetry.logger.error(e, exc_info=True)

                _track_background_task(_consume_chat_stream())
                return sse_starlette.sse.EventSourceResponse(
                    buffer.events(stream_id, secret),
                    headers=rate_limit_headers(rate_limit_info),
                )
            else:
                context.increment_completion_tokens(
                    model, response.usage.completion_tokens
                )

                await count_token(context, rate_limiter, rate_limiter_key)

                return fastapi.responses.JSONResponse(
                    response.model_dump(), headers=rate_limit_headers(rate_limit_info)
                )
    except openai.RateLimitError:
        return fastapi.responses.JSONResponse(
            {"error": {"message": "Too Many Requests", "type": "rate_limit_error"}},
            status_code=429,
        )
    except openai.BadRequestError as e:
        return fastapi.responses.JSONResponse(
            e.response.json(),
            status_code=400,
        )
    except cortex.exceptions.InsufficientBudgetError:
        return fastapi.responses.JSONResponse(
            {"error": {"message": "Bad Request", "type": "invalid_request_error"}},
            status_code=400,
        )


_REALTIME_SESSION_EVENT_TYPES = frozenset(
    {"session.created", "session.updated", "session.closed"}
)
_REALTIME_DIVERGENCE_GRACE_CHECKS = 3
# https://developers.openai.com/api/reference/resources/realtime/translation-client-events
_REALTIME_TRANSLATION_SAMPLE_RATE = 24000


@app.websocket("/v1/realtime")
@app.websocket("/v1/realtime/translations")
async def realtime(
    websocket: fastapi.WebSocket,
    model: str = fastapi.Query(default="gpt-realtime-mini"),
    x_auth_request_user: str = fastapi.Header(default="anonymous"),
    intent: str | None = fastapi.Query(default=None),
):
    # CORS does not cover a WebSocket handshake
    origin = websocket.headers.get("origin")
    if origin is not None and origin not in s.allowed_origins:
        # uvicorn answers a close before accept with 403
        # uvicorn answers a returned response before accept with 500
        await websocket.close(code=fastapi.status.WS_1008_POLICY_VIOLATION)
        return

    context = APIContext(
        context_id=uuid.uuid4().hex,
        memory_type=s.memory_type,
        embedding_model=s.embedding_model,
        encoder=encoder,
        user=x_auth_request_user,
    )

    rate_limiter = await get_rate_limiter()
    rate_limiter_key = x_auth_request_user
    limit = context.limit or s.rate_limit_per_interval
    rate_limit_info = await rate_limiter.remaining(rate_limiter_key, limit)

    if rate_limit_info.is_exceeded:
        return fastapi.responses.JSONResponse(
            {"error": {"message": "Too Many Requests", "type": "rate_limit_error"}},
            status_code=429,
        )

    subprotocols = websocket.scope["subprotocols"]
    if len(subprotocols) > 0:
        await websocket.accept(subprotocol=subprotocols[0])
    else:
        await websocket.accept()

    query = f"intent={intent}" if intent is not None else f"model={model}"
    url = f"wss://api.openai.com{websocket.url.path}?{query}"
    import websockets.asyncio.client

    groups = get_realtime_groups()
    envelope: api.realtime_group.AudioEnvelope | None = None
    signature: str | None = None
    session_update: str | None = None
    translation = websocket.url.path == "/v1/realtime/translations"
    append_type = (
        "session.input_audio_buffer.append"
        if translation
        else "input_audio_buffer.append"
    )

    def apply_session_update(message: str, event: dict[str, typing.Any]) -> None:
        nonlocal envelope, signature, session_update
        session_update = message
        signature = api.realtime_group.signature_of(model, event)
        envelope = (
            api.realtime_group.AudioEnvelope(
                _REALTIME_TRANSLATION_SAMPLE_RATE, groups.window_frames
            )
            if translation
            else groups.build_envelope(event)
        )

    async def feed() -> tuple[api.realtime_group.RealtimeGroup, int] | None:
        nonlocal envelope, signature, session_update
        group: api.realtime_group.RealtimeGroup | None = None
        joined: tuple[api.realtime_group.RealtimeGroup, int] | None = None

        # A connection returning from follow() still holds its configuration, so it re-registers without another session.update.
        if envelope is not None and signature is not None:
            group = groups.open(signature, envelope)

        try:
            async for client in websockets.asyncio.client.connect(
                url,
                additional_headers={
                    "Authorization": f"Bearer {os.getenv('OPENAI_API_KEY')}",
                },
            ):
                try:
                    if session_update is not None:
                        await client.send(session_update)

                    async def producer():
                        nonlocal envelope, signature, session_update, group, joined
                        with contextlib.suppress(Exception):
                            async for message in websocket.iter_text():
                                event = json.loads(message)
                                match event.get("type"):
                                    case "session.update":
                                        apply_session_update(message, event)
                                        # The pending match was made against the previous settings.
                                        joined = None
                                        if group is not None:
                                            groups.close(group)
                                            group = None
                                        if envelope is not None:
                                            group = groups.open(signature, envelope)
                                    case event_type if (
                                        event_type == append_type
                                        and envelope is not None
                                    ):
                                        envelope.append(event["audio"])
                                await client.send(message)

                    async def consumer():
                        with contextlib.suppress(Exception):
                            async for message in client:
                                r = json.loads(message)
                                if r["type"] == "response.done":
                                    context.increment_prompt_tokens(
                                        model,
                                        r["response"]["usage"]["input_tokens"],
                                    )
                                    context.increment_completion_tokens(
                                        model,
                                        r["response"]["usage"]["output_tokens"],
                                    )

                                    await count_token(
                                        context, rate_limiter, rate_limiter_key
                                    )

                                if (
                                    group is not None
                                    and r["type"] not in _REALTIME_SESSION_EVENT_TYPES
                                ):
                                    group.publish(r["type"], message)

                                await websocket.send_text(message)

                                if joined is not None and r["type"] == "response.done":
                                    return

                    async def matcher():
                        nonlocal joined
                        with contextlib.suppress(Exception):
                            while True:
                                await asyncio.sleep(s.realtime_group_recheck_seconds)
                                if joined is not None:
                                    continue
                                if (
                                    group is None
                                    or envelope is None
                                    or signature is None
                                ):
                                    continue
                                # Defecting would strand the connections already reading from this group.
                                if not envelope.is_full() or group.subscribers:
                                    continue
                                found = groups.find(signature, envelope, exclude=group)
                                if found is not None:
                                    joined = found
                                    # Translation sessions never send response.done: https://developers.openai.com/api/reference/resources/realtime/translation-server-events
                                    if translation:
                                        return

                    tasks = [
                        asyncio.create_task(consumer()),
                        asyncio.create_task(producer()),
                        asyncio.create_task(matcher()),
                    ]

                    _, pending = await asyncio.wait(
                        tasks,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    for task in pending:
                        task.cancel()

                    return joined
                except websockets.exceptions.ConnectionClosedError:
                    continue
        finally:
            if group is not None:
                groups.close(group)
        return None

    async def follow(
        group: api.realtime_group.RealtimeGroup, offset_frames: int
    ) -> bool:
        if not group.is_open:
            return True

        subscriber_id = uuid.uuid4().hex
        queue = group.attach(subscriber_id)
        client_gone = False
        diverged = False

        async def producer():
            nonlocal client_gone
            with contextlib.suppress(Exception):
                async for message in websocket.iter_text():
                    event = json.loads(message)
                    match event.get("type"):
                        case "session.update":
                            if (
                                api.realtime_group.signature_of(model, event)
                                != group.signature
                            ):
                                apply_session_update(message, event)
                                return
                        case event_type if event_type == append_type:
                            envelope.append(event["audio"])
                        case "session.close" if translation:
                            await websocket.send_text(
                                json.dumps(
                                    {
                                        "type": "session.closed",
                                        "event_id": f"event_{uuid.uuid4().hex}",
                                    }
                                )
                            )
                            break
            client_gone = True

        async def consumer():
            with contextlib.suppress(Exception):
                while True:
                    entry = await queue.get()
                    if entry is None:
                        return
                    feeder_frame, event_type, message = entry
                    release = feeder_frame + offset_frames
                    while envelope.frame_index < release and group.is_open:
                        await asyncio.sleep(
                            api.realtime_group.FRAME_MILLISECONDS / 1000
                        )
                    await websocket.send_text(message)

                    if diverged and event_type == "response.done":
                        return

        async def verifier():
            nonlocal diverged
            misses = 0
            with contextlib.suppress(Exception):
                while group.is_open:
                    await asyncio.sleep(s.realtime_group_recheck_seconds)
                    strength = api.realtime_group.strength_at(
                        group.envelope.curve(),
                        envelope.curve(),
                        api.realtime_group.offset_of(
                            group.envelope, envelope, offset_frames
                        ),
                    )
                    if strength >= s.realtime_group_match_threshold:
                        misses = 0
                        continue
                    # Stopping mid-response would leave the client without response.done.
                    diverged = True
                    if translation:
                        return
                    misses += 1
                    if misses >= _REALTIME_DIVERGENCE_GRACE_CHECKS:
                        return

        tasks = [
            asyncio.create_task(consumer()),
            asyncio.create_task(producer()),
            asyncio.create_task(verifier()),
        ]
        try:
            _, pending = await asyncio.wait(
                tasks,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
        finally:
            group.detach(subscriber_id)
        return not client_gone

    while True:
        joined = await feed()
        if joined is None:
            return None
        if not await follow(*joined):
            return None


# https://platform.openai.com/docs/api-reference/images/create
class V1ImagesGenerations(pydantic.BaseModel):
    prompt: str = pydantic.Field(
        ...,
        description="A text description of the desired image(s). The maximum length is 1000 characters for dall-e-2 and 4000 characters for dall-e-3.",
    )
    background: typing.Literal["transparent", "opaque", "auto"] | None = pydantic.Field(
        None,
        description="Allows to set transparency for the background of the generated image(s). This parameter is only supported for gpt-image-1 and gpt-image-1.5. Must be one of transparent, opaque or auto (default value). When auto is used, the model will automatically determine the best background for the image. If transparent, the output format needs to support transparency, so it should be set to either png (default value) or webp.",
    )
    model: typing.Literal["dall-e-2", "dall-e-3", "gpt-image-1", "gpt-image-1.5"] = (
        pydantic.Field(
            "dall-e-2",
            description="The model to use for image generation.",
        )
    )
    moderation: typing.Literal["low", "auto"] | None = pydantic.Field(
        None,
        description="Control the content-moderation level for images generated by gpt-image-1 and gpt-image-1.5. Must be either low for less restrictive filtering or auto (default value).",
    )
    n: int = pydantic.Field(
        1,
        description="The number of images to generate. Must be between 1 and 10. For dall-e-3, only n=1 is supported.",
    )
    output_compression: int | None = pydantic.Field(
        None,
        ge=0,
        le=100,
        description="The compression level (0-100%) for the generated images. This parameter is only supported for gpt-image-1 and gpt-image-1.5 with the webp or jpeg output formats, and defaults to 100.",
    )
    output_format: typing.Literal["png", "jpeg", "webp"] | None = pydantic.Field(
        None,
        description="The format in which the generated images are returned. This parameter is only supported for gpt-image-1 and gpt-image-1.5. Must be one of png, jpeg, or webp.",
    )
    quality: typing.Literal["standard", "hd", "high", "medium", "low", "auto"] = (
        pydantic.Field(
            "auto",
            description="The quality of the image that will be generated. auto (default value) will automatically select the best quality for the given model. hd and standard are supported for dall-e-3. high, medium and low are supported for gpt-image-1 and gpt-image-1.5. standard is the only option for dall-e-2.",
        )
    )
    response_format: typing.Literal["url", "b64_json"] | None = pydantic.Field(
        None,
        description="The format in which generated images with dall-e-2 and dall-e-3 are returned. Must be one of url or b64_json. URLs are only valid for 60 minutes after the image has been generated. This parameter isn't supported for gpt-image-1 and gpt-image-1.5 which will always return base64-encoded images.",
    )
    size: typing.Literal[
        "256x256",
        "512x512",
        "1024x1024",
        "1792x1024",
        "1024x1792",
        "1536x1024",
        "1024x1536",
        "auto",
    ] = pydantic.Field(
        "1024x1024",
        description="The size of the generated images. Must be one of 1024x1024, 1536x1024 (landscape), 1024x1536 (portrait), or auto (default value) for gpt-image-1 and gpt-image-1.5, one of 256x256, 512x512, or 1024x1024 for dall-e-2, and one of 1024x1024, 1792x1024, or 1024x1792 for dall-e-3.",
    )
    style: typing.Literal["vivid", "natural"] | None = pydantic.Field(
        None,
        description="The style of the generated images. This parameter is only supported for dall-e-3. Must be one of vivid or natural. Vivid causes the model to lean towards generating hyper-real and dramatic images. Natural causes the model to produce more natural, less hyper-real looking images.",
    )


@app.post("/v1/images/generations")
async def generations(
    request: fastapi.Request,
    body: V1ImagesGenerations,
    x_auth_request_user: str = fastapi.Header(default="anonymous"),
):
    context = APIContext(
        context_id=uuid.uuid4().hex,
        memory_type=s.memory_type,
        embedding_model=s.embedding_model,
        encoder=encoder,
        user=x_auth_request_user,
    )

    rate_limiter = await get_rate_limiter()
    rate_limiter_key = x_auth_request_user
    limit = context.limit or s.rate_limit_per_interval

    rate_limit_info = await rate_limiter.remaining(rate_limiter_key, limit)

    if rate_limit_info.is_exceeded:
        retry_after = max(1, rate_limit_info.reset_timestamp - int(time.time()))
        rate_limit_info.retry_after = retry_after

        return fastapi.responses.JSONResponse(
            {"error": {"message": "Too Many Requests", "type": "rate_limit_error"}},
            status_code=429,
            headers=rate_limit_headers(rate_limit_info),
        )

    try:
        async with api.cancellation.cancel_on_disconnect(request):
            response = await cortex.llm.openai.AsyncOpenAI(
                http_client=httpx.AsyncClient(
                    timeout=None,
                    mounts={
                        "http://": httpx.AsyncHTTPTransport(
                            proxy=os.getenv("HTTP_PROXY")
                        ),
                        "https://": httpx.AsyncHTTPTransport(
                            proxy=os.getenv("HTTPS_PROXY")
                        ),
                    },
                    verify=os.getenv("SSL_CERT_FILE"),
                ),
            ).images.generate(
                prompt=body.prompt,
                background=body.background
                if body.background is not None
                else openai._types.NOT_GIVEN,
                model=body.model,
                moderation=body.moderation
                if body.moderation is not None
                else openai._types.NOT_GIVEN,
                n=body.n,
                output_compression=body.output_compression
                if body.output_compression is not None
                else openai._types.NOT_GIVEN,
                output_format=body.output_format
                if body.output_format is not None
                else openai._types.NOT_GIVEN,
                quality=body.quality,
                response_format=body.response_format
                if body.response_format is not None
                else openai._types.NOT_GIVEN,
                size=body.size,
                style=body.style if body.style is not None else openai._types.NOT_GIVEN,
            )
    except openai.BadRequestError as e:
        return fastapi.responses.JSONResponse(
            e,
            status_code=400,
        )
    except openai.APIConnectionError as e:
        raise cortex.exceptions.RetryableError(e) from e
    except openai.APIStatusError as e:
        match e.status_code:
            case 404:
                if e.message == "Engine not found":
                    raise cortex.exceptions.RetryableError(e) from e
            case 409 | 429 | 502 | 503 | 504:
                raise cortex.exceptions.RetryableError(e) from e
        raise e

    size = body.size
    quality = body.quality
    if quality == "auto":
        match body.model:
            case "dall-e-2":
                quality = "standard"
            case "dall-e-3":
                quality = "hd"
            case "gpt-image-1" | "gpt-image-1.5":
                quality = "high"

    if body.model == "dall-e-2":
        image_model = cortex.llm.openai.model.ImageModel(f"{size}")
    elif body.model == "gpt-image-1.5":
        image_model = cortex.llm.openai.model.ImageModel(f"{quality}15-{size}")
    else:
        image_model = cortex.llm.openai.model.ImageModel(f"{quality}-{size}")

    get_generated_images_total().add(
        body.n,
        attributes={
            "model": image_model,
            "user": context.user,
        },
    )

    if body.model == "gpt-image-1":
        context.increment_prompt_tokens(
            cortex.llm.openai.model.CompletionModel.GPT_IMAGE_1,
            response.usage["input_tokens"],
        )
        context.increment_completion_tokens(
            cortex.llm.openai.model.CompletionModel.GPT_IMAGE_1,
            response.usage["output_tokens"],
        )

        await count_token(context, rate_limiter, rate_limiter_key)

    if body.model == "gpt-image-1.5":
        context.increment_prompt_tokens(
            cortex.llm.openai.model.CompletionModel.GPT_IMAGE_1_5,
            response.usage["input_tokens"],
        )
        context.increment_completion_tokens(
            cortex.llm.openai.model.CompletionModel.GPT_IMAGE_1_5,
            response.usage["output_tokens"],
        )

        await count_token(context, rate_limiter, rate_limiter_key)

    await rate_limiter.take(
        rate_limiter_key,
        int((image_model.price / s.model.prices["price_per_prompt"]) * body.n),
    )

    return fastapi.responses.JSONResponse(
        response.model_dump(), headers=rate_limit_headers(rate_limit_info)
    )


@app.post("/v1/responses")
async def responses(
    request: fastapi.Request,
    body: V1Responses,
    x_auth_request_user: str = fastapi.Header(default="anonymous"),
):
    buffer = get_sse_buffer()
    last_event_id = request.headers.get("last-event-id")

    if last_event_id is not None and body.stream:
        try:
            stream_id, secret, entry_id = api.sse_buffer.decode_event_id(last_event_id)
        except ValueError:
            return fastapi.responses.JSONResponse(
                {"error": {"message": "Bad Request", "type": "invalid_request_error"}},
                status_code=400,
            )

        status = await buffer.get_status(stream_id)
        if status is None:
            return fastapi.responses.JSONResponse(
                {"error": {"message": "Gone", "type": "invalid_request_error"}},
                status_code=410,
            )

        rate_limiter = await get_rate_limiter()
        rate_limiter_key = x_auth_request_user
        rate_limit_info = await rate_limiter.remaining(
            rate_limiter_key, s.rate_limit_per_interval
        )

        return sse_starlette.sse.EventSourceResponse(
            buffer.events(stream_id, secret, entry_id),
            headers=rate_limit_headers(rate_limit_info),
        )

    context = APIContext(
        context_id=uuid.uuid4().hex,
        memory_type=s.memory_type,
        embedding_model=s.embedding_model,
        encoder=encoder,
        user=x_auth_request_user,
    )

    rate_limiter = await get_rate_limiter()
    rate_limiter_key = x_auth_request_user
    limit = context.limit or s.rate_limit_per_interval

    rate_limit_info = await rate_limiter.remaining(rate_limiter_key, limit)

    if rate_limit_info.is_exceeded:
        retry_after = max(1, rate_limit_info.reset_timestamp - int(time.time()))
        rate_limit_info.retry_after = retry_after

        return fastapi.responses.JSONResponse(
            {"error": {"message": "Too Many Requests", "type": "rate_limit_error"}},
            status_code=429,
            headers=rate_limit_headers(rate_limit_info),
        )

    try:
        model = body.model or s.model

        context.increment_prompt_tokens(
            model,
            len(
                context.encoder.encode(
                    "".join(
                        json.dumps(
                            item.model_dump(exclude_none=True),
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                        for item in body.input
                    )
                )
            ),
        )

        async def _create_response(service_tier: str | None):
            return await cortex.llm.openai.AsyncOpenAI(
                http_client=httpx.AsyncClient(
                    timeout=None,
                    mounts={
                        "http://": httpx.AsyncHTTPTransport(
                            proxy=os.getenv("HTTP_PROXY")
                        ),
                        "https://": httpx.AsyncHTTPTransport(
                            proxy=os.getenv("HTTPS_PROXY")
                        ),
                    },
                    verify=os.getenv("SSL_CERT_FILE"),
                ),
            ).responses.create(
                model=model,
                input=[item.model_dump(exclude_none=True) for item in body.input],
                instructions=body.instructions
                if body.instructions is not None
                else openai._types.NOT_GIVEN,
                reasoning=body.reasoning
                if body.reasoning is not None
                else openai._types.NOT_GIVEN,
                text=body.text if body.text is not None else openai._types.NOT_GIVEN,
                tools=body.tools if body.tools is not None else openai._types.NOT_GIVEN,
                tool_choice=body.tool_choice
                if body.tool_choice is not None
                else openai._types.NOT_GIVEN,
                parallel_tool_calls=body.parallel_tool_calls
                if body.parallel_tool_calls is not None
                else openai._types.NOT_GIVEN,
                service_tier=service_tier
                if service_tier is not None
                else openai._types.NOT_GIVEN,
                stream=body.stream,
            )

        if body.service_tier == "flex":
            try:
                async with get_flex_circuit_breaker().call(
                    segment=f"{model}:{body.reasoning.effort if body.reasoning is not None else 'unspecified'}",
                ):
                    try:
                        response = await _create_response("flex")
                    except (
                        openai.InternalServerError,
                        openai.APIConnectionError,
                        openai.RateLimitError,
                    ) as e:
                        get_circuit_breaker_requests_total().add(
                            1, {"name": "flex", "result": "failure"}
                        )
                        raise api.circuit_breaker.CircuitBreakerFailure() from e
                get_circuit_breaker_requests_total().add(
                    1, {"name": "flex", "result": "success"}
                )
            except api.circuit_breaker.CircuitBreakerOpen:
                get_circuit_breaker_requests_total().add(
                    1, {"name": "flex", "result": "rejected"}
                )
                response = await _create_response(s.flex_circuit_breaker_fallback_tier)
            except (
                openai.InternalServerError,
                openai.APIConnectionError,
                openai.RateLimitError,
            ) as e:
                raise cortex.exceptions.RetryableError(e) from e
        else:
            response = await _create_response(body.service_tier)

        if body.stream:
            stream_id = uuid.uuid4().hex
            secret = await buffer.open(stream_id)

            async def _consume_responses_stream() -> None:
                try:
                    async with buffer.produce(stream_id, secret):
                        try:
                            async for event in response:
                                if event.type == "response.completed":
                                    if (
                                        hasattr(event, "response")
                                        and event.response is not None
                                    ):
                                        if (
                                            hasattr(event.response, "usage")
                                            and event.response.usage is not None
                                        ):
                                            context.increment_completion_tokens(
                                                model,
                                                event.response.usage.output_tokens,
                                            )

                                await buffer.append(
                                    stream_id,
                                    secret,
                                    event.model_dump_json(),
                                    event=event.type,
                                )
                        except (
                            httpx.RemoteProtocolError,
                            httpx.ReadTimeout,
                            openai.APIConnectionError,
                        ) as e:
                            raise cortex.exceptions.RetryableError(e) from e
                        except openai.APIError as e:
                            match e.code:
                                case "server_error" | "rate_limit_exceeded":
                                    raise cortex.exceptions.RetryableError(e) from e
                            raise e
                        await buffer.append(stream_id, secret, "[DONE]")

                        await count_token(context, rate_limiter, rate_limiter_key)
                except Exception as e:
                    api.telemetry.logger.error(e, exc_info=True)

            _track_background_task(_consume_responses_stream())
            return sse_starlette.sse.EventSourceResponse(
                buffer.events(stream_id, secret),
                headers=rate_limit_headers(rate_limit_info),
            )
        else:
            context.increment_completion_tokens(model, response.usage.output_tokens)

            await count_token(context, rate_limiter, rate_limiter_key)

            return fastapi.responses.JSONResponse(
                response.model_dump(), headers=rate_limit_headers(rate_limit_info)
            )
    except openai.RateLimitError:
        return fastapi.responses.JSONResponse(
            {"error": {"message": "Too Many Requests", "type": "rate_limit_error"}},
            status_code=429,
        )
    except openai.BadRequestError as e:
        return fastapi.responses.JSONResponse(
            e.response.json(),
            status_code=400,
        )


class DecisionsInputTextContent(pydantic.BaseModel):
    type: typing.Literal["input_text"]
    text: str


class DecisionsInputImageContent(pydantic.BaseModel):
    type: typing.Literal["input_image"]
    image_url: str
    detail: typing.Literal["low", "high", "auto", "original"] | None = None


DecisionsInputContent = DecisionsInputTextContent | DecisionsInputImageContent


class DecisionsInputMessage(pydantic.BaseModel):
    type: typing.Literal["message"] = "message"
    role: typing.Literal["user"]
    content: str | collections.abc.Sequence[DecisionsInputContent]


class DecisionsPredicateQuestion(pydantic.BaseModel):
    type: typing.Literal["predicate"]
    instructions: str
    name: str | None = None


class DecisionsChoice(pydantic.BaseModel):
    value: pydantic.StrictStr | pydantic.StrictBool
    description: str | None = None


class DecisionsChoiceQuestion(pydantic.BaseModel):
    type: typing.Literal["choice"]
    instructions: str
    choices: collections.abc.Sequence[DecisionsChoice]
    name: str | None = None


class DecisionsScoreLevel(pydantic.BaseModel):
    label: str
    description: str | None = None


class DecisionsScoreQuestion(pydantic.BaseModel):
    type: typing.Literal["score"]
    instructions: str
    levels: collections.abc.Sequence[DecisionsScoreLevel]
    name: str | None = None


DecisionsQuestion = (
    DecisionsPredicateQuestion | DecisionsChoiceQuestion | DecisionsScoreQuestion
)


# https://developers.openai.com/api/reference/resources/decisions/methods/create
class V1Decisions(pydantic.BaseModel):
    input: str | collections.abc.Sequence[DecisionsInputMessage] = pydantic.Field(
        ...,
        description="Shared evidence, as a string or an array of user messages containing text and inline images.",
    )
    model: typing.Literal["gpt-6-luna"] = pydantic.Field(
        "gpt-6-luna",
        description="Model ID used to evaluate the questions.",
    )
    questions: collections.abc.Sequence[DecisionsQuestion] = pydantic.Field(
        ...,
        description="Ordered predicate, choice, or score questions evaluated against the shared input.",
    )
    safety_identifier: str | None = pydantic.Field(
        None,
        description="Opaque caller-provided end-user identifier.",
    )


@app.post("/v1/decisions")
async def decisions(
    request: fastapi.Request,
    body: V1Decisions,
    x_auth_request_user: str = fastapi.Header(default="anonymous"),
):
    context = APIContext(
        context_id=uuid.uuid4().hex,
        memory_type=s.memory_type,
        embedding_model=s.embedding_model,
        encoder=encoder,
        user=x_auth_request_user,
    )

    rate_limiter = await get_rate_limiter()
    rate_limiter_key = x_auth_request_user
    limit = context.limit or s.rate_limit_per_interval

    rate_limit_info = await rate_limiter.remaining(rate_limiter_key, limit)

    if rate_limit_info.is_exceeded:
        retry_after = max(1, rate_limit_info.reset_timestamp - int(time.time()))
        rate_limit_info.retry_after = retry_after

        return fastapi.responses.JSONResponse(
            {"error": {"message": "Too Many Requests", "type": "rate_limit_error"}},
            status_code=429,
            headers=rate_limit_headers(rate_limit_info),
        )

    model = cortex.llm.openai.model.CompletionModel(body.model)

    try:
        async with api.cancellation.cancel_on_disconnect(request):
            response = await cortex.llm.openai.AsyncOpenAI(
                http_client=httpx.AsyncClient(
                    timeout=None,
                    mounts={
                        "http://": httpx.AsyncHTTPTransport(
                            proxy=os.getenv("HTTP_PROXY")
                        ),
                        "https://": httpx.AsyncHTTPTransport(
                            proxy=os.getenv("HTTPS_PROXY")
                        ),
                    },
                    verify=os.getenv("SSL_CERT_FILE"),
                ),
            ).decisions.create(
                model=model,
                input=body.input
                if isinstance(body.input, str)
                else [item.model_dump(exclude_none=True) for item in body.input],
                questions=[
                    question.model_dump(exclude_none=True)
                    for question in body.questions
                ],
                safety_identifier=body.safety_identifier
                if body.safety_identifier is not None
                else openai._types.NOT_GIVEN,
            )

        context.increment_prompt_tokens(model, response.usage.input_tokens)
        context.increment_completion_tokens(model, response.usage.output_tokens)

        cached = response.usage.input_tokens_details.cached_tokens
        written = response.usage.input_tokens_details.cache_write_tokens
        # Decisions charges no output, and cached and cache-written input 0.1 and 1.25 times the prompt price: https://developers.openai.com/api/docs/guides/decisions https://developers.openai.com/api/docs/pricing
        await count_token(
            context,
            rate_limiter,
            rate_limiter_key,
            int(
                (
                    response.usage.input_tokens
                    - cached
                    - written
                    + cached * 0.1
                    + written * 1.25
                )
                * model.prices["price_per_prompt"]
                / s.model.prices["price_per_prompt"]
            ),
        )

        return fastapi.responses.JSONResponse(
            response.model_dump(), headers=rate_limit_headers(rate_limit_info)
        )
    except openai.RateLimitError:
        return fastapi.responses.JSONResponse(
            {"error": {"message": "Too Many Requests", "type": "rate_limit_error"}},
            status_code=429,
        )
    except openai.BadRequestError as e:
        return fastapi.responses.JSONResponse(
            e.response.json(),
            status_code=400,
        )


@app.post("/v1/messages")
async def messages(
    request: fastapi.Request,
    body: api.anthropic.model.V1Messages,
    x_auth_request_user: str = fastapi.Header(default="anonymous"),
):
    buffer = get_sse_buffer()
    last_event_id = request.headers.get("last-event-id")

    if last_event_id is not None and body.stream:
        try:
            stream_id, secret, entry_id = api.sse_buffer.decode_event_id(last_event_id)
        except ValueError:
            return fastapi.responses.JSONResponse(
                {
                    "type": "error",
                    "error": {
                        "type": "invalid_request_error",
                        "message": "Bad Request",
                    },
                },
                status_code=400,
            )

        status = await buffer.get_status(stream_id)
        if status is None:
            return fastapi.responses.JSONResponse(
                {
                    "type": "error",
                    "error": {"type": "invalid_request_error", "message": "Gone"},
                },
                status_code=410,
            )

        rate_limiter = await get_rate_limiter()
        rate_limiter_key = x_auth_request_user
        rate_limit_info = await rate_limiter.remaining(
            rate_limiter_key, s.rate_limit_per_interval
        )

        return sse_starlette.sse.EventSourceResponse(
            buffer.events(stream_id, secret, entry_id),
            headers=rate_limit_headers(rate_limit_info),
        )

    context = APIContext(
        context_id=uuid.uuid4().hex,
        memory_type=s.memory_type,
        embedding_model=s.embedding_model,
        encoder=encoder,
        user=x_auth_request_user,
    )

    rate_limiter = await get_rate_limiter()
    rate_limiter_key = x_auth_request_user
    limit = context.limit or s.rate_limit_per_interval

    rate_limit_info = await rate_limiter.remaining(rate_limiter_key, limit)

    if rate_limit_info.is_exceeded:
        retry_after = max(1, rate_limit_info.reset_timestamp - int(time.time()))
        rate_limit_info.retry_after = retry_after

        return fastapi.responses.JSONResponse(
            {
                "type": "error",
                "error": {"type": "rate_limit_error", "message": "Too Many Requests"},
            },
            status_code=429,
            headers=rate_limit_headers(rate_limit_info),
        )

    try:
        model = body.model

        openai_messages = api.anthropic.adapters.convert_anthropic_messages_to_openai(
            body
        )
        openai_tools = api.anthropic.adapters.convert_anthropic_tools_to_openai(
            body.tools
        )
        openai_tool_choice = (
            api.anthropic.adapters.convert_anthropic_tool_choice_to_openai(
                body.tool_choice
            )
        )

        context.increment_prompt_tokens(
            model,
            len(
                context.encoder.encode(
                    "".join(
                        json.dumps(
                            message,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                        for message in openai_messages
                    )
                )
            ),
        )

        response = await cortex.llm.openai.AsyncOpenAI(
            http_client=httpx.AsyncClient(
                timeout=None,
                mounts={
                    "http://": httpx.AsyncHTTPTransport(proxy=os.getenv("HTTP_PROXY")),
                    "https://": httpx.AsyncHTTPTransport(
                        proxy=os.getenv("HTTPS_PROXY")
                    ),
                },
                verify=os.getenv("SSL_CERT_FILE"),
            ),
        ).chat.completions.create(
            model=model.replace(".", "")
            if os.getenv("OPENAI_API_TYPE") == "azure"
            else model,
            messages=openai_messages,
            reasoning_effort=model.forced_reasoning_effort(None),
            max_completion_tokens=model.max_completion_tokens,
            temperature=body.temperature
            if body.temperature is not None
            else openai._types.NOT_GIVEN,
            top_p=body.top_p if body.top_p is not None else openai._types.NOT_GIVEN,
            stop=list(body.stop_sequences)
            if body.stop_sequences is not None
            else openai._types.NOT_GIVEN,
            tools=openai_tools,
            tool_choice=openai_tool_choice,
            stream=body.stream,
        )

        if body.stream:
            stream_id = uuid.uuid4().hex
            secret = await buffer.open(stream_id)

            async def _consume_messages_stream() -> None:
                try:
                    async with buffer.produce(stream_id, secret):
                        adapter = api.anthropic.adapters.StreamingAdapter(
                            model=str(model),
                        )

                        await buffer.append(
                            stream_id,
                            secret,
                            adapter.create_message_start_event(
                                input_tokens=sum(context.prompt_tokens.values())
                            ).model_dump_json(),
                            event="message_start",
                        )

                        try:
                            async for chunk in response:
                                for event in adapter.process_openai_chunk(chunk):
                                    await buffer.append(
                                        stream_id,
                                        secret,
                                        event.model_dump_json(),
                                        event=event.type,
                                    )

                                    if isinstance(
                                        event,
                                        api.anthropic.model.ContentBlockDeltaEvent,
                                    ):
                                        if isinstance(
                                            event.delta, api.anthropic.model.TextDelta
                                        ):
                                            context.increment_completion_tokens(
                                                model,
                                                len(
                                                    context.encoder.encode(
                                                        event.delta.text
                                                    )
                                                ),
                                            )

                                    if isinstance(
                                        event, api.anthropic.model.MessageStopEvent
                                    ):
                                        await count_token(
                                            context, rate_limiter, rate_limiter_key
                                        )

                        except (
                            httpx.RemoteProtocolError,
                            httpx.ReadTimeout,
                            openai.APIConnectionError,
                        ) as e:
                            raise cortex.exceptions.RetryableError(e) from e
                        except openai.APIError as e:
                            match e.code:
                                case "server_error" | "rate_limit_exceeded":
                                    raise cortex.exceptions.RetryableError(e) from e
                            raise e
                except Exception as e:
                    api.telemetry.logger.error(e, exc_info=True)

            _track_background_task(_consume_messages_stream())
            return sse_starlette.sse.EventSourceResponse(
                buffer.events(stream_id, secret),
                headers=rate_limit_headers(rate_limit_info),
            )
        else:
            anthropic_response = (
                api.anthropic.adapters.convert_openai_response_to_anthropic(
                    response, str(model)
                )
            )

            context.increment_completion_tokens(
                model, response.usage.completion_tokens if response.usage else 0
            )

            await count_token(context, rate_limiter, rate_limiter_key)

            return fastapi.responses.JSONResponse(
                anthropic_response.model_dump(),
                headers=rate_limit_headers(rate_limit_info),
            )
    except openai.RateLimitError:
        return fastapi.responses.JSONResponse(
            {
                "type": "error",
                "error": {"type": "rate_limit_error", "message": "Too Many Requests"},
            },
            status_code=429,
        )
    except openai.BadRequestError as e:
        return fastapi.responses.JSONResponse(
            {
                "type": "error",
                "error": {"type": "invalid_request_error", "message": str(e)},
            },
            status_code=400,
        )


@app.exception_handler(404)
async def not_found_exception_handler(
    request: fastapi.Request,
    _exc: fastapi.exceptions.HTTPException,
):
    client = httpx.AsyncClient(
        timeout=None,
        mounts={
            "http://": httpx.AsyncHTTPTransport(proxy=os.getenv("HTTP_PROXY")),
            "https://": httpx.AsyncHTTPTransport(proxy=os.getenv("HTTPS_PROXY")),
        },
        verify=os.getenv("SSL_CERT_FILE"),
    )

    headers = {
        "Authorization": f"Bearer {os.getenv('OPENAI_API_KEY')}",
    }
    if (content_type := request.headers.get("content-type")) is not None:
        headers["Content-Type"] = content_type
    headers["Accept-Encoding"] = request.headers.get("accept-encoding", "identity")

    proxy_request = client.build_request(
        request.method,
        f"https://api.openai.com{request.url.path}",
        content=await request.body(),
        headers=headers,
    )
    response = await client.send(proxy_request, stream=True)

    async def streaming():
        try:
            async for chunk in response.aiter_raw():
                yield chunk
        finally:
            await response.aclose()
            await client.aclose()

    return fastapi.responses.StreamingResponse(
        streaming(),
        status_code=response.status_code,
        headers={k: v for k, v in response.headers.items()},
        media_type=response.headers.get("content-type"),
    )


@app.get("/healthz")
def health() -> str:
    return "OK"


@app.get("/metrics")
def metrics() -> fastapi.Response:
    import prometheus_client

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
