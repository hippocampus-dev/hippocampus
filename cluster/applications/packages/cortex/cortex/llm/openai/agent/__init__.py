import abc
import asyncio
import base64
import collections.abc
import copy
import enum
import json
import os
import re
import time
import typing
import uuid

import aredis_om
import aredis_om.model
import httpx
import numpy
import openai
import openai.types.chat
import openai.types.shared_params
import pydantic
import tiktoken

import cortex.exceptions
import cortex.llm
import cortex.llm.openai.agent.memory
import cortex.llm.openai.model
import cortex.llm.openai.summarizer.map_reduce
import cortex.llm.openai.summarizer.refine


class MemoryType(enum.StrEnum):
    Redis = "redis"


class ProgressStage(enum.StrEnum):
    FunctionCalling = "function_calling"
    ResponseStarting = "response_starting"


class History(pydantic.BaseModel):
    body: bytes
    created_at: float | None = None


_DEFAULT_EXPIRE = 60 * 60 * 24 * 7
_OPENAI_FUNCTION_CALLING_NAME_REGEXP = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class FunctionResult(pydantic.BaseModel):
    instruction: str | None = None
    response: str

    def __str__(self):
        if self.instruction is not None:
            return (
                f"### Instruction\n"
                f"{self.instruction}\n"
                f"\n"
                f"### Response\n"
                f"{self.response}\n"
            )
        return self.response


class FunctionCache(pydantic.BaseModel):
    enabled: bool = False
    similarity_threshold: float = 0.9
    expire: int = _DEFAULT_EXPIRE


class Capability(enum.IntEnum):
    DEFAULT = 1 << 0
    INTERNAL = 1 << 1
    ALL = (1 << 31) - 1


class FunctionDefinition(pydantic.BaseModel):
    func: typing.Callable[
        ...,
        typing.Awaitable[
            FunctionResult | typing.AsyncIterator[openai.types.chat.ChatCompletionChunk]
        ],
    ]
    cache: FunctionCache = pydantic.Field(default_factory=FunctionCache)
    direct_return: bool = False
    consumption_budget: int = 1
    description: str
    strict: bool = False
    parameters: collections.abc.Mapping[str, typing.Any]
    capability: int = Capability.DEFAULT
    dependencies: set["FunctionDefinition"] = pydantic.Field(default_factory=set)
    escalation: typing.Callable[["Context"], str | None] | None = None

    def __hash__(self):
        return hash(self.func)


