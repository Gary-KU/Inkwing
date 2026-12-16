"""Filter wheel and inline mouse input on the Win32 hook thread, without Tk."""

import ctypes as ct
import threading
import time
from ctypes import wintypes as wt

from crow_overlay_app.platform import win32

_CALLBACK = ct.WINFUNCTYPE(ct.c_ssize_t, ct.c_int, wt.WPARAM, wt.LPARAM)
_WHEELS = (0x020A, 0x020E)  # WM_MOUSEWHEEL and WM_MOUSEHWHEEL
_LEFT_DOWN, _LEFT_UP = 0x0201, 0x0202
_double_time = win32.user_api("GetDoubleClickTime", wt.UINT)
_metric = win32.user_api("GetSystemMetrics", ct.c_int, ct.c_int)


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


class InlineClick:
    """A pair of completed clicks in one displayed replacement, including its clear gaps."""

    def __init__(self, box: win32.Rect, source: int, overlay: int, events):
        self.box, self.source, self.overlay = box, source, overlay
        self.events = events
        self.interval = _double_time() / 1000
        self.dx = max(1, _metric(36) // 2)  # SM_CXDOUBLECLK
        self.dy = max(1, _metric(37) // 2)  # SM_CYDOUBLECLK
        self.down = self.first = None

    def _inside(self, x: int, y: int) -> bool:
        """Clicks belong to the exact half-open capture, without a hover margin."""
        left, top, right, bottom = self.box
        return left <= x < right and top <= y < bottom

    def _near(self, click, x, y):
        return abs(x - click[0]) <= self.dx and abs(y - click[1]) <= self.dy

    def button(self, message, point):
        x, y = point.x, point.y
        if message == _LEFT_DOWN:
            if not self._inside(x, y) or window_at(point) not in (self.source, self.overlay):
                self.first = self.down = None
                return False
            self.down = x, y, time.monotonic()
            return True
        click, self.down = self.down, None
        if not click:
            return False
        # Consume the matching release, even when the pointer left the crop.
        if not self._near(click, x, y) or not self._inside(x, y):
            self.first = None
        elif (
            self.first
            and self._near(self.first, *click[:2])
            and click[2] - self.first[2] <= self.interval
        ):
            self.first = None
            self.events.put(self)
        else:
            self.first = click
        return True


class WheelLock:
    """Share the selection's mouse filter between scrolling and inline clicks.

    No Tk calls on the Windows message thread. Only the current replacement
    can enqueue a close request, and wheel locking remains independently optional.
    """

    def __init__(self):
        self.source = None
        self.thread = None
        self.active = False
        self._wheel = False
        self.gesture: InlineClick | None = None

    def select(self, rect: win32.Rect) -> None:
        self.close()
        x, y, r, b = rect
        self.source = window_at(wt.POINT((x + r) // 2, (y + b) // 2))

    def enable(self, enabled: bool) -> bool:
        self._wheel = enabled
        return self._sync()

    def watch(self, box=None, overlay=None, events=None) -> bool:
        if box is None:
            if self.gesture is None:
                return True
            self.gesture = None
            return self._sync()
        if not self.source:
            return False
        self.gesture = InlineClick(box, self.source, overlay, events)
        if self._sync():
            return True
        self.gesture = None
        return False

    def _sync(self) -> bool:
        if not self._wheel and not self.gesture:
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
            self.gesture = None
            self.enable(False)
        return self.active

    def close(self) -> None:
        self.gesture = None
        self.enable(False)
        self.source = None

    def _pump(self, ready):
        thread = threading.current_thread()
        msg = wt.MSG()
        _peek(ct.byref(msg), None, 0, 0, 0)  # Ensure the thread has a message queue.

        @_CALLBACK
        def filter_input(code, message, data):
            if code == 0 and self.active and self.thread is thread:
                try:
                    # The first field of MSLLHOOKSTRUCT is POINT, in desktop coordinates.
                    if self._wheel and message in _WHEELS:
                        if window_at(wt.POINT.from_address(data)) == self.source:
                            return 1
                    gesture = self.gesture
                    if gesture and message in (_LEFT_DOWN, _LEFT_UP):
                        if gesture.button(message, wt.POINT.from_address(data)):
                            return 1
                except (ValueError, OSError):
                    pass
            return _next(None, code, message, data)

        handle = _hook(win32.WH_MOUSE_LL, filter_input, _get_module(None), 0)  # WH_MOUSE_LL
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
