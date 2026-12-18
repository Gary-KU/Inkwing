"""Small CPU-only translation process. One UTF-8 JSON reply per input line."""

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import BinaryIO

_PAIRS = {"en_zh": re.compile("[A-Za-z]"), "zh_en": re.compile("[一-鿿]")}
# Protect line boundaries and common technical literals that MT tends to corrupt.
_LITERAL = re.compile(
    r"""(\r\n|[\r\n]|\b0[xX][\da-fA-F]+\b|https?://[^\s"'<>]+"""
    r"""|(?<!\w)(?:[A-Za-z]:[\\/]|(?:[.~]|\.\.)?/)[\w./\\+-]+"""
    r"""|\b[\w.-]+\.(?:c|cc|cpp|h|hpp|py|js|log|bin|json|xml|md|txt|dts|dtsi|so|exe|dll)\b)"""
)
_INPUT = 96
_OUTPUT = 256


def _segments(tokens: list[str]):
    """Prefer sentence boundaries, then clauses and word starts in long OCR lines."""
    start = 0
    while len(tokens) - start > _INPUT:
        end = start + _INPUT
        candidates = range(end, start + _INPUT // 3, -1)
        for marks in (tuple(".!?。！？"), tuple(",;:，；：")):
            cut = next((i for i in candidates if tokens[i - 1].endswith(marks)), None)
            if cut:
                end = cut
                break
        else:
            end = next((i for i in candidates if tokens[i].startswith("▁")), end)
        yield tokens[start:end]
        start = end
    if start < len(tokens):
        yield tokens[start:]


def _placeholders(text: str):
    return Counter(re.findall(r"%(?:\d+\$)?[sdiuf]|%\d+\b|\{\d+\}", text))


def _decode(tokens: list[str], source: list[str], pair: str) -> str:
    # These bilingual packages share a vocabulary but use a source-only encoder.
    value = "".join(tokens).replace("▁", " ").strip()
    if (
        not value
        or len(tokens) >= _OUTPUT
        or (len(source) >= 24 and len(tokens) < 3)
        or len(tokens) > max(18, len(source) * 5)
        or "<unk>" in value
        or _placeholders(value) - _placeholders("".join(source).replace("▁", " "))
        or re.search(r"[\x00-\x1f\ue000-\uf8ff\ufffd]", value)
        or re.search(r"(.{2,32})\1{4,}", value)
    ):
        raise ValueError
    if pair == "en_zh":
        value = re.sub(r" +(?=[。！？，；：])|(?<=[一-鿿。！？，；：]) +(?=[一-鿿])", "", value)
        value = re.sub(r"(?<=[一-鿿])\.$", "。", value)
        value = re.sub(r"(?<=[一-鿿]), *(?=[一-鿿])", "，", value)
        value = re.sub(r"(?<=[一-鿿])\(\s*[A-Z]\s*\)$", "", value)
    return value


class OfflineTranslator:
    def __init__(self, models: Path):
        self.models = models
        self._loaded = {}

    def _load(self, pair: str):
        if pair not in self._loaded:
            directory = self.models / pair
            metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
            if (metadata["from_code"], metadata["to_code"]) != tuple(pair.split("_")):
                raise ValueError
            import ctranslate2
            import sentencepiece

            tokenizer = sentencepiece.SentencePieceProcessor(
                model_file=str(directory / "sentencepiece.model")
            )
            model = ctranslate2.Translator(
                str(directory / "model"),
                device="cpu",
                compute_type="int8",
                inter_threads=1,
                intra_threads=3,
            )
            self._loaded[pair] = tokenizer, model
        return self._loaded[pair]

    def translate(self, pair: str, text: str) -> str:
        if pair not in _PAIRS or not isinstance(text, str) or not text.strip() or len(text) > 32768:
            raise ValueError
        tokenizer, model = self._load(pair)
        parts: list[str | int] = []
        batch = []
        for index, part in enumerate(_LITERAL.split(text)):
            if index % 2 or not _PAIRS[pair].search(part):
                parts.append(part)
                continue
            parts.append(part[: len(part) - len(part.lstrip())])
            phrase = part.strip()
            if pair == "zh_en" and phrase.endswith("。") and len(phrase) <= 18:
                # Short UI strings with a full-width stop can elicit unrelated
                # error templates in the OPUS zh-en model.
                phrase = phrase[:-1] + "."
            tokens = tokenizer.encode(phrase, out_type=str)
            if not tokens:
                raise ValueError
            for segment_index, segment in enumerate(_segments(tokens)):
                if segment_index and pair == "zh_en":
                    parts.append(" ")
                parts.append(len(batch))
                batch.append(segment)
            parts.append(part[len(part.rstrip()) :])
        if not batch:
            return text
        results = model.translate_batch(
            batch,
            beam_size=2,
            max_batch_size=8,
            max_input_length=_INPUT,
            max_decoding_length=_OUTPUT,
            replace_unknowns=True,
        )
        translations = [
            _decode(result.hypotheses[0], source, pair)
            for source, result in zip(batch, results, strict=True)
        ]
        return "".join(translations[p] if isinstance(p, int) else p for p in parts)


def serve(models: Path, source: BinaryIO, sink: BinaryIO) -> None:
    worker = OfflineTranslator(models)
    for line in source:
        try:
            request = json.loads(line.decode("utf-8"))
            value = worker.translate(request["pair"], request["text"])
            response = json.dumps({"text": value}, ensure_ascii=False).encode("utf-8")
        except Exception:
            response = b'{"error":"failed"}'
        sink.write(response + b"\n")
        sink.flush()


def main() -> None:
    models = Path(sys.executable).parent / "models"
    if not getattr(sys, "frozen", False) and len(sys.argv) == 2:
        models = Path(sys.argv[1])
    serve(models, sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    main()
