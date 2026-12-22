import threading

import PIL.Image

import neocr.model
import neocr.recognizer
import neocr.telemetry

# The labels of pictures among those of lightonocr, paddleocr-vl and stockmark-ocr, which a crop of one reads back
FIGURE_CATEGORIES = {"chart", "image", "figure"}


class FiguresRecognizer(neocr.recognizer.Recognizer):
    def __init__(
        self,
        recognizer: neocr.recognizer.Recognizer,
        figures: neocr.recognizer.Recognizer,
        categories: set[str],
    ):
        self.recognizer = recognizer
        self.figures = figures
        self.categories = categories

    def recognize(
        self, image: PIL.Image.Image, cancelled: threading.Event
    ) -> tuple[list[neocr.model.Block], bool, str]:
        return next(
            iter(self.recognize_pages([image], cancelled)), ([], False, self.name)
        )

    def recognize_pages(
        self, images: list[PIL.Image.Image], cancelled: threading.Event
    ) -> list[tuple[list[neocr.model.Block], bool, str]]:
        with neocr.telemetry.tracer.start_as_current_span("figures.recognize_pages"):
            results = self.recognizer.recognize_pages(images, cancelled)
            if cancelled.is_set():
                return results
            targets = [
                (p, b)
                for p, (blocks, _, _) in enumerate(results)
                for b, block in enumerate(blocks)
                if block.category in self.categories
                and not block.content
                # smart_resize of the image processors of transformers refuses an aspect ratio over 200
                and 0
                < min(block.bbox[2] - block.bbox[0], block.bbox[3] - block.bbox[1])
                * 200
                >= max(block.bbox[2] - block.bbox[0], block.bbox[3] - block.bbox[1])
            ]
            readings = self.figures.recognize_pages(
                [images[p].crop(results[p][0][b].bbox) for p, b in targets], cancelled
            )
            for (p, b), (blocks, _, _) in zip(targets, readings):
                read = [
                    block
                    for block in blocks
                    if block.category in FIGURE_CATEGORIES and block.content
                ] or [block for block in blocks if block.content]
                if len(read) == 0:
                    continue
                results[p][0][b] = results[p][0][b].model_copy(
                    update={
                        "format": read[0].format if len(read) == 1 else "markdown",
                        "content": "\n\n".join(block.content for block in read),
                    }
                )
            return results
