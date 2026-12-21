"""Route selection, wheel and inline input on one Win32 hook thread, without Tk."""

import ctypes as ct
from dataclasses import dataclass
import threading
import time
from ctypes import wintypes as wt

from inkwing.platform import win32

_CALLBACK = ct.WINFUNCTYPE(ct.c_ssize_t, ct.c_int, wt.WPARAM, wt.LPARAM)
_WHEELS = (0x020A, 0x020E)  # WM_MOUSEWHEEL and WM_MOUSEHWHEEL
_LEFT_DOWN, _LEFT_UP = 0x0201, 0x0202
_RIGHT_DOWN, _RIGHT_UP = 0x0204, 0x0205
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


def _inside(box: win32.Rect, x: int, y: int) -> bool:
    """Clicks belong to the exact half-open capture, without a hover margin."""
    left, top, right, bottom = box
    return left <= x < right and top <= y < bottom


class SelectionDismiss:
    """One close request per selection and scroll mode, identified by object identity."""

    def __init__(self, box: win32.Rect, source: int, events, *, dismiss_scroll: bool):
        self.box, self.source, self.events = box, source, events
        self.dismiss_scroll = dismiss_scroll
        self.keep_scroll = False
        self._queued = False
        self.scrolled = False

    def notify(self) -> None:
        if not self._queued:
            self._queued = True
            self.events.put(self)


@dataclass(frozen=True, slots=True)
class SelectionAdjust:
    owner: SelectionDismiss


@dataclass(frozen=True, slots=True)
class SelectionScrolled:
    owner: SelectionDismiss


class InlineClick:
    """A pair of completed clicks in one displayed replacement, including its clear gaps."""

    def __init__(self, box: win32.Rect, source: int, overlay: int, events):
        self.box, self.source, self.overlay = box, source, overlay
        self.events = events
        self.interval = _double_time() / 1000
        self.dx = max(1, _metric(36) // 2)  # SM_CXDOUBLECLK
        self.dy = max(1, _metric(37) // 2)  # SM_CYDOUBLECLK
        self.down = self.first = None

    def _near(self, click, x, y):
        return abs(x - click[0]) <= self.dx and abs(y - click[1]) <= self.dy

    def button(self, message, point):
        x, y = point.x, point.y
        if message == _LEFT_DOWN:
            if not _inside(self.box, x, y) or window_at(point) not in (self.source, self.overlay):
                self.first = self.down = None
                return False
            self.down = x, y, time.monotonic()
            return True
        click, self.down = self.down, None
        if not click:
            return False
        # Consume the matching release, even when the pointer left the crop.
        if not self._near(click, x, y) or not _inside(self.box, x, y):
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
    """Share one filter between scroll locking, selection dismissal and inline clicks."""

    def __init__(self):
        self.source = None
        self.thread = None
        self.active = False
        self._wheel = False
        self.gesture: InlineClick | None = None
        self.selection: SelectionDismiss | None = None
        self._panel: tuple[int, win32.Rect] | None = None

    @property
    def locked(self) -> bool:
        return self.active and self._wheel

    def panel(self, hwnd: int, bounds: win32.Rect | None) -> None:
        """Publish the visible translation only, never the toolbar or its menus."""
        self._panel = (hwnd, bounds) if bounds else None

    def _target(self, point: wt.POINT, selection: SelectionDismiss | None = None) -> bool:
        panel, gesture = self._panel, self.gesture
        over_panel = panel and _inside(panel[1], point.x, point.y)
        if selection and not (over_panel or _inside(selection.box, point.x, point.y)):
            return False
        try:
            target = window_at(point)
        except OSError:
            return False
        # Depending on Windows hit-testing a transparent glyph can resolve to
        # either the underlying application or our own click-through window.
        return bool(target and (
            target == self.source or (over_panel and target == panel[0])
            or (gesture and target == gesture.overlay and _inside(gesture.box, point.x, point.y))
        ))

    def select(self, rect: win32.Rect) -> None:
        self.close()
        x, y, r, b = rect
        self.source = window_at(wt.POINT((x + r) // 2, (y + b) // 2))

    def enable(self, enabled: bool) -> bool:
        self._wheel = enabled
        return self._sync()

    def watch_selection(
        self, box: win32.Rect | None = None, events=None, *,
        dismiss_scroll: bool = False, lock_scroll: bool | None = None, keep_scroll: bool = False,
        preserve: bool = False,
    ) -> bool:
        """Register right-click and optionally unlocked scrolling. No box clears only these."""
        if box is None:
            if self.selection is None:
                return True
            self.selection = None
            return self._sync()
        if not self.source or events is None:
            return False
        if lock_scroll is not None:
            self._wheel = lock_scroll
        owner = self.selection
        if (
            not preserve or owner is None or owner.box != box
            or owner.source != self.source or owner.events is not events
        ):
            owner = self.selection = SelectionDismiss(box, self.source, events, dismiss_scroll=dismiss_scroll)
        owner.dismiss_scroll = dismiss_scroll
        owner.keep_scroll = keep_scroll
        if self._sync():
            return True
        self.selection = None
        return False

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
        if not self._wheel and not self.gesture and not self.selection:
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
        try:
            self.thread.start()
        except RuntimeError:
            self.thread = None
            return False
        if not ready.wait(0.35):
            self.gesture = None
            self.selection = None
            self.enable(False)
        return self.active

    def close(self) -> None:
        self._panel = None
        self.gesture = None
        self.selection = None
        self.enable(False)
        self.source = None

    def _pump(self, ready):
        thread = threading.current_thread()
        msg = wt.MSG()
        pressed: SelectionDismiss | None = None
        _peek(ct.byref(msg), None, 0, 0, 0)  # Ensure the thread has a message queue.

        @_CALLBACK
        def filter_input(code, message, data):
            nonlocal pressed
            if code == 0 and self.active and self.thread is thread:
                try:
                    # The first field of MSLLHOOKSTRUCT is POINT, in desktop coordinates.
                    selection = self.selection
                    if message in _WHEELS:
                        if self._wheel:
                            if self._target(wt.POINT.from_address(data)):
                                return 1
                        elif selection and (selection.dismiss_scroll or selection.keep_scroll):
                            if self._target(wt.POINT.from_address(data)):
                                if selection.dismiss_scroll:
                                    selection.notify()  # The source still receives the scroll.
                                elif not selection.scrolled:
                                    selection.scrolled = True
                                    selection.events.put(SelectionScrolled(selection))
                    elif message == _RIGHT_DOWN and selection:
                        if self._target(wt.POINT.from_address(data), selection):
                            pressed = selection
                            return 1
                    elif message == _RIGHT_UP and pressed:
                        # Consume our release even after drag-out or a mode change.
                        owner, pressed = pressed, None
                        if owner is selection and self._target(wt.POINT.from_address(data), owner):
                            owner.events.put(SelectionAdjust(owner))
                        return 1
                    elif message in (_LEFT_DOWN, _LEFT_UP):
                        gesture = self.gesture
                        if gesture and gesture.button(message, wt.POINT.from_address(data)):
                            return 1
                except (ValueError, OSError):
                    pass
            return _next(None, code, message, data)

        try:
            handle = _hook(win32.WH_MOUSE_LL, filter_input, _get_module(None), 0)
        except OSError:
            handle = None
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
