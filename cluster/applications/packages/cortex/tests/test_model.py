import unittest

import openai

import cortex.llm.openai.model


class TestCase(unittest.TestCase):
    def test_forced_reasoning_effort(self):
        luna = cortex.llm.openai.model.CompletionModel.GPT_6_LUNA
        gpt_5 = cortex.llm.openai.model.CompletionModel.GPT_5
        gpt_4o = cortex.llm.openai.model.CompletionModel.GPT4O
        for model, reasoning_effort, reasoning_disallowed, expected in [
            (luna, "high", True, "none"),
            (luna, None, True, "none"),
            (luna, "high", False, "high"),
            (luna, None, False, openai._types.NOT_GIVEN),
            (gpt_5, "high", True, "high"),
            (gpt_5, None, True, openai._types.NOT_GIVEN),
            (gpt_4o, "high", False, openai._types.NOT_GIVEN),
        ]:
            with self.subTest(
                model=model,
                reasoning_effort=reasoning_effort,
                reasoning_disallowed=reasoning_disallowed,
            ):
                self.assertEqual(
                    model.forced_reasoning_effort(
                        reasoning_effort, reasoning_disallowed=reasoning_disallowed
                    ),
                    expected,
                )


if __name__ == "__main__":
    unittest.main()
