"""Local, in-memory code capture for Crow Overlay. No shared translation state."""

import atexit
import ctypes as ct
import os
import sys
import threading
from pathlib import Path
from statistics import median
from unicodedata import east_asian_width

from PIL import Image, ImageOps

_PADDING = 16
_Box = tuple[int, int, int, int]


# Loading both language models on every capture costs more than a short read.
# Keep one native engine per reader process, never a cache of screenshots/text.
_IDLE_SECONDS = 180
_lock = threading.Lock()
_engine = None
_exiting = False


def _folder() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "runtime"
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Crow Translate" / "bin"


class _Engine:
    """All calls, including expiry, must hold _lock."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.api = self.timer = None
        with os.add_dll_directory(str(folder)):
            lib = ct.CDLL(str(folder / "tesseract54.dll"))
        ptr, num, string = ct.c_void_p, ct.c_int, ct.c_char_p

        def bind(name, result, *args):
            fn = getattr(lib, "Tess" + name)
            fn.argtypes, fn.restype = args, result
            return fn

        self.create = bind("BaseAPICreate", ptr)
        self.delete = bind("BaseAPIDelete", None, ptr)
        self.init = bind("BaseAPIInit3", num, ptr, string, string)
        self.segment = bind("BaseAPISetPageSegMode", None, ptr, num)
        self.set_image = bind("BaseAPISetImage", None, ptr, string, num, num, num, num)
        self.get_tsv = bind("BaseAPIGetTsvText", ptr, ptr, num)
        self.free_text = bind("DeleteText", None, ptr)
        self.clear = bind("BaseAPIClear", None, ptr)
        self.clear_adaptive = bind("BaseAPIClearAdaptiveClassifier", None, ptr)

    def start(self):
        if self.api:
            return
        data = self.folder / "tessdata"
        languages = b"eng+chi_sim" if (data / "chi_sim.traineddata").is_file() else b"eng"
        self.api = self.create()
        if not self.api:
            raise RuntimeError("无法创建 OCR 实例，请改用粘贴。")
        if self.init(self.api, str(data).encode("utf-8"), languages):
            raise RuntimeError("请检查小乌鸦的 OCR 语言包，或改用粘贴。")
        self.segment(self.api, 6)  # One block, including indents and punctuation-only rows.

    def read(self, image: Image.Image) -> str:
        pixels = image.tobytes()
        try:
            self.set_image(self.api, pixels, image.width, image.height, 1, image.width)
            text = self.get_tsv(self.api, 0)
            if not text:
                raise RuntimeError("本地识别失败，请缩小选区或粘贴代码。")
            try:
                return ct.string_at(text).decode("utf-8", errors="replace")
            finally:
                self.free_text(text)
        finally:
            self.clear(self.api)
            self.clear_adaptive(self.api)

    def standby(self):
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(_IDLE_SECONDS, self.expire)
        self.timer.daemon = True
        self.timer.start()

    def expire(self):
        with _lock:
            # A timer that already fired can be waiting behind a new capture.
            if self.timer is threading.current_thread():
                self.close()

    def close(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if self.api:
            self.delete(self.api)
            self.api = None


@atexit.register
def _shutdown():
    global _exiting
    with _lock:
        _exiting = True
        if _engine:
            _engine.close()


def _read_tsv(image: Image.Image | None, folder: Path) -> str:
    global _engine
    with _lock:
        if _exiting:
            raise RuntimeError("代码解读正在关闭。")
        if _engine is None or _engine.folder != folder:
            if _engine:
                _engine.close()
            _engine = _Engine(folder)
        try:
            _engine.start()
            result = _engine.read(image) if image is not None else ""
            _engine.standby()
            return result
        except BaseException:
            # Retry a failed or partially initialized API from scratch next time.
            _engine.close()
            raise


def prewarm() -> bool:
    """Best effort, for a background worker. A later capture retries on failure."""
    try:
        _read_tsv(None, _folder())
        return True
    except (OSError, AttributeError, RuntimeError):
        return False


def _layout(tsv: str) -> tuple[str, dict[int, _Box]]:
    rows = {}
    pitches = []
    for line in tsv.splitlines():
        fields = line.split("\t", 11)
        if len(fields) != 12 or fields[0] != "5" or not fields[11].strip():
            continue
        x, y, width, height = map(int, fields[6:10])
        word = fields[11].strip()
        cells = sum(2 if east_asian_width(c) in ("W", "F") else 1 for c in word)
        if cells >= 3 and width:
            pitches.append(width / (cells - 0.2))
        rows.setdefault(tuple(fields[1:5]), []).append(
            (x + width / 2, y + height / 2, height, cells, word,
             (x, y, x + width, y + height))
        )
    if not rows:
        return "", {}

    # Estimate a monospace grid from word boxes, preserving relative indentation.
    pitch = max(1, median(pitches) if pitches else
                median(w[2] for row in rows.values() for w in row) * 0.75)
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
    folder = _folder()
    scale = min(1.75, 3600 / max(im.size))
    image = im.convert("L")
    if image.resize((1, 1)).getpixel((0, 0)) < 125:
        image = ImageOps.invert(image)
    size = tuple(max(1, round(n * scale)) for n in im.size)
    image = ImageOps.autocontrast(image).resize(size, Image.Resampling.LANCZOS)
    image = ImageOps.expand(image, _PADDING, 255)
    try:
        text, boxes = _layout(_read_tsv(image, folder))
    except (OSError, AttributeError) as exc:
        raise RuntimeError("未能加载小乌鸦的 Tesseract 运行库，请改用粘贴。") from exc

    # Account for independent rounding of both dimensions during resize.
    # Round outwards to preserve the full detected ink area.
    def edge(pixel: int, axis: int, upper: bool = False) -> int:
        src, dst = im.size[axis], size[axis]
        value = (pixel - _PADDING) * src
        return min(src, max(0, (value + (dst - 1 if upper else 0)) // dst))

    return text, {
        line: (edge(x, 0), edge(y, 1), edge(r, 0, True), edge(b, 1, True))
        for line, (x, y, r, b) in boxes.items()
    }
