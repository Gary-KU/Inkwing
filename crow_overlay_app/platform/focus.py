"""Session controls for the translation HUD. Windows only."""

import ctypes as ct
import threading
import time
from ctypes import wintypes as wt

from crow_overlay_app.config import settings
from crow_overlay_app.platform import win32

LOCK = settings.LOCK_SCROLL
IMMERSIVE = settings.IMMERSIVE


def preference(name: str) -> bool:
    return settings.read_flag(name)


def save(name: str, enabled: bool) -> None:
    settings.write_flag(name, enabled)


_CALLBACK = ct.WINFUNCTYPE(ct.c_ssize_t, ct.c_int, wt.WPARAM, wt.LPARAM)
_WHEELS = (0x020A, 0x020E)  # WM_MOUSEWHEEL and WM_MOUSEHWHEEL


_window_at = win32.window_from_point
_root = win32.user_api("GetAncestor", wt.HWND, wt.HWND, wt.UINT)
_get_module = win32.kernel_api("GetModuleHandleW", wt.HMODULE, wt.LPCWSTR)
_hook = win32.user_api("SetWindowsHookExW", wt.HANDLE, ct.c_int, _CALLBACK, wt.HMODULE, wt.DWORD)
_unhook = win32.user_api("UnhookWindowsHookEx", wt.BOOL, wt.HANDLE)
_next = win32.user_api("CallNextHookEx", ct.c_ssize_t, wt.HANDLE, ct.c_int, wt.WPARAM, wt.LPARAM)
_get = win32.user_api("GetMessageW", ct.c_int, ct.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT)
_post = win32.user_api("PostThreadMessageW", wt.BOOL, wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)
_peek = win32.user_api(
    "PeekMessageW", wt.BOOL, ct.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT
)


def window_at(point) -> int | None:
    return _root(
        _window_at(point), win32.GA_ROOT
    )  # GA_ROOT includes the application's child controls.


class WheelLock:
    """Filter wheel input for just the selected top-level window.

    Install only while enabled in a selection. Windows delivers the callback
    to the installing thread, so it can keep pumping while Tk paints a frame.
    No Tk calls, I/O or event history on that thread.
    """

    def __init__(self):
        self.source = None
        self.thread = None
        self.active = False

    def select(self, rect: win32.Rect) -> None:
        self.close()
        x, y, r, b = rect
        self.source = window_at(wt.POINT((x + r) // 2, (y + b) // 2))

    def enable(self, enabled: bool) -> bool:
        if not enabled:
            # Pass through immediately, even before the worker receives WM_QUIT.
            self.active = False
            thread, self.thread = self.thread, None
            if thread and thread.is_alive():
                _post(thread.native_id, win32.WM_QUIT, 0, 0)
                thread.join(0.1)
            return True
        if self.active or not self.source:
            return self.active
        ready = threading.Event()
        self.thread = threading.Thread(target=self._pump, args=(ready,), daemon=True)
        self.thread.start()
        if not ready.wait(0.35):
            self.enable(False)
        return self.active

    def close(self) -> None:
        self.enable(False)
        self.source = None

    def _pump(self, ready):
        thread = threading.current_thread()
        msg = wt.MSG()
        _peek(ct.byref(msg), None, 0, 0, 0)  # Ensure the thread has a message queue.

        @_CALLBACK
        def filter_wheel(code, message, data):
            if code == 0 and message in _WHEELS and self.active and self.thread is thread:
                try:
                    # The first field of MSLLHOOKSTRUCT is POINT, in desktop coordinates.
                    if window_at(wt.POINT.from_address(data)) == self.source:
                        return 1
                except (ValueError, OSError):
                    pass
            return _next(None, code, message, data)

        handle = _hook(win32.WH_MOUSE_LL, filter_wheel, _get_module(None), 0)  # WH_MOUSE_LL
        try:
            if self.thread is thread:
                self.active = bool(handle)
            ready.set()
            while handle and self.thread is thread and _get(ct.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            if handle:
                _unhook(handle)
            if self.thread is thread:
                self.active = False


class Fade:
    """One interruptible Tk opacity animation per window."""

    def __init__(self, window):
        self.window = window
        self.alpha = self.target = 1.0
        self.job = None

    def set(self, target: float, duration: float = 0) -> None:
        if duration and target == self.target:
            return
        if self.job is not None:
            self.window.after_cancel(self.job)
            self.job = None
        self.target = target
        initial = self.alpha
        start = time.monotonic()

        def step():
            self.job = None
            t = min(1.0, (time.monotonic() - start) / duration) if duration else 1.0
            self.alpha = target if t == 1 else initial + (target - initial) * t * t * (3 - 2 * t)
            self.window.attributes("-alpha", self.alpha)
            if t < 1:
                self.job = self.window.after(15, step)

        step()


def near(box: win32.Rect, x: int, y: int, margin: int = 20) -> bool:
    left, top, right, bottom = box
    return left - margin <= x < right + margin and top - margin <= y < bottom + margin


class AutoHide:
    """A still pointer left at the end of a selection shouldn't pin the bar."""

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self.point = None
        self.until = time.monotonic() + 1.5

    def visible(
        self, region: win32.Rect, bar: win32.Rect, x: int, y: int, hold: bool = False
    ) -> bool:
        now = time.monotonic()
        if hold or near(bar, x, y, 10):
            self.until = now + 0.7
        elif near(region, x, y) and self.point != (x, y):
            self.until = max(self.until, now + 1.0)
        self.point = (x, y)
        return now < self.until
