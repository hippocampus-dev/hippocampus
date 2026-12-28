import abc
import threading

import PIL.Image

import neocr.model


class Recognizer(abc.ABC):
    # The name of the entry of config.yaml it is loaded from
    name: str

    @abc.abstractmethod
    def recognize(
        self, image: PIL.Image.Image, cancelled: threading.Event
    ) -> tuple[list[neocr.model.Block], bool, str]:
        """Returns the blocks of the page in reading order, whether generation stopped short of the end of any of them, and the name of the recognizer that read them."""
        raise NotImplementedError

    def recognize_pages(
        self, images: list[PIL.Image.Image], cancelled: threading.Event
    ) -> list[tuple[list[neocr.model.Block], bool, str]]:
        """Returns what recognize returns for each of the pages, leaving out those after cancelled is set."""
        results = []
        for image in images:
            result = self.recognize(image, cancelled)
            if cancelled.is_set():
                break
            results.append(result)
        return results
