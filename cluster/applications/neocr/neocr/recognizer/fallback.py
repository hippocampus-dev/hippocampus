import threading

import PIL.Image

import neocr.model
import neocr.recognizer
import neocr.telemetry


class FallbackRecognizer(neocr.recognizer.Recognizer):
    def __init__(self, recognizers: list[neocr.recognizer.Recognizer]):
        self.recognizers = recognizers

    def recognize(
        self, image: PIL.Image.Image, cancelled: threading.Event
    ) -> tuple[list[neocr.model.Block], bool, str]:
        with neocr.telemetry.tracer.start_as_current_span("fallback.recognize"):
            first = None
            for recognizer in self.recognizers:
                blocks, truncated, name = recognizer.recognize(image, cancelled)
                if cancelled.is_set() or not truncated:
                    return blocks, truncated, name
                if first is None:
                    first = (blocks, truncated, name)
            return first