class Context(abc.ABC):
    context_id: str
    memory_type: MemoryType
    embedding_model: cortex.llm.openai.model.EmbeddingModel
    encoder: tiktoken.Encoding
    prompt_tokens: collections.abc.MutableMapping[
        cortex.llm.openai.model.CompletionModel, int
    ]
    completion_tokens: collections.abc.MutableMapping[
        cortex.llm.openai.model.CompletionModel, int
    ]
    embedding_tokens: collections.abc.MutableMapping[
        cortex.llm.openai.model.EmbeddingModel, int
    ]
    generated_images: collections.abc.MutableMapping[
        cortex.llm.openai.model.ImageModel, int
    ]
    processed_audio_seconds: collections.abc.MutableMapping[
        cortex.llm.openai.model.AudioModel, float
    ]
    current_messages: collections.abc.Sequence[collections.abc.Mapping[str, typing.Any]]
    call_stack: collections.abc.MutableSet[FunctionDefinition]
    cost: float

    def __init__(
        self,
        context_id: str,
        memory_type: MemoryType,
        embedding_model: cortex.llm.openai.model.EmbeddingModel,
        encoder: tiktoken.Encoding,
    ):
        self.context_id = context_id
        self.memory_type = memory_type
        self.embedding_model = embedding_model
        self.encoder = encoder
        self.prompt_tokens = {}
        self.completion_tokens = {}
        self.embedding_tokens = {}
        self.cost = 0.0
        self.generated_images = {}
        self.processed_audio_seconds = {}
        self.converted_text_characters = {}
        self.current_messages = list()
        self.call_stack = set()

    @property
    def capability(self) -> Capability:
        return Capability.ALL

    @property
    def limit(self) -> int | None:
        return None

    @abc.abstractmethod
    async def report_progress(self, message: str, stage: ProgressStage):
        raise NotImplementedError

    async def cache_history(
        self,
        query: str,
        expire: int,
        history: History,
        namespace: str | None = None,
    ) -> str:
        context_id = (
            self.context_id if namespace is None else f"{namespace}:{self.context_id}"
        )
        match self.memory_type:
            case MemoryType.Redis:
                result = await cortex.llm.openai.AsyncOpenAI(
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
                ).embeddings.create(
                    input=[query],
                    model=self.embedding_model,
                    dimensions=cortex.llm.openai.model.OPENAI_VECTOR_SIZE
                    if self.embedding_model
                    in (
                        cortex.llm.openai.model.EmbeddingModel.ADA_V3_SMALL,
                        cortex.llm.openai.model.EmbeddingModel.ADA_V3_LARGE,
                    )
                    else openai._types.NOT_GIVEN,
                )
                await self.increment_embedding_tokens(
                    self.embedding_model, result.usage.prompt_tokens
                )
                saved_history = await cortex.llm.openai.agent.memory.RedisMemory(
                    context_id=context_id,
                    text=query,
                    embedding=result.data[0].embedding,
                    history=base64.b64encode(history.body),
                    created_at=time.time()
                    if history.created_at is None
                    else history.created_at,
                ).save()
                await saved_history.expire(expire)

                return saved_history.pk
            case _:
                raise NotImplementedError

    async def restore_histories(
        self,
        pk: str | None = None,
        query: str | None = None,
        similarity_threshold: float = 0.9,
        namespace: str | None = None,
    ) -> collections.abc.Sequence[History]:
        context_id = (
            self.context_id if namespace is None else f"{namespace}:{self.context_id}"
        )
        match self.memory_type:
            case MemoryType.Redis:
                try:
                    if pk is not None:
                        history_memory = (
                            await cortex.llm.openai.agent.memory.RedisMemory.find(
                                cortex.llm.openai.agent.memory.RedisMemory.pk == pk,
                            ).first()
                        )
                        return [history_memory.history]
                    if query is not None:
                        result = await cortex.llm.openai.AsyncOpenAI(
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
                        ).embeddings.create(
                            input=[query],
                            model=self.embedding_model,
                            dimensions=cortex.llm.openai.model.OPENAI_VECTOR_SIZE
                            if self.embedding_model
                            in (
                                cortex.llm.openai.model.EmbeddingModel.ADA_V3_SMALL,
                                cortex.llm.openai.model.EmbeddingModel.ADA_V3_LARGE,
                            )
                            else openai._types.NOT_GIVEN,
                        )
                        await self.increment_embedding_tokens(
                            self.embedding_model, result.usage.prompt_tokens
                        )

                        memories = await cortex.llm.openai.agent.memory.RedisMemory.find(
                            cortex.llm.openai.agent.memory.RedisMemory.context_id
                            == context_id,
                            knn=aredis_om.KNNExpression(
                                k=3,
                                vector_field=cortex.llm.openai.agent.memory.RedisMemory.embedding,
                                score_field=cortex.llm.openai.agent.memory.RedisMemory.embedding_score,
                                reference_vector=numpy.array(
                                    result.data[0].embedding,
                                    dtype=numpy.float64,
                                ).tobytes(),
                            ),
                        ).all()

                        return [
                            History(
                                body=base64.b64decode(m.history),
                                created_at=m.created_at,
                            )
                            for m in memories
                            if m.similarity >= similarity_threshold
                        ]
                except aredis_om.model.model.NotFoundError:
                    return []
                else:
                    return []

            case _:
                raise NotImplementedError

    async def save_messages(
        self,
        messages: collections.abc.Sequence[collections.abc.Mapping[str, typing.Any]],
    ):
        match self.memory_type:
            case MemoryType.Redis:
                length = await cortex.llm.openai.agent.memory.RedisMemory.db().zcard(
                    f"{self.context_id}:messages"
                )
                for i, message in enumerate(messages):
                    await cortex.llm.openai.agent.memory.RedisMemory.db().zadd(
                        f"{self.context_id}:messages",
                        {
                            json.dumps(
                                message, ensure_ascii=False, separators=(",", ":")
                            ): length + i
                        },
                    )
                await cortex.llm.openai.agent.memory.RedisMemory.db().expire(
                    f"{self.context_id}:messages",
                    _DEFAULT_EXPIRE,
                )
            case _:
                raise NotImplementedError

    async def load_messages(
        self,
    ) -> collections.abc.Sequence[collections.abc.Mapping[str, typing.Any]]:
        match self.memory_type:
            case MemoryType.Redis:
                messages = await cortex.llm.openai.agent.memory.RedisMemory.db().zrange(
                    f"{self.context_id}:messages",
                    0,
                    -1,
                )
                if messages is None:
                    return []
                return [json.loads(message) for message in messages]
            case _:
                raise NotImplementedError

    async def save_tool_message(
        self, message: collections.abc.Mapping[str, typing.Any]
    ):
        match self.memory_type:
            case MemoryType.Redis:
                await cortex.llm.openai.agent.memory.RedisMemory.db().setex(
                    f"tool_call:{message['tool_call_id']}",
                    _DEFAULT_EXPIRE,
                    json.dumps(message, ensure_ascii=False, separators=(",", ":")),
                )
            case _:
                raise NotImplementedError

    async def load_tool_message(
        self, tool_call_id: str
    ) -> collections.abc.Mapping[str, typing.Any] | None:
        match self.memory_type:
            case MemoryType.Redis:
                message = await cortex.llm.openai.agent.memory.RedisMemory.db().get(
                    f"tool_call:{tool_call_id}"
                )
                if message is None:
                    return None
                return json.loads(message)
            case _:
                raise NotImplementedError

    async def get_budget(self) -> int:
        match self.memory_type:
            case MemoryType.Redis:
                budget = await cortex.llm.openai.agent.memory.RedisMemory.db().get(
                    f"{self.context_id}:budget"
                )
                if budget is None:
                    return 0
                return int(budget)
            case _:
                raise NotImplementedError

    async def acquire_budget(self, budget: int):
        match self.memory_type:
            case MemoryType.Redis:
                await cortex.llm.openai.agent.memory.RedisMemory.db().setex(
                    f"{self.context_id}:budget",
                    _DEFAULT_EXPIRE,
                    budget,
                )
            case _:
                raise NotImplementedError

    async def consume_budget(self, budget: int) -> bool:
        match self.memory_type:
            case MemoryType.Redis:
                remaining_budget = await self.get_budget()
                if remaining_budget < budget:
                    return False
                await cortex.llm.openai.agent.memory.RedisMemory.db().decr(
                    f"{self.context_id}:budget", budget
                )
                return True
            case _:
                raise NotImplementedError

    async def increment_prompt_tokens(
        self, model: cortex.llm.openai.model.CompletionModel, prompt_tokens: int
    ):
        if model not in self.prompt_tokens:
            self.prompt_tokens[model] = 0
        self.prompt_tokens[model] += prompt_tokens

    async def increment_completion_tokens(
        self, model: cortex.llm.openai.model.CompletionModel, completion_tokens: int
    ):
        if model not in self.completion_tokens:
            self.completion_tokens[model] = 0
        self.completion_tokens[model] += completion_tokens

    async def increment_usage(
        self,
        model: cortex.llm.openai.model.CompletionModel,
        prompt_tokens: int,
        completion_tokens: int,
        cached_tokens: int = 0,
        cache_write_tokens: int = 0,
        service_tier: str | None = None,
        cache_write_ttl_12h_tokens: int = 0,
    ):
        await self.increment_prompt_tokens(model, prompt_tokens)
        await self.increment_completion_tokens(model, completion_tokens)
        self.cost += model.cost(
            prompt_tokens,
            completion_tokens,
            cached_tokens,
            cache_write_tokens,
            service_tier,
            cache_write_ttl_12h_tokens,
        )

    async def increment_chat_usage(
        self,
        model: cortex.llm.openai.model.CompletionModel,
        usage: openai.types.CompletionUsage,
        service_tier: str | None,
    ):
        details = usage.prompt_tokens_details
        await self.increment_usage(
            model,
            usage.prompt_tokens,
            usage.completion_tokens,
            (details.cached_tokens or 0) if details is not None else 0,
            (details.cache_write_tokens or 0) if details is not None else 0,
            service_tier,
        )

    async def increment_embedding_tokens(
        self, model: cortex.llm.openai.model.EmbeddingModel, embedding_tokens: int
    ):
        if model not in self.embedding_tokens:
            self.embedding_tokens[model] = 0
        self.embedding_tokens[model] += embedding_tokens
        self.cost += embedding_tokens * model.price

    async def increment_generated_images(
        self, model: cortex.llm.openai.model.ImageModel, count: int
    ):
        if model not in self.generated_images:
            self.generated_images[model] = 0
        self.generated_images[model] += count

    async def increment_processed_audio_seconds(
        self, model: cortex.llm.openai.model.AudioModel, duration: float
    ):
        if model not in self.processed_audio_seconds:
            self.processed_audio_seconds[model] = 0
        self.processed_audio_seconds[model] += duration
        self.cost += duration * model.price

    async def increment_converted_text_characters(
        self, model: cortex.llm.openai.model.AudioModel, characters: int
    ):
        if model not in self.converted_text_characters:
            self.converted_text_characters[model] = 0
        self.converted_text_characters[model] += characters
        self.cost += characters * model.price


