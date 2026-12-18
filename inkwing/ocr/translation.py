"""Screenshot OCR with adaptive sizing and a low-confidence retry."""

import re
from itertools import pairwise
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
# A capital I and a lowercase l can have identical pixels. Only disambiguate
# well-defined technology compounds, leaving names, chemical symbols and IDs alone.
_AI_COMPOUND = re.compile(
    r"(?<![\w./-])Al(?=[-‐‑](?i:assisted|augmented|driven|enabled|enhanced|first|"
    r"generated|native|powered|ready)\b)"
)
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
    pitches = [b[0] - a[0] for a, b in pairwise(bands)]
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


def _mask_decoration(
    source: Image.Image, gray: Image.Image, ink: Image.Image, top: int, bottom: int
) -> None:
    """Mask only the OCR copy. Keep the original pixels and all line coordinates."""
    height = bottom - top
    if height > 96:
        return
    band = ink.crop((0, top, ink.width, bottom))
    columns = bytes(band.getprojection()[0])
    left = columns.index(1)
    right = columns.find(0, left)
    if right == -1:
        right = ink.width
    following = columns.find(1, right)
    if following == -1:
        # A clipped button or rule at the edge can produce a spurious last word.
        if (
            (top == 0 or bottom == gray.height)
            and right - left > 8 * height
            and band.histogram()[255] >= 0.9 * (right - left) * height
        ):
            gray.paste(255, (0, top, gray.width, bottom))
        return
    if (
        height < 9
        or not 0.75 * height <= right - left <= 1.25 * height
        or following - right < 0.25 * height
        or columns.rindex(1) - following < 3 * height
    ):
        return
    # Require an isolated square with both saturated and neutral detail.
    # Tile averages suppress the coloured subpixel fringes of ClearType text.
    icon = source.crop((left, top, right, bottom)).convert("RGB")
    mean = icon.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    if max(mean) - min(mean) < 18:
        return
    tiles = [rgb for _, rgb in icon.resize((3, 3), Image.Resampling.BOX).getcolors()]
    if any(max(c) - min(c) >= 65 for c in tiles) and any(
        max(c) < 190 and max(c) - min(c) < 40 for c in tiles
    ):
        gray.paste(
            255,
            (
                max(0, left - 2),
                max(0, top - 1),
                min(following - 1, right + 2),
                min(gray.height, bottom + 1),
            ),
        )


def _prepare_layout(
    gray: Image.Image, source: Image.Image
) -> tuple[float, Segmentation, list[_PrintedLine]]:
    """Choose scale from the original bands before suppressing isolated decoration."""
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
    dense = _dense_column(ink, bands) if scale >= 3.0 else []
    if not dense and source.mode in ("RGB", "RGBA"):
        for top, bottom in bands:
            _mask_decoration(source, gray, ink, top, bottom)
    return scale, mode, dense


# Bilingual OCR often reads an uppercase I as a pipe. Require both a clause
# boundary and a finite verb. Leave field separators and command pipelines alone.
_PRONOUN = re.compile(
    r"(^|[.?!] +|, +(?:so|but|and) +)\| +"
    r"(?=(?:am|was|will|would|have|had|did|do|ran|used|kept|found|tried|tested|"
    r"compared|froze|made|think|want|need|wrote|built|saw|started|chose|got|can|could)(?: [a-zA-Z0-9]|$))"
)


def _prose(text: str) -> str:
    if "|" in text and not re.search(r"[^\s]\s*\|\s*\d|[{};=\\<>]|(?:\||^)\s*\w+\s*\|", text):
        text = _PRONOUN.sub(r"\1I ", text)
    return re.sub(r"^。 +(?=[A-Z][a-z]+ )", "• ", text)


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
        result.append((rect, _prose(_AI_COMPOUND.sub("AI", text))))
    return result, sum(scores) / len(scores) if result else 0.0


def read(im: Image.Image) -> list[_Line]:
    """Return ordered translation lines with source-pixel bounds."""
    if min(im.size) == 0:
        return []
    gray = im.convert("L")
    if gray.resize((1, 1)).getpixel((0, 0)) < 128:
        gray = ImageOps.invert(gray)
    gray = ImageOps.autocontrast(gray)
    scale, mode, expected = _prepare_layout(gray, im)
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
