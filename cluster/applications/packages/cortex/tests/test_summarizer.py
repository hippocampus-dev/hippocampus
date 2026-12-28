import asyncio
import functools
import unittest
import unittest.mock

import cortex.llm.openai.model
import cortex.llm.openai.summarizer.map_reduce
import looptime
import openai.types.chat
import tiktoken


class Failure(Exception):
    pass


class TestCase(unittest.IsolatedAsyncioTestCase):
    loop_factory = staticmethod(
        functools.partial(looptime.new_event_loop, idle_timeout=1)
    )

    async def test_a_failed_chunk_waits_for_the_others_to_be_billed(self):
        summarized = openai.types.chat.ChatCompletion(
            id="chatcmpl-test",
            created=0,
            model="gpt-5-mini",
            object="chat.completion",
            choices=[
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "summary"},
                    "finish_reason": "stop",
                }
            ],
            usage={"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50},
        )

        async def create(model, messages):
            if "failing" in messages[0]["content"]:
                raise Failure
            await asyncio.sleep(1)
            return summarized

        summarizer = cortex.llm.openai.summarizer.map_reduce.MapReduceSummarizer(
            cortex.llm.openai.model.CompletionModel.GPT_5_MINI_ALIAS,
            tiktoken.get_encoding("o200k_base"),
        )
        with unittest.mock.patch("cortex.llm.openai.AsyncOpenAI") as client:
            client.return_value.chat.completions.create = unittest.mock.AsyncMock(
                side_effect=create
            )
            with self.assertRaises(Failure):
                await summarizer._summaries(["failing", "billed"])

        self.assertEqual(summarizer.responses, [summarized])


if __name__ == "__main__":
    unittest.main()
