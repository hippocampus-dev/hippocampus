import collections.abc
import typing
import unittest
import unittest.mock

import openai
import openai.types.chat
import tiktoken

import cortex.llm.openai.agent
import cortex.llm.openai.model
import cortex.llm.openai.summarizer.map_reduce

CLIENT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_clipboard",
            "description": "Read the clipboard",
            "parameters": {"type": "object", "properties": {}},
        },
    }
]


class Context(cortex.llm.openai.agent.Context):
    def __init__(self):
        super().__init__(
            "context",
            cortex.llm.openai.agent.MemoryType.Redis,
            cortex.llm.openai.model.EmbeddingModel.ADA_V3_SMALL,
            tiktoken.get_encoding("o200k_base"),
        )
        self.tool_messages = {}

    async def save_tool_message(
        self, message: collections.abc.Mapping[str, typing.Any]
    ):
        self.tool_messages[message["tool_call_id"]] = message

    async def load_tool_message(
        self, tool_call_id: str
    ) -> collections.abc.Mapping[str, typing.Any] | None:
        return self.tool_messages.get(tool_call_id)

    async def report_progress(
        self, message: str, stage: cortex.llm.openai.agent.ProgressStage
    ):
        pass

    async def consume_budget(self, budget: int) -> bool:
        return True

    async def save_messages(
        self,
        messages: collections.abc.Sequence[collections.abc.Mapping[str, typing.Any]],
    ):
        pass


class Agent(cortex.llm.openai.agent.Agent):
    def __init__(self):
        self.model = cortex.llm.openai.model.CompletionModel.GPT_5_MINI_ALIAS
        self.encoder = tiktoken.get_encoding("o200k_base")
        self.summarize_history = False
        self.calls = []
        self.functions = {
            "open_url": cortex.llm.openai.agent.FunctionDefinition(
                func=self.open_url,
                description="Open URL",
                parameters={
                    "type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"],
                },
            ),
        }

    async def open_url(
        self, url: str, context: cortex.llm.openai.agent.Context
    ) -> cortex.llm.openai.agent.FunctionResult:
        self.calls.append(url)
        return cortex.llm.openai.agent.FunctionResult(response=f"content of {url}")


def completion(
    message: collections.abc.Mapping[str, typing.Any], finish_reason: str
) -> openai.types.chat.ChatCompletion:
    return openai.types.chat.ChatCompletion(
        id="chatcmpl-test",
        created=0,
        model="gpt-5-mini",
        object="chat.completion",
        choices=[{"index": 0, "message": message, "finish_reason": finish_reason}],
    )


TOOL_CALLS = [
    {
        "id": "call_server",
        "type": "function",
        "function": {"name": "open_url", "arguments": '{"url": "https://example.com"}'},
    },
    {
        "id": "call_client",
        "type": "function",
        "function": {"name": "read_clipboard", "arguments": "{}"},
    },
]


