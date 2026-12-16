"""Screenshot OCR with adaptive sizing and a low-confidence retry."""

import re

from PIL import Image, ImageOps

from . import tesseract
from .tesseract import PADDING, Segmentation, prepare

__all__ = ["prepare", "read"]

_MAX_SIDE = 3200
_MIN_WORD_SCORE = 22
_RETRY_SCORE = 74
_Line = tuple[tuple[int, int, int, int], str]


def _settings(gray: Image.Image) -> tuple[float, Segmentation]:
    """Distinguish a short single line from several small lines in one crop."""
    width, height = gray.size
    rows = gray.point(lambda value: 255 if value < 155 else 0).getprojection()[1]
    bands = []
    start = None
    for index, inked in enumerate(rows + [0]):
        if inked and start is None:
            start = index
        elif not inked and start is not None:
            if index - start >= 4:
                bands.append(index - start)
            start = None

    scale = 3.6 if bands and max(bands) <= 13 else 2.4
    if len(bands) == 1 and height < 120 and width > height:
        mode = Segmentation.LINE
    elif height > 180 and len(bands) > 3:
        mode = Segmentation.AUTO
    else:
        mode = Segmentation.BLOCK
    return min(scale, _MAX_SIDE / max(gray.size)), mode


def _attempt(gray: Image.Image, scale: float, mode: Segmentation) -> tuple[list[_Line], float]:
    size = tuple(max(1, round(side * scale)) for side in gray.size)
    image = gray.resize(size, Image.Resampling.LANCZOS)
    image = ImageOps.expand(image, PADDING, 255)
    tsv = tesseract.recognize_tsv(image, mode)
    groups = {}
    scores = []
    for word in tesseract.words(tsv or ""):
        if word.confidence < _MIN_WORD_SCORE:
            continue
        groups.setdefault(word.line, []).append(word)
        scores.append(word.confidence)

    result = []
    for row in groups.values():
        text = re.sub(r"(?<=[一-鿿]) +(?=[一-鿿])", "", " ".join(w.text for w in row))
        if not any(char.isalnum() for char in text):
            continue
        bounds = (
            min(w.x for w in row),
            min(w.y for w in row),
            max(w.x + w.width for w in row),
            max(w.y + w.height for w in row),
        )
        rect = tuple(round((edge - PADDING) / scale) for edge in bounds)
        result.append((rect, text))
    return result, sum(scores) / len(scores) if result else 0.0


def read(im: Image.Image) -> list[_Line]:
    """Return ordered translation lines with source-pixel bounds."""
    if min(im.size) == 0:
        return []
    gray = im.convert("L")
    if gray.resize((1, 1)).getpixel((0, 0)) < 128:
        gray = ImageOps.invert(gray)
    gray = ImageOps.autocontrast(gray)
    scale, mode = _settings(gray)
    best, confidence = _attempt(gray, scale, mode)
    if not best or confidence < _RETRY_SCORE:
        other_scale = min(_MAX_SIDE / max(gray.size), 2.4 if scale > 3 else 3.4)
        other_mode = Segmentation.SPARSE if mode == Segmentation.BLOCK else Segmentation.BLOCK
        alternate, score = _attempt(gray, other_scale, other_mode)
        if score > confidence:
            return alternate
    return best