async def deconstruct_function_call_from_response(
    response: openai.types.chat.ChatCompletion
    | collections.abc.AsyncIterator[openai.types.chat.ChatCompletionChunk],
) -> collections.abc.Sequence[openai.types.chat.ChatCompletionMessageToolCall]:
    function_calls = []
    if not isinstance(response, openai.types.chat.ChatCompletion):
        async for r in response:
            if len(r.choices) == 0:
                continue

            choice = r.choices[0]

            # Skip the function calling when the response is not a function call
            if os.getenv("OPENAI_API_TYPE") == "azure":
                if (
                    choice.delta.tool_calls is None and len(function_calls) == 0
                ) or choice.delta.refusal is not None:
                    return function_calls
            else:
                if choice.delta.content is not None or choice.delta.refusal is not None:
                    return function_calls

            if choice.delta.tool_calls is not None:
                for tool_call in choice.delta.tool_calls:
                    if (
                        tool_call.id is not None
                        and tool_call.type is not None
                        and tool_call.function is not None
                    ):
                        function_calls.append(
                            openai.types.chat.ChatCompletionMessageToolCall(
                                id=tool_call.id,
                                type=tool_call.type,
                                function=tool_call.function.model_dump(),
                            )
                        )
                    function_calls[
                        tool_call.index
                    ].function.arguments += tool_call.function.arguments
        return function_calls

    if len(response.choices) > 0:
        choice = response.choices[0]
        if choice.message.tool_calls is not None:
            return choice.message.tool_calls

    return function_calls


