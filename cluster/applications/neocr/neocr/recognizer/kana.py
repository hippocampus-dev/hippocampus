import re
import threading

import PIL.Image

import neocr.model
import neocr.recognizer
import neocr.telemetry


def encodable(character: str, encoding: str) -> bool:
    try:
        character.encode(encoding)
        return True
    except UnicodeEncodeError:
        return False


# The kanji of JIS X 0208 that neither GB 2312 nor Big5 with the ETEN extensions holds, the forms only Japanese writes, which euc_jp would widen with JIS X 0212
JAPANESE_KANJI = frozenset(
    character
    for character in map(chr, range(0x4E00, 0xA000))
    if encodable(character, "shift_jis")
    and not encodable(character, "gb2312")
    and not encodable(character, "cp950")
)


class KanaRecognizer(neocr.recognizer.Recognizer):
    def __init__(
        self,
        recognizer: neocr.recognizer.Recognizer,
        japanese: neocr.recognizer.Recognizer,
        pattern: re.Pattern,
        kanji_share: float,
    ):
        self.recognizer = recognizer
        self.japanese = japanese
        self.pattern = pattern
        self.kanji_share = kanji_share

    def recognize(
        self, image: PIL.Image.Image, cancelled: threading.Event
    ) -> tuple[list[neocr.model.Block], bool, str]:
        return next(
            iter(self.recognize_pages([image], cancelled)), ([], False, self.name)
        )

    def recognize_pages(
        self, images: list[PIL.Image.Image], cancelled: threading.Event
    ) -> list[tuple[list[neocr.model.Block], bool, str]]:
        with neocr.telemetry.tracer.start_as_current_span("kana.recognize_pages"):
            results = self.recognizer.recognize_pages(images, cancelled)
            if cancelled.is_set():
                return results
            indices = []
            for i, (blocks, _, _) in enumerate(results):
                text = "".join(block.content for block in blocks)
                kanji = [c for c in text if "一" <= c <= "鿿"]
                if self.pattern.search(text) or (
                    self.kanji_share > 0
                    and len(kanji) > 0
                    and sum(c in JAPANESE_KANJI for c in kanji)
                    >= self.kanji_share * len(kanji)
                ):
                    indices.append(i)
            japanese = self.japanese.recognize_pages(
                [images[i] for i in indices], cancelled
            )
            for i, result in zip(indices, japanese):
                if not result[1] or results[i][1]:
                    results[i] = result
            return results
