def trim(generated: list[int], window: int = 256, max_period: int = 32) -> list[int]:
    """Returns `generated` without the repeats past the first of the first run of at most `max_period` tokens its last `window` tokens repeat, which models reading a page loop on until max_new_tokens."""
    for end in range(window, len(generated) + 1):
        tail = generated[end - window : end]
        for period in range(1, max_period + 1):
            if tail[period:] == tail[:-period]:
                return generated[: end - window + period]
    return generated
