"""Screenshot OCR with adaptive sizing and a low-confidence retry."""

import re
from typing import NamedTuple

from PIL import Image, ImageOps

from . import tesseract
from .tesseract import PADDING, Segmentation, prepare

__all__ = ["prepare", "read"]

_MAX_SIDE = 3200
_MIN_WORD_SCORE = 22
_RETRY_SCORE = 74
_DENSE_SCORE = 90
_DENSE_SCALE = 2.4
_Box = tuple[int, int, int, int]
_Line = tuple[_Box, str]


class _PrintedLine(NamedTuple):
    bounds: _Box
    min_words: int


def _dense_column(ink: Image.Image, bands: list[tuple[int, int]]) -> list[_PrintedLine]:
    """Require long aligned lines, regular leading and separate words throughout."""
    if len(bands) < 6 or ink.width < 240:
        return []
    heights = [end - start for start, end in bands]
    if min(heights) < 8 or max(heights) - min(heights) > 3:
        return []
    pitches = [b[0] - a[0] for a, b in zip(bands, bands[1:])]
    if max(pitches) - min(pitches) > 3 or max(pitches) > 2.2 * max(heights):
        return []

    lines = []
    widths = []
    for top, bottom in bands:
        row = ink.crop((0, top, ink.width, bottom))
        left, _, right, _ = row.getbbox()
        if right - left < 180 or (lines and abs(left - lines[0].bounds[0]) > 8):
            return []
        # Wide gutters suggest columns, while few word spaces can indicate CJK.
        columns = bytes(row.getprojection()[0][left:right])
        gaps = re.findall(rb"\x00{3,}", columns)
        if len(gaps) < 3 or any(len(gap) >= 8 for gap in gaps):
            return []
        lines.append(_PrintedLine((left, top, right, bottom), len(gaps) + 1))
        widths.append(right - left)
    return lines if min(widths[:-1]) >= 0.75 * max(widths) else []


def _complete(lines: list[_Line], expected: list[_PrintedLine]) -> bool:
    """Reject missing, split, clipped, reordered or mixed-script lines."""
    if len(lines) != len(expected):
        return False
    for ((x, y, right, bottom), text), printed in zip(lines, expected):
        left, top, end, base = printed.bounds
        if abs(x - left) > 5 or abs(right - end) > 5 or not top <= (y + bottom) / 2 < base:
            return False
        if len(text.split()) < printed.min_words or re.search(r"[一-鿿]", text):
            return False
    return True


def _settings(gray: Image.Image) -> tuple[float, Segmentation, list[_PrintedLine]]:
    """Distinguish a short single line from several small lines in one crop."""
    width, height = gray.size
    ink = gray.point(lambda value: 255 if value < 155 else 0)
    rows = ink.getprojection()[1]
    bands = []
    start = None
    for index, inked in enumerate(rows + [0]):
        if inked and start is None:
            start = index
        elif not inked and start is not None:
            if index - start >= 4:
                bands.append((start, index))
            start = None

    scale = 3.6 if bands and max(end - start for start, end in bands) <= 13 else 2.4
    scale = min(scale, _MAX_SIDE / max(gray.size))
    if len(bands) == 1 and height < 120 and width > height:
        mode = Segmentation.LINE
    elif height > 180 and len(bands) > 3:
        mode = Segmentation.AUTO
    else:
        mode = Segmentation.BLOCK
    return scale, mode, _dense_column(ink, bands) if scale >= 3.0 else []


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
    scale, mode, expected = _settings(gray)
    if expected:
        fast, score = _attempt(gray, _DENSE_SCALE, mode)
        if score >= _DENSE_SCORE and _complete(fast, expected):
            return fast
        # A partial high-confidence page must never outrank the original pass.
    best, confidence = _attempt(gray, scale, mode)
    if not best or confidence < _RETRY_SCORE:
        other_scale = min(_MAX_SIDE / max(gray.size), 2.4 if scale > 3 else 3.4)
        other_mode = Segmentation.SPARSE if mode == Segmentation.BLOCK else Segmentation.BLOCK
        alternate, score = _attempt(gray, other_scale, other_mode)
        if score > confidence:
            return alternate
    return best