async def construct_function_result_from_response(
    function_result: FunctionResult,
    response: openai.types.chat.ChatCompletion
    | collections.abc.AsyncIterator[openai.types.chat.ChatCompletionChunk],
) -> (
    openai.types.chat.ChatCompletion
    | typing.AsyncGenerator[openai.types.chat.ChatCompletionChunk, None]
):
    if not isinstance(response, openai.types.chat.ChatCompletion):

        async def async_generator():
            yield openai.types.chat.ChatCompletionChunk(
                choices=[
                    openai.types.chat.ChatCompletionMessage(
                        role="assistant",
                        content=str(function_result),
                    ),
                ],
            )

        return async_generator()

    response.choices[0].message.tool_calls = None
    response.choices[0].message.content = str(function_result)

    return response


class Agent(abc.ABC):
    model: cortex.llm.openai.model.CompletionModel
    reasoning_effort: openai.types.chat.ChatCompletionReasoningEffort | None = None
    verbosity: typing.Literal["low", "medium", "high"] = "medium"
    encoder: tiktoken.Encoding
    system_prompt: str | None = None
    functions: collections.abc.MutableMapping[str, FunctionDefinition]
    summarize_history: bool = True
    input_guardrails: collections.abc.Sequence[cortex.llm.Guardrail] = ()
    output_guardrails: collections.abc.Sequence[cortex.llm.Guardrail] = ()

    async def chat_completion_loop(
        self,
        messages: collections.abc.Sequence[collections.abc.Mapping[str, typing.Any]],
        context: Context,
        response_format: openai.types.shared_params.ResponseFormatText
        | openai.types.shared_params.ResponseFormatJSONObject
        | openai.types.shared_params.ResponseFormatJSONSchema
        | None = None,
        stream: bool = False,
        tools: collections.abc.Sequence[collections.abc.Mapping[str, typing.Any]] = (),
    ) -> (
        openai.types.chat.ChatCompletion
        | typing.AsyncGenerator[openai.types.chat.ChatCompletionChunk, None]
    ):
        await self._run_guardrails(self.input_guardrails, messages)
        return await self._chat_completion_loop(
            messages,
            context,
            response_format=response_format,
            stream=stream,
            tools=[
                tool for tool in tools if tool["function"]["name"] not in self.functions
            ],
        )

    async def _chat_completion_loop(
        self,
        messages: collections.abc.Sequence[collections.abc.Mapping[str, typing.Any]],
        context: Context,
        response_format: openai.types.shared_params.ResponseFormatText
        | openai.types.shared_params.ResponseFormatJSONObject
        | openai.types.shared_params.ResponseFormatJSONSchema
        | None = None,
        stream: bool = False,
        tools: collections.abc.Sequence[collections.abc.Mapping[str, typing.Any]] = (),
    ) -> (
        openai.types.chat.ChatCompletion
        | typing.AsyncGenerator[openai.types.chat.ChatCompletionChunk, None]
    ):
        if self.system_prompt is not None:
            messages = [
                {
                    "role": "system",
                    "content": self.system_prompt,
                },
                *messages,
            ]

        functions = [
            {
                "type": "function",
                "function": {
                    "name": key,
                    "description": definition.description,
                    "strict": definition.strict,
                    "parameters": definition.parameters,
                },
            }
            for key, definition in self.functions.items()
            if definition.capability & context.capability
            and (
                len(definition.dependencies) == 0
                or definition.dependencies & context.call_stack
            )
        ] + list(tools)

        # A client given tools returns every tool call and answers only its own, so the rest arrive unanswered in every later request
        client_tool_names = {tool["function"]["name"] for tool in tools}
        remaining_tokens = (
            self.model.max_tokens
            - self._calculate_consumed_prompt_tokens(messages, functions)
        )
        answered_messages = []
        start = 0
        while start < len(messages):
            end = start + 1
            while end < len(messages) and messages[end]["role"] == "tool":
                end += 1
            answered_messages.extend(messages[start:end])
            answered = {
                message.get("tool_call_id") for message in messages[start + 1 : end]
            }
            pending = []
            for tool_call in messages[start].get("tool_calls") or []:
                if (
                    tool_call["id"] in answered
                    or tool_call["function"]["name"] in client_tool_names
                ):
                    continue
                tool_message = await context.load_tool_message(tool_call["id"])
                if tool_message is None:
                    pending.append(
                        openai.types.chat.ChatCompletionMessageToolCall(**tool_call)
                    )
                else:
                    answered_messages.append(tool_message)
            if len(pending) > 0:
                tool_messages = await self._call_functions(
                    pending, messages[start], None, remaining_tokens, context
                )
                for tool_message in tool_messages:
                    await context.save_tool_message(tool_message)
                answered_messages.extend(tool_messages)
            start = end
        messages = answered_messages

        # Summarize messages when reaching the max tokens
        prompt_tokens = self._calculate_consumed_prompt_tokens(messages, functions)
        if self.summarize_history and prompt_tokens > self.model.max_tokens:
            summarizer = cortex.llm.openai.summarizer.refine.RefineSummarizer(
                cortex.llm.openai.model.CompletionModel.GPT_5_MINI_ALIAS,
                self.encoder,
            )
            try:
                summary = await summarizer.summarize(
                    "".join(
                        [
                            json.dumps(
                                message, ensure_ascii=False, separators=(",", ":")
                            )
                            for message in messages[0:-1]
                        ]
                    ),
                )
            finally:
                for response in summarizer.responses:
                    await context.increment_chat_usage(
                        summarizer.model, response.usage, response.service_tier
                    )
            messages = [
                {
                    "role": "system",
                    "content": (
                        "Below is a summary of our conversation so far.\n"
                        "Please continue the conversation based on it.\n"
                        "---\n"
                        "{summary}\n"
                        "---"
                    ).format(summary=summary),
                },
                *messages[
                    max(
                        index
                        for index, message in enumerate(messages)
                        if message["role"] != "tool"
                    ) :
                ],
            ]

        prompt_tokens = self._calculate_consumed_prompt_tokens(messages, functions)

        try:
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
            ).chat.completions.create(
                model=self.model.replace(".", "")
                if os.getenv("OPENAI_API_TYPE") == "azure"
                else self.model,
                messages=messages,
                reasoning_effort=self.model.forced_reasoning_effort(
                    self.reasoning_effort, reasoning_disallowed=len(functions) > 0
                ),
                verbosity=self.verbosity
                if self.model.verbosity_supported
                else openai._types.NOT_GIVEN,
                tools=[
                    openai.types.chat.ChatCompletionToolParam(**function)
                    for function in functions
                ]
                if self.model.tools_supported
                else openai._types.NOT_GIVEN,
                tool_choice="auto"
                if self.model.tools_supported
                else openai._types.NOT_GIVEN,
                max_completion_tokens=self.model.max_completion_tokens,
                response_format=response_format
                if response_format is not None
                else openai._types.NOT_GIVEN,
                stream=stream,
                stream_options={"include_usage": True}
                if stream
                else openai._types.NOT_GIVEN,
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
        except openai.APIError as e:
            match e.code:
                case "server_error" | "rate_limit_exceeded":
                    raise cortex.exceptions.RetryableError(e) from e
            raise e

        if isinstance(response, openai.types.chat.ChatCompletion):
            if response.usage is not None:
                await context.increment_chat_usage(
                    self.model, response.usage, response.service_tier
                )
        else:
            upstream = response

            async def counted_stream():
                # The usage chunk is the last one, so a stream cut short is counted from what it carried
                completion_texts = []
                counted = False
                try:
                    async for chunk in upstream:
                        if chunk.usage is not None:
                            await context.increment_chat_usage(
                                self.model, chunk.usage, chunk.service_tier
                            )
                            counted = True
                            if len(chunk.choices) == 0:
                                continue
                        for choice in chunk.choices:
                            completion_texts.extend(
                                text
                                for text in (
                                    choice.delta.content,
                                    choice.delta.refusal,
                                )
                                if text is not None
                            )
                            for tool_call in choice.delta.tool_calls or []:
                                if tool_call.function is not None:
                                    completion_texts.append(
                                        tool_call.function.arguments or ""
                                    )
                        yield chunk
                finally:
                    if not counted:
                        await context.increment_usage(
                            self.model,
                            prompt_tokens,
                            len(
                                self.encoder.encode(
                                    "".join(completion_texts),
                                    disallowed_special=(),
                                )
                            ),
                        )

            response = counted_stream()

        try:
            function_calls = await deconstruct_function_call_from_response(response)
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

        if len(function_calls) == 0:
            # No need to execute any function
            await context.report_progress(
                f"{self.__class__.__name__}",
                stage=ProgressStage.ResponseStarting,
            )

            if self.output_guardrails:
                if not isinstance(response, openai.types.chat.ChatCompletion):
                    return self._collect_stream_with_output_guardrails(response)
                await self._run_guardrails(
                    self.output_guardrails,
                    [
                        {
                            "role": "assistant",
                            "content": response.choices[0].message.content,
                        }
                    ],
                )

            return response

        if len(tools) > 0:
            if not isinstance(response, openai.types.chat.ChatCompletion):

                async def async_generator():
                    chunk = {
                        "id": f"chatcmpl-{uuid.uuid4().hex}",
                        "created": int(time.time()),
                        "model": self.model,
                        "object": "chat.completion.chunk",
                    }
                    yield openai.types.chat.ChatCompletionChunk(
                        **chunk,
                        choices=[
                            {
                                "index": 0,
                                "delta": {
                                    "role": "assistant",
                                    "tool_calls": [
                                        {"index": index, **function_call.model_dump()}
                                        for index, function_call in enumerate(
                                            function_calls
                                        )
                                    ],
                                },
                            }
                        ],
                    )
                    yield openai.types.chat.ChatCompletionChunk(
                        **chunk,
                        choices=[
                            {"index": 0, "delta": {}, "finish_reason": "tool_calls"}
                        ],
                    )

                return async_generator()

            return response

        assistant_message = {
            "role": "assistant",
            "content": None,
            "tool_calls": [tool_call.model_dump() for tool_call in function_calls],
        }
        # The remaining budget for the function results excludes the function call itself
        completion_tokens = len(
            self.encoder.encode(
                json.dumps(
                    assistant_message,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    default=lambda x: x.model_dump(),
                ),
                disallowed_special=(),
            )
        )

        tool_messages = await self._call_functions(
            function_calls,
            assistant_message,
            response,
            self.model.max_tokens - prompt_tokens - completion_tokens,
            context,
        )
        if not isinstance(tool_messages, list):
            return tool_messages

        _ = asyncio.create_task(
            context.save_messages([assistant_message, *tool_messages])
        )

        next_messages = [*messages, assistant_message, *tool_messages]
        return await self._chat_completion_loop(
            next_messages,
            context,
            response_format=response_format,
            stream=stream,
            tools=tools,
        )

    async def _call_functions(
        self,
        function_calls: collections.abc.Sequence[
            openai.types.chat.ChatCompletionMessageToolCall
        ],
        assistant_message: collections.abc.MutableMapping[str, typing.Any],
        response: openai.types.chat.ChatCompletion
        | collections.abc.AsyncIterator[openai.types.chat.ChatCompletionChunk]
        | None,
        remaining_tokens: int,
        context: Context,
    ) -> (
        list[collections.abc.Mapping[str, typing.Any]]
        | openai.types.chat.ChatCompletion
        | typing.AsyncGenerator[openai.types.chat.ChatCompletionChunk, None]
    ):
        tool_messages = []

        for function_call in function_calls:
            name = function_call.function.name
            arguments = function_call.function.arguments

            # function calling may return an invalid function name
            if not _OPENAI_FUNCTION_CALLING_NAME_REGEXP.match(name):
                replaced_function_call = (
                    openai.types.chat.ChatCompletionMessageToolCall(
                        **function_call.model_dump(),
                    )
                )
                replaced_function_call.function.name = "invalid"

                assistant_message["tool_calls"] = [
                    replaced_function_call.model_dump()
                    if tool_call["id"] == function_call.id
                    else tool_call
                    for tool_call in assistant_message["tool_calls"]
                ]
                tool_messages.append(
                    {
                        "tool_call_id": function_call.id,
                        "role": "tool",
                        "name": replaced_function_call.function.name,
                        "content": "name is not match with ^[a-zA-Z0-9_-]{1,64}$",
                    }
                )
                continue

            # function calling may return a nonexistent function name
            if name not in self.functions:
                tool_messages.append(
                    {
                        "tool_call_id": function_call.id,
                        "role": "tool",
                        "name": name,
                        "content": "name is not found",
                    }
                )
                continue

            # Execute a function when the budget is enough
            if not await context.consume_budget(
                self.functions[name].consumption_budget
            ):
                raise cortex.exceptions.InsufficientBudgetError

            try:
                raw_arguments = json.loads(arguments)
            except json.JSONDecodeError:
                tool_messages.append(
                    {
                        "tool_call_id": function_call.id,
                        "role": "tool",
                        "name": name,
                        "content": "arguments is not a valid JSON string",
                    }
                )
                continue

            context.call_stack.add(self.functions[name])
            await context.report_progress(
                f"# {self.functions[name].description}\n"
                f"{self.__class__.__name__}.{name}({json.dumps(raw_arguments, ensure_ascii=False)})",
                stage=ProgressStage.FunctionCalling,
            )

            cache_key = json.dumps(
                {"name": name, "arguments": raw_arguments}, ensure_ascii=False
            )

            function_result = await self._execute_function_or_cache(
                name,
                raw_arguments,
                cache_key,
                context,
            )

            # Directly return function_result as this agent's response
            if (
                response is not None
                and len(function_calls) == 1
                and self.functions[name].direct_return
            ):
                if isinstance(function_result, collections.abc.AsyncIterator):
                    if self.output_guardrails:
                        return self._collect_stream_with_output_guardrails(
                            function_result
                        )
                    return function_result
                if self.output_guardrails:
                    await self._run_guardrails(
                        self.output_guardrails,
                        [{"role": "assistant", "content": str(function_result)}],
                    )
                return await construct_function_result_from_response(
                    function_result, response
                )

            function_result = await self._summary_function_result_with_cache(
                name,
                function_result,
                remaining_tokens,
                cache_key,
                context,
            )

            tool_messages.append(
                {
                    "tool_call_id": function_call.id,
                    "role": "tool",
                    "name": name,
                    "content": str(function_result),
                }
            )

        return tool_messages

    def _calculate_consumed_prompt_tokens(
        self,
        messages: collections.abc.Sequence[
            collections.abc.MutableMapping[str, typing.Any]
        ],
        functions: collections.abc.Sequence[collections.abc.Mapping[str, typing.Any]],
    ) -> int:
        consumed_messages = copy.deepcopy(messages)
        for message in consumed_messages:
            content = message.get("content")
            if not isinstance(content, collections.abc.MutableSequence):
                continue
            message["content"] = [
                c
                for c in content
                if not (
                    isinstance(c, collections.abc.Mapping)
                    and c.get("type") == "image_url"
                )
            ]

        prompts = [
            json.dumps(message, ensure_ascii=False, separators=(",", ":"))
            for message in consumed_messages
        ] + [
            json.dumps(function, ensure_ascii=False, separators=(",", ":"))
            for function in functions
        ]
        prompt_tokens = len(
            self.encoder.encode("".join(prompts), disallowed_special=())
        )

        return prompt_tokens

    async def _execute_function_or_cache(
        self,
        name: str,
        raw_arguments: collections.abc.Mapping[str, typing.Any],
        cache_key: str,
        context: Context,
    ) -> FunctionResult | typing.AsyncIterator[openai.types.chat.ChatCompletionChunk]:
        if self.functions[name].cache.enabled:
            cache = await context.restore_histories(
                query=cache_key,
                # Absorb shaking of function calling
                similarity_threshold=self.functions[name].cache.similarity_threshold,
            )

            if len(cache) > 0:
                return FunctionResult(
                    # Pick the first cache sorted by score
                    response=cache[0].body.decode("utf-8"),
                )

        actual_arguments = {
            key: value
            for key, value in raw_arguments.items()
            if key in self.functions[name].parameters.get("properties", {})
        }

        if set(self.functions[name].parameters.get("required", [])) - set(
            actual_arguments.keys()
        ):
            return FunctionResult(
                response="Required parameters are missing",
            )

        return await self.functions[name].func(**actual_arguments, context=context)

    async def _summary_function_result_with_cache(
        self,
        name: str,
        function_result: FunctionResult,
        remaining_tokens: int,
        cache_key: str,
        context: Context,
    ) -> FunctionResult:
        tokens = len(
            self.encoder.encode(function_result.response, disallowed_special=())
        )
        if tokens > remaining_tokens:
            summarizer = cortex.llm.openai.summarizer.map_reduce.MapReduceSummarizer(
                cortex.llm.openai.model.CompletionModel.GPT_5_MINI_ALIAS,
                self.encoder,
                max_challenge=1,
            )
            try:
                function_result.response = await summarizer.summarize(
                    function_result.response
                )
            finally:
                for response in summarizer.responses:
                    await context.increment_chat_usage(
                        summarizer.model, response.usage, response.service_tier
                    )

        if self.functions[name].cache.enabled:
            await context.cache_history(
                cache_key,
                self.functions[name].cache.expire,
                cortex.llm.openai.agent.History(
                    body=bytes(function_result.response, encoding="utf-8")
                ),
            )

        return function_result

    async def _run_guardrails(
        self,
        guardrails: collections.abc.Iterable[cortex.llm.Guardrail],
        messages: collections.abc.Sequence[collections.abc.Mapping[str, typing.Any]],
    ) -> None:
        items = list(guardrails)
        results = await asyncio.gather(*(g.check(messages) for g in items))
        for guardrail, result in zip(items, results):
            if result.tripwire:
                raise cortex.exceptions.GuardrailTripwireError(guardrail, result)

    async def _collect_stream_with_output_guardrails(
        self,
        response: typing.AsyncIterator[openai.types.chat.ChatCompletionChunk],
    ) -> typing.AsyncGenerator[openai.types.chat.ChatCompletionChunk, None]:
        chunks = [chunk async for chunk in response]
        content = "".join(
            chunk.choices[0].delta.content
            for chunk in chunks
            if len(chunk.choices) > 0 and chunk.choices[0].delta.content is not None
        )
        await self._run_guardrails(
            self.output_guardrails,
            [{"role": "assistant", "content": content}],
        )
        for chunk in chunks:
            yield chunk
