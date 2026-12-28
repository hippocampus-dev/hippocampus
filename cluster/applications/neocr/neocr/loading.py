import os
import re

import torch
import yaml

import neocr.model
import neocr.recognizer
import neocr.recognizer.fallback
import neocr.recognizer.figures
import neocr.recognizer.kana
import neocr.recognizer.lightonocr
import neocr.recognizer.paddleocr_vl
import neocr.recognizer.stockmark_ocr


def load_recognizer(
    configuration_file: str, name: str, model_directory: str, device: str
) -> neocr.recognizer.Recognizer:
    with open(configuration_file) as f:
        configuration = neocr.model.Configuration.model_validate(yaml.safe_load(f))
    directory = os.path.expanduser(model_directory)
    for c in configuration.recognizers:
        if c.name != name:
            continue
        match c:
            case neocr.model.LightonocrConfiguration():
                recognizer = neocr.recognizer.lightonocr.LightonocrRecognizer(
                    path=os.path.join(directory, c.model),
                    longest_edge=c.longest_edge,
                    max_new_tokens=c.max_new_tokens,
                    temperature=c.temperature,
                    top_p=c.top_p,
                    gpu_memory_utilization=c.gpu_memory_utilization,
                    engine=c.vllm,
                    dtype=getattr(torch, c.dtype),
                )
            case neocr.model.PaddleocrVlConfiguration():
                recognizer = neocr.recognizer.paddleocr_vl.PaddleocrVlRecognizer(
                    layout_path=os.path.join(directory, c.layout_model),
                    path=os.path.join(directory, c.model),
                    threshold=c.threshold,
                    max_new_tokens=c.max_new_tokens,
                    gpu_memory_utilization=c.gpu_memory_utilization,
                    engine=c.vllm,
                    dtype=getattr(torch, c.dtype),
                    device=device,
                )
            case neocr.model.StockmarkOcrConfiguration():
                recognizer = neocr.recognizer.stockmark_ocr.StockmarkOcrRecognizer(
                    path=os.path.join(directory, c.model),
                    max_new_tokens=c.max_new_tokens,
                    gpu_memory_utilization=c.gpu_memory_utilization,
                    engine=c.vllm,
                    dtype=getattr(torch, c.dtype),
                )
            case neocr.model.FallbackConfiguration():
                recognizer = neocr.recognizer.fallback.FallbackRecognizer(
                    [
                        load_recognizer(
                            configuration_file, entry, model_directory, device
                        )
                        for entry in c.recognizers
                    ]
                )
            case neocr.model.KanaConfiguration():
                recognizer = neocr.recognizer.kana.KanaRecognizer(
                    load_recognizer(
                        configuration_file, c.recognizer, model_directory, device
                    ),
                    load_recognizer(
                        configuration_file, c.japanese, model_directory, device
                    ),
                    re.compile(c.pattern),
                    c.kanji_share,
                )
            case neocr.model.FiguresConfiguration():
                recognizer = neocr.recognizer.figures.FiguresRecognizer(
                    load_recognizer(
                        configuration_file, c.recognizer, model_directory, device
                    ),
                    load_recognizer(
                        configuration_file, c.figures, model_directory, device
                    ),
                    set(c.categories),
                )
        recognizer.name = c.name
        return recognizer
    raise ValueError(f"recognizer {name} is not in {configuration_file}")
