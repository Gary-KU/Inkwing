"""Local, in-memory code capture with monospace layout reconstruction."""

from statistics import median
from unicodedata import east_asian_width

from PIL import Image, ImageOps

from crow_overlay_app.config.language import ui

from . import tesseract
from .tesseract import PADDING, Segmentation

_Box = tuple[int, int, int, int]


def prewarm() -> bool:
    """Best effort for a background worker. A later capture retries on failure."""
    try:
        tesseract.prepare()
        return True
    except (OSError, AttributeError, RuntimeError):
        return False


def _layout(tsv: str) -> tuple[str, dict[int, _Box]]:
    rows = {}
    pitches = []
    for token in tesseract.words(tsv):
        x, y, width, height = token.x, token.y, token.width, token.height
        word = token.text.strip()
        cells = sum(2 if east_asian_width(c) in ("W", "F") else 1 for c in word)
        if cells >= 3 and width:
            pitches.append(width / (cells - 0.2))
        rows.setdefault(token.line, []).append(
            (x + width / 2, y + height / 2, height, cells, word, (x, y, x + width, y + height))
        )
    if not rows:
        return "", {}

    # Estimate a monospace grid from word boxes, preserving relative indentation.
    fallback_pitch = median(w[2] for row in rows.values() for w in row) * 0.75
    pitch = max(1, median(pitches) if pitches else fallback_pitch)
    lines = sorted((median(w[1] for w in row), sorted(row)) for row in rows.values())
    left = min(row[0][0] / pitch - row[0][3] / 2 for _, row in lines)
    distances = sorted(b[0] - a[0] for a, b in zip(lines, lines[1:]))
    # Blank rows inflate vertical gaps. Estimate line height from shorter gaps.
    step = max(1, min(3 * pitch, distances[len(distances) // 4])) if distances else 1
    result = []
    boxes = {}
    previous = None
    for y, row in lines:
        if previous is not None:
            result.extend([""] * min(10, round((y - previous) / step) - 1))
        previous = y
        parts = []
        end = left
        for center, _, _, cells, word, _ in row:
            start = center / pitch - cells / 2
            parts.append(" " * min(160, round(start - end)))
            parts.append(word)
            end = start + cells
        result.append("".join(parts))
        xs, ys, rights, bottoms = zip(*(item[-1] for item in row))
        boxes[len(result)] = min(xs), min(ys), max(rights), max(bottoms)
    return "\n".join(result).translate(str.maketrans("“”‘’", "\"\"''")), boxes


def recognize(im: Image.Image) -> str:
    """Return editable OCR text. The caller should let the user review it."""
    return recognize_layout(im)[0]


def recognize_layout(im: Image.Image) -> tuple[str, dict[int, _Box]]:
    """Return text and one-based line boxes in source pixels, right/bottom exclusive.

    Blank lines contribute to line numbers but have no box.
    """
    if min(im.size) < 3:
        return "", {}
    scale = min(1.75, 3600 / max(im.size))
    image = im.convert("L")
    if image.resize((1, 1)).getpixel((0, 0)) < 125:
        image = ImageOps.invert(image)
    size = tuple(max(1, round(n * scale)) for n in im.size)
    image = ImageOps.autocontrast(image).resize(size, Image.Resampling.LANCZOS)
    image = ImageOps.expand(image, PADDING, 255)
    try:
        tsv = tesseract.recognize_tsv(image, Segmentation.BLOCK)
    except (OSError, AttributeError) as exc:
        raise RuntimeError(ui("未能加载墨翎的 Tesseract 运行库，请改用粘贴。")) from exc
    if tsv is None:
        raise RuntimeError(ui("本地识别失败，请缩小选区或粘贴代码。"))
    text, boxes = _layout(tsv)

    # Account for independent rounding of both dimensions during resize.
    # Round outwards to preserve the full detected ink area.
    def edge(pixel: int, axis: int, upper: bool = False) -> int:
        src, dst = im.size[axis], size[axis]
        value = (pixel - PADDING) * src
        return min(src, max(0, (value + (dst - 1 if upper else 0)) // dst))

    return text, {
        line: (edge(x, 0), edge(y, 1), edge(r, 0, True), edge(b, 1, True))
        for line, (x, y, r, b) in boxes.items()
    }