class TestCase(unittest.IsolatedAsyncioTestCase):
    async def test_client_tools_return_every_tool_call_unexecuted(self):
        agent = Agent()
        create = unittest.mock.AsyncMock(
            return_value=completion(
                {"role": "assistant", "tool_calls": TOOL_CALLS}, "tool_calls"
            )
        )
        with unittest.mock.patch("cortex.llm.openai.AsyncOpenAI") as client:
            client.return_value.chat.completions.create = create
            response = await agent.chat_completion_loop(
                [{"role": "user", "content": "hello"}],
                Context(),
                tools=[
                    *CLIENT_TOOLS,
                    {
                        "type": "function",
                        "function": {
                            "name": "open_url",
                            "description": "Open URL in the client",
                            "parameters": {"type": "object", "properties": {}},
                        },
                    },
                ],
            )

        self.assertEqual(
            [tool_call.id for tool_call in response.choices[0].message.tool_calls],
            ["call_server", "call_client"],
        )
        self.assertEqual(agent.calls, [])
        self.assertEqual(
            [tool["function"]["name"] for tool in create.call_args.kwargs["tools"]],
            ["open_url", "read_clipboard"],
        )

    async def test_reasoning_effort_is_none_only_with_functions(self):
        for functions, expected in [(Agent().functions, "none"), ({}, "high")]:
            with self.subTest(expected=expected):
                agent = Agent()
                agent.model = cortex.llm.openai.model.CompletionModel.GPT_6_LUNA
                agent.reasoning_effort = "high"
                agent.functions = functions
                create = unittest.mock.AsyncMock(
                    return_value=completion(
                        {"role": "assistant", "content": "done"}, "stop"
                    )
                )
                with unittest.mock.patch("cortex.llm.openai.AsyncOpenAI") as client:
                    client.return_value.chat.completions.create = create
                    await agent.chat_completion_loop(
                        [{"role": "user", "content": "hello"}], Context()
                    )

                self.assertEqual(create.call_args.kwargs["reasoning_effort"], expected)

    async def test_unanswered_server_tool_calls_run_once_across_resends(self):
        agent = Agent()
        context = Context()
        create = unittest.mock.AsyncMock(
            return_value=completion({"role": "assistant", "content": "done"}, "stop")
        )
        messages = [
            {"role": "user", "content": "hello"},
            {"role": "assistant", "tool_calls": TOOL_CALLS},
            {"role": "tool", "tool_call_id": "call_client", "content": "copied"},
        ]
        with unittest.mock.patch("cortex.llm.openai.AsyncOpenAI") as client:
            client.return_value.chat.completions.create = create
            response = await agent.chat_completion_loop(
                messages, context, tools=CLIENT_TOOLS
            )
            self.assertEqual(
                [
                    message.get("tool_call_id")
                    for message in create.call_args.kwargs["messages"]
                ],
                [None, None, "call_client", "call_server"],
            )

            await agent.chat_completion_loop(
                [
                    *messages,
                    {"role": "assistant", "content": "done"},
                    {"role": "user", "content": "again"},
                ],
                context,
                tools=CLIENT_TOOLS,
            )

        self.assertEqual(response.choices[0].message.content, "done")
        self.assertEqual(agent.calls, ["https://example.com"])
        self.assertEqual(
            [
                message.get("tool_call_id")
                for message in create.call_args.kwargs["messages"]
            ],
            [None, None, "call_client", "call_server", None, None],
        )

    async def test_every_round_counts_the_reported_usage_once(self):
        usage = {"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50}

        class Stream(openai.AsyncStream):
            def __init__(self, delta):
                self._iterator = self.chunks(delta)

            async def chunks(self, delta):
                for choices, reported in [
                    ([{"index": 0, "delta": {"role": "assistant"}}], None),
                    ([{"index": 0, "delta": delta}], None),
                    ([{"index": 0, "delta": {}, "finish_reason": "stop"}], None),
                    ([], usage),
                ]:
                    yield openai.types.chat.ChatCompletionChunk(
                        id="chatcmpl-test",
                        created=0,
                        model="gpt-5-mini",
                        object="chat.completion.chunk",
                        choices=choices,
                        usage=reported,
                    )

        tool_calls = TOOL_CALLS[:1]
        for stream, rounds in [
            (
                False,
                [
                    completion(
                        {"role": "assistant", "tool_calls": tool_calls}, "tool_calls"
                    ),
                    completion({"role": "assistant", "content": "done"}, "stop"),
                ],
            ),
            (
                True,
                [
                    Stream(
                        {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    **tool_calls[0],
                                    "function": {"name": "open_url", "arguments": ""},
                                },
                                {
                                    "index": 0,
                                    "function": {
                                        "arguments": tool_calls[0]["function"][
                                            "arguments"
                                        ]
                                    },
                                },
                            ]
                        }
                    ),
                    Stream({"content": "done"}),
                ],
            ),
        ]:
            with self.subTest(stream=stream):
                agent = Agent()
                context = Context()
                if not stream:
                    for response in rounds:
                        response.usage = openai.types.CompletionUsage(**usage)
                with unittest.mock.patch("cortex.llm.openai.AsyncOpenAI") as client:
                    create = unittest.mock.AsyncMock(side_effect=rounds)
                    client.return_value.chat.completions.create = create
                    response = await agent.chat_completion_loop(
                        [{"role": "user", "content": "hello"}], context, stream=stream
                    )
                    if stream:
                        chunks = [chunk async for chunk in response]
                        self.assertEqual(
                            [chunk.choices[0].finish_reason for chunk in chunks],
                            ["stop"],
                        )
                        self.assertEqual(
                            create.call_args.kwargs["stream_options"],
                            {"include_usage": True},
                        )

                self.assertEqual(agent.calls, ["https://example.com"])
                self.assertEqual(context.prompt_tokens, {agent.model: 60})
                self.assertEqual(context.completion_tokens, {agent.model: 40})

    async def test_azure_function_call_stream_is_read_to_the_usage(self):
        yielded = []

        class Stream(openai.AsyncStream):
            def __init__(self):
                self._iterator = self.chunks()

            async def chunks(self):
                for choices, usage in [
                    (
                        [
                            {
                                "index": 0,
                                "delta": {
                                    "tool_calls": [{"index": 0, **TOOL_CALLS[0]}]
                                },
                            }
                        ],
                        None,
                    ),
                    ([{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], None),
                    (
                        [],
                        {
                            "prompt_tokens": 30,
                            "completion_tokens": 20,
                            "total_tokens": 50,
                        },
                    ),
                ]:
                    chunk = openai.types.chat.ChatCompletionChunk(
                        id="chatcmpl-test",
                        created=0,
                        model="gpt-5-mini",
                        object="chat.completion.chunk",
                        choices=choices,
                        usage=usage,
                    )
                    yielded.append(chunk)
                    yield chunk

        with unittest.mock.patch.dict("os.environ", {"OPENAI_API_TYPE": "azure"}):
            function_calls = (
                await cortex.llm.openai.agent.deconstruct_function_call_from_response(
                    Stream()
                )
            )

        self.assertEqual([call.id for call in function_calls], ["call_server"])
        self.assertEqual(yielded[-1].usage.total_tokens, 50)

    async def test_streamed_tool_calls_end_with_finish_reason(self):
        agent = Agent()
        stream = unittest.mock.MagicMock(spec=openai.AsyncStream)
        stream.__aiter__.return_value = [
            openai.types.chat.ChatCompletionChunk(
                id="chatcmpl-test",
                created=0,
                model="gpt-5-mini",
                object="chat.completion.chunk",
                choices=[{"index": 0, "delta": {"tool_calls": [tool_call]}}],
            )
            for index, tool_call in enumerate(TOOL_CALLS)
            for tool_call in (
                {
                    **tool_call,
                    "index": index,
                    "function": {**tool_call["function"], "arguments": ""},
                },
                {
                    "index": index,
                    "function": {"arguments": tool_call["function"]["arguments"]},
                },
            )
        ]
        with unittest.mock.patch("cortex.llm.openai.AsyncOpenAI") as client:
            client.return_value.chat.completions.create = unittest.mock.AsyncMock(
                return_value=stream
            )
            response = await agent.chat_completion_loop(
                [{"role": "user", "content": "hello"}],
                Context(),
                stream=True,
                tools=CLIENT_TOOLS,
            )
            chunks = [chunk async for chunk in response]

        self.assertEqual(
            [
                (tool_call.id, tool_call.function.arguments)
                for tool_call in chunks[0].choices[0].delta.tool_calls
            ],
            [
                (tool_call["id"], tool_call["function"]["arguments"])
                for tool_call in TOOL_CALLS
            ],
        )
        self.assertEqual(chunks[-1].choices[0].finish_reason, "tool_calls")
        self.assertEqual(agent.calls, [])

    async def test_a_failed_summary_counts_the_chunks_already_summarized(self):
        class Failure(Exception):
            pass

        async def summarize(summarizer, content):
            await summarizer._summary(content)
            raise Failure

        context = Context()
        summarized = completion({"role": "assistant", "content": "summary"}, "stop")
        summarized.usage = openai.types.CompletionUsage(
            prompt_tokens=30, completion_tokens=20, total_tokens=50
        )
        with (
            unittest.mock.patch("cortex.llm.openai.AsyncOpenAI") as client,
            unittest.mock.patch.object(
                cortex.llm.openai.summarizer.map_reduce.MapReduceSummarizer,
                "summarize",
                summarize,
            ),
        ):
            client.return_value.chat.completions.create = unittest.mock.AsyncMock(
                return_value=summarized
            )
            with self.assertRaises(Failure):
                await Agent()._summary_function_result_with_cache(
                    "open_url",
                    cortex.llm.openai.agent.FunctionResult(response="long content"),
                    0,
                    "cache_key",
                    context,
                )

        self.assertEqual(
            context.cost,
            cortex.llm.openai.model.CompletionModel.GPT_5_MINI_ALIAS.cost(30, 20),
        )


if __name__ == "__main__":
    unittest.main()
