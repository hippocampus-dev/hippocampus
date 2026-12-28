import collections.abc
import json
import os

import numpy
import onnxruntime
import tokenizers

# The exported attention materializes every pair of tokens, so memory grows with the square of the tokens in one run
WINDOW_SIZE = 1024
# `sliding_window` in https://huggingface.co/openai/privacy-filter/blob/main/config.json
WINDOW_MARGIN = 128


class Redactor:
    def __init__(self, model_directory: str):
        directory = os.path.join(
            os.path.expanduser(model_directory), "openai/privacy-filter"
        )
        with open(os.path.join(directory, "config.json")) as f:
            id2label = json.load(f)["id2label"]
        # "O" for the background, or a BIOES tag and a category such as "B-secret"
        self.labels = [
            tuple(id2label[str(i)].partition("-")[::2]) for i in range(len(id2label))
        ]
        self.tokenizer = tokenizers.Tokenizer.from_file(
            os.path.join(directory, "tokenizer.json")
        )
        self.session = onnxruntime.InferenceSession(
            os.path.join(directory, "onnx/model_q4.onnx"),
            providers=["CPUExecutionProvider"],
        )

        self.start = numpy.array(
            [0 if tag in "OBS" else -numpy.inf for tag, _ in self.labels]
        )
        self.end = numpy.array(
            [0 if tag in "OES" else -numpy.inf for tag, _ in self.labels]
        )
        self.transition = numpy.array(
            [
                [
                    0
                    if (
                        next_tag in "IE" and category == next_category
                        if tag in "BI"
                        else next_tag in "OBS"
                    )
                    else -numpy.inf
                    for next_tag, next_category in self.labels
                ]
                for tag, category in self.labels
            ]
        )

    def redact(self, text: str, categories: collections.abc.Collection[str]) -> str:
        encoding = self.tokenizer.encode(text, add_special_tokens=False)
        if not encoding.ids:
            return text

        logits = []
        for first in range(0, len(encoding.ids), WINDOW_SIZE - 2 * WINDOW_MARGIN):
            window_first = max(first - WINDOW_MARGIN, 0)
            last = first + WINDOW_SIZE - 2 * WINDOW_MARGIN
            window = numpy.array(
                [encoding.ids[window_first : last + WINDOW_MARGIN]], dtype=numpy.int64
            )
            (output,) = self.session.run(
                ["logits"],
                {"input_ids": window, "attention_mask": numpy.ones_like(window)},
            )
            logits.extend(output[0, first - window_first : last - window_first])

        # Viterbi over the transitions BIOES allows: https://github.com/openai/privacy-filter#sequence-decoding-rationale-and-calibration
        scores = self.start + logits[0]
        previous_labels = []
        for token_logits in logits[1:]:
            candidates = scores[:, None] + self.transition
            previous_labels.append(candidates.argmax(axis=0))
            scores = candidates.max(axis=0) + token_logits
        path = [int((scores + self.end).argmax())]
        for previous_label in reversed(previous_labels):
            path.append(int(previous_label[path[-1]]))

        redacted = []
        position = 0
        start = 0
        for (token_start, token_end), label in zip(
            encoding.offsets, reversed(path), strict=True
        ):
            tag, category = self.labels[label]
            if tag in "BS":
                start = token_start
            if tag in "ES" and category in categories:
                # A token carries the whitespace before its word
                span = text[start:token_end]
                start += len(span) - len(span.lstrip())
                redacted += [text[position:start], f"[REDACTED:{category.upper()}]"]
                position = token_end
        redacted.append(text[position:])
        return "".join(redacted)
