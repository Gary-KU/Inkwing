"""Lazy process-local Tesseract runtime shared by both OCR pipelines."""

import atexit
import ctypes as ct
import os
import sys
import threading
import time
from collections.abc import Iterator
from enum import IntEnum
from pathlib import Path
from typing import NamedTuple

from PIL import Image

from crow_overlay_app.config.language import ui
from crow_overlay_app.paths import ROOT

DLL_NAME = "tesseract54.dll"
IDLE_SECONDS = 180
PADDING = 16


class Segmentation(IntEnum):
    """Page segmentation modes used by the two recognizers."""

    AUTO = 3
    BLOCK = 6
    LINE = 7
    SPARSE = 11


class Word(NamedTuple):
    """One TSV word in resized image coordinates, including the padding."""

    line: tuple[str, ...]
    x: int
    y: int
    width: int
    height: int
    confidence: float
    text: str


def words(tsv: str) -> Iterator[Word]:
    """Keep punctuation and low scores until the caller applies its own policy."""
    for row in tsv.splitlines():
        fields = row.split("\t", 11)
        if len(fields) == 12 and fields[0] == "5" and fields[11].strip():
            x, y, width, height = map(int, fields[6:10])
            yield Word(tuple(fields[1:5]), x, y, width, height, float(fields[10]), fields[11])


def runtime_directory() -> Path:
    """Never search the working directory or PATH for a native library."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "runtime"
    if (ROOT / DLL_NAME).is_file():
        return ROOT
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Crow Translate" / "bin"


class _Native:
    """Bind one DLL, with at most one live API instance under the runtime lock."""

    def __init__(self, folder: Path) -> None:
        self.data = folder / "tessdata"
        self.api = None
        os.environ.setdefault("OMP_THREAD_LIMIT", "2")
        with os.add_dll_directory(str(folder)):
            self.library = ct.CDLL(str(folder / DLL_NAME))

        def bind(name, result, *args):
            function = getattr(self.library, "Tess" + name)
            function.argtypes, function.restype = args, result
            return function

        ptr, num, string = ct.c_void_p, ct.c_int, ct.c_char_p
        self.create = bind("BaseAPICreate", ptr)
        self.delete = bind("BaseAPIDelete", None, ptr)
        self.init = bind("BaseAPIInit3", num, ptr, string, string)
        self.segment = bind("BaseAPISetPageSegMode", None, ptr, num)
        self.set_image = bind("BaseAPISetImage", None, ptr, string, num, num, num, num)
        self.get_tsv = bind("BaseAPIGetTsvText", ptr, ptr, num)
        self.free_text = bind("DeleteText", None, ptr)
        self.clear = bind("BaseAPIClear", None, ptr)
        self.clear_adaptive = bind("BaseAPIClearAdaptiveClassifier", None, ptr)

    def start(self) -> None:
        if self.api:
            return
        languages = b"eng+chi_sim" if (self.data / "chi_sim.traineddata").is_file() else b"eng"
        self.api = self.create()
        if not self.api:
            raise RuntimeError(ui("无法创建 OCR 实例。"))
        if self.init(self.api, str(self.data).encode("utf-8"), languages):
            raise RuntimeError(ui("请检查墨翎的 OCR 语言包。"))

    def read(self, image: Image.Image, mode: Segmentation) -> str | None:
        if image.mode != "L" or min(image.size) < 1:
            raise ValueError(ui("OCR 需要非空灰度图。"))
        pixels = image.tobytes()
        try:
            # Never carry a previous caller's segmentation or adaptation forward.
            self.segment(self.api, int(mode))
            self.set_image(self.api, pixels, image.width, image.height, 1, image.width)
            text = self.get_tsv(self.api, 0)
            if not text:
                return None
            try:
                return ct.string_at(text).decode("utf-8", errors="replace")
            finally:
                self.free_text(text)
        finally:
            self.clear(self.api)
            self.clear_adaptive(self.api)

    def close(self) -> None:
        if self.api:
            self.delete(self.api)
            self.api = None


class _Runtime:
    """Serialize prewarm, recognition and cleanup without retaining any frames."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._native: _Native | None = None
        self._timer: threading.Timer | None = None
        self._deadline = 0.0
        self._closed = False

    def _arm(self, delay: float) -> None:
        self._timer = threading.Timer(delay, self._expire)
        self._timer.daemon = True
        self._timer.start()

    def _release(self) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if self._native:
            self._native.close()

    def _expire(self) -> None:
        with self._lock:
            if self._timer is not threading.current_thread():
                return
            remaining = self._deadline - time.monotonic()
            if remaining > 0:
                self._arm(remaining)
            else:
                self._release()

    def run(self, image: Image.Image | None, mode: Segmentation) -> str | None:
        with self._lock:
            if self._closed:
                raise RuntimeError(ui("OCR 已关闭。"))
            if self._native is None:
                self._native = _Native(runtime_directory())
                atexit.register(self.shutdown)
            try:
                self._native.start()
                result = self._native.read(image, mode) if image is not None else ""
                if result is None:
                    self._release()
                else:
                    # Live translation can run many times per minute. Renew a
                    # deadline, not a timer thread, for each incoming frame.
                    self._deadline = time.monotonic() + IDLE_SECONDS
                    if self._timer is None:
                        self._arm(IDLE_SECONDS)
                return result
            except BaseException:
                self._release()
                raise

    def shutdown(self) -> None:
        """Release the OCR handle once all active reads have returned."""
        with self._lock:
            self._closed = True
            self._release()


_runtime = _Runtime()


def prepare() -> None:
    """Load the language models on demand, including after idle expiry."""
    _runtime.run(None, Segmentation.BLOCK)


def recognize_tsv(image: Image.Image, mode: Segmentation) -> str | None:
    """Recognize a grayscale frame. A null result can trigger a layout retry."""
    return _runtime.run(image, mode)


def shutdown() -> None:
    """Permanently stop the process-local engine during application exit."""
    _runtime.shutdown()
