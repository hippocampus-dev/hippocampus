import threading

import vllm
import vllm.sampling_params

# Stops a loop of at most 32 tokens once it has run 256 to 512 tokens, as a multiple of its period lies between 16 and 32
REPETITION = vllm.sampling_params.RepetitionDetectionParams(
    min_pattern_size=16, max_pattern_size=32, min_count=16
)


def chat(
    llm: vllm.LLM,
    conversations: list,
    parameters: vllm.SamplingParams,
    cancelled: threading.Event,
    **kwargs,
) -> list[vllm.RequestOutput] | None:
    """Returns what llm.chat does, or None once cancelled is set, the requests still generating aborted."""
    ids = llm.enqueue_chat(conversations, parameters, use_tqdm=False, **kwargs)
    outputs = []
    while llm.llm_engine.has_unfinished_requests():
        if cancelled.is_set():
            llm.llm_engine.abort_request(ids, internal=True)
            return None
        outputs.extend(output for output in llm.llm_engine.step() if output.finished)
    # https://github.com/vllm-project/vllm/blob/v0.35.0/vllm/entrypoints/common/offline.py, as requests finish out of order
    return sorted(outputs, key=lambda output: int(output.request_id))
