"""Coordinate capture ownership, reader events and Alt+C within a Windows session."""

import ctypes as ct
import logging
import mmap
import struct
import threading
import time
from collections.abc import Callable
from ctypes import wintypes as wt

from crow_overlay_app.config import settings
from crow_overlay_app.platform import orb_host, win32

READER_SHOW_EVENT = r"Local\CrowCodeReaderShow"
READER_CAPTURE_EVENT = r"Local\CrowCodeReaderCapture"
_EVENT = r"Local\CrowCodeAltCActive"
_CANCEL_PICKER = r"Local\CrowCancelCodeSelection"
_ID = 4
_VK_C, _VK_ALT = ord("C"), 0x12
_MOD_ALT, _MOD_NOREPEAT = win32.MOD_ALT, win32.MOD_NOREPEAT
_WM_HOTKEY, _QS_HOTKEY, _PM_REMOVE = win32.WM_HOTKEY, win32.QS_HOTKEY, win32.PM_REMOVE
_SYNCHRONIZE = 0x00100000

# Private ctypes bindings avoid changing the translation listener's prototypes.


_register = win32.register_hotkey
_unregister = win32.unregister_hotkey
_pressed = win32.user_api("GetAsyncKeyState", wt.SHORT, ct.c_int)
_peek = win32.peek_message
_wait = win32.wait_messages
_create = win32.kernel_api("CreateEventW", wt.HANDLE, ct.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR)
_open = win32.kernel_api("OpenEventW", wt.HANDLE, wt.DWORD, wt.BOOL, wt.LPCWSTR)
_check = win32.kernel_api("WaitForSingleObject", wt.DWORD, wt.HANDLE, wt.DWORD)
_signal = win32.kernel_api("SetEvent", wt.BOOL, wt.HANDLE)
_reset = win32.kernel_api("ResetEvent", wt.BOOL, wt.HANDLE)
_close = win32.kernel_api("CloseHandle", wt.BOOL, wt.HANDLE)
_mutex = win32.kernel_api("CreateMutexW", wt.HANDLE, ct.c_void_p, wt.BOOL, wt.LPCWSTR)
_release = win32.kernel_api("ReleaseMutex", wt.BOOL, wt.HANDLE)
_ticks = win32.kernel_api("GetTickCount", wt.DWORD)
_above = win32.user_api("GetWindow", wt.HWND, wt.HWND, wt.UINT)
_visible = win32.user_api("IsWindowVisible", wt.BOOL, wt.HWND)
_minimized = win32.user_api("IsIconic", wt.BOOL, wt.HWND)


class CaptureSwitch:
    """Order hotkeys by Windows input time and give only one UI the desktop."""

    def __init__(self, name=r"Local\CrowCaptureSwitch2"):
        self._state = mmap.mmap(-1, 8, tagname=name)
        self._writer = _mutex(None, False, name + "Write")
        self._screen = _mutex(None, False, name + "Screen")
        self.held = False
        if not self._writer or not self._screen:
            raise ct.WinError(ct.get_last_error())

    def request(self, code: bool, stamp: int | None = None) -> int | None:
        # MSG.time and GetTickCount both wrap every 2**32 ms. Comparing
        # dispatch times instead would let the delayed Alt+C overtake Alt+X.
        """Publish a mode ticket unless the Windows input timestamp is stale."""
        if stamp is None:
            stamp = _ticks()
        if _check(self._writer, win32.INFINITE) not in (win32.WAIT_OBJECT_0, win32.WAIT_ABANDONED):
            raise ct.WinError(ct.get_last_error())
        try:
            prev, ticket = struct.unpack_from("<II", self._state)
            if (
                ticket
                and (stamp - prev) % (1 << 32) >= 1 << 31
                and (_ticks() - prev) % (1 << 32) < 60000
            ):
                return None
            ticket = (((ticket >> 1) % 0x7FFFFFFF + 1) << 1) | int(code)
            struct.pack_into("<I", self._state, 0, stamp)
            # Publish the new mode and sequence together in one aligned DWORD.
            wt.DWORD.from_buffer(self._state, 4).value = ticket
            return ticket
        finally:
            _release(self._writer)

    def current(self) -> int:
        return struct.unpack_from("<I", self._state, 4)[0]

    def acquire(self, ticket: int) -> bool:
        # Called on the Tk thread only. Never block the event loop while
        # the other process is cancelling a drag or withdrawing its HUD.
        """Try to claim the desktop on the owning UI thread without blocking."""
        if not ticket or ticket != self.current():
            return False
        if not self.held:
            self.held = _check(self._screen, 0) in (win32.WAIT_OBJECT_0, win32.WAIT_ABANDONED)
        return self.held

    def release(self) -> None:
        if self.held:
            _release(self._screen)
            self.held = False

    def close(self) -> None:
        self.release()
        _close(self._screen)
        _close(self._writer)
        self._state.close()


class _SessionSwitch:
    """Share one mapping on first use, including racing listener threads."""

    def __init__(self):
        self._lock = threading.Lock()
        self._switch = None

    def __getattr__(self, name):
        if self._switch is None:
            with self._lock:
                if self._switch is None:
                    self._switch = CaptureSwitch()
        return getattr(self._switch, name)


captures = _SessionSwitch()


def picker_obscured(hwnd: int, hint: int | None = None) -> bool:
    """Ignore the picker's hint and windows that pass mouse input through."""
    for _ in range(48):
        hwnd = _above(hwnd, win32.GW_HWNDPREV)  # GW_HWNDPREV
        if not hwnd:
            return False
        if (
            hwnd != hint
            and _visible(hwnd)
            and not _minimized(hwnd)
            and not win32.is_click_through(hwnd)
        ):
            # Let Windows capture a selection without racing its own topmost surface.
            return not orb_host.is_snipping_window(hwnd)
    return False


def cancel_code_picker() -> bool:
    """Hand Esc or a new translation selection to the active code picker."""
    event = _open(win32.EVENT_MODIFY_STATE, False, _CANCEL_PICKER)  # EVENT_MODIFY_STATE
    if not event:
        return False
    try:
        return bool(_signal(event))
    finally:
        _close(event)


def enabled() -> bool:
    """Read the shared preference without creating a key on first launch."""
    return settings.read_flag(settings.CODE_HOTKEY)


def set_enabled(value: bool) -> None:
    """Persist the user's choice. Callers can surface write failures as OSError."""
    settings.write_flag(settings.CODE_HOTKEY, value)


class Shortcut:
    """The registering thread owns both the hotkey and its availability event."""

    def __init__(self, callback: Callable):
        self._callback = callback
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="CrowAltC", daemon=True)

    def start(self) -> None:
        if self._thread.ident is None and not self._stop.is_set():
            self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=1)

    @staticmethod
    def active() -> bool:
        handle = _open(_SYNCHRONIZE, False, _EVENT)
        if not handle:
            return False
        try:
            return _check(handle, 0) == 0  # WAIT_OBJECT_0
        finally:
            _close(handle)

    def _run(self):
        while not self._stop.is_set():
            # Registration is atomic across processes, including simultaneous starts.
            # Never take over during an existing keypress after the other owner exits.
            if (
                enabled()
                and not self.active()
                and not (_pressed(_VK_C) & 0x8000)
                and _register(None, _ID, _MOD_ALT | _MOD_NOREPEAT, _VK_C)
            ):
                try:
                    self._listen()
                finally:
                    _unregister(None, _ID)
                    # Purge messages for the old registration before re-enabling.
                    self._drain()
            self._stop.wait(0.25)

    @staticmethod
    def _drain():
        message = wt.MSG()
        found = None
        while _peek(ct.byref(message), None, _WM_HOTKEY, _WM_HOTKEY, _PM_REMOVE):
            if message.wParam == _ID:
                found = message.time
        return found

    def _listen(self):
        handle = _create(None, True, False, _EVENT)
        if not handle:
            return
        try:
            if not _signal(handle):
                return
            pending = None
            next_check = time.monotonic() + 0.25
            while not self._stop.is_set():
                if time.monotonic() >= next_check:
                    if not enabled():
                        return
                    next_check = time.monotonic() + 0.25
                stamp = self._drain()
                if stamp is not None:
                    pending = captures.request(True, stamp)
                    pressed_at = time.monotonic()
                if pending is not None:
                    if pending != captures.current():
                        pending = None
                        continue
                    # Give Alt a moment to come up, but also support holding the chord.
                    if (
                        time.monotonic() - pressed_at < 0.12
                        and (_pressed(_VK_ALT) | _pressed(_VK_C)) & 0x8000
                    ):
                        self._stop.wait(0.015)
                        continue
                    if self._stop.is_set() or not enabled():
                        return
                    ticket, pending = pending, None
                    try:
                        self._callback(ticket)
                    except Exception:
                        logging.exception("Crow Alt+C callback failed")
                _wait(0, None, False, 80, _QS_HOTKEY)
        finally:
            _reset(handle)
            _close(handle)


class SelectionEscape:
    """Accept cancellation from Esc or from the translation process."""

    def __init__(self, callback: Callable):
        self.event = _create(None, True, False, _CANCEL_PICKER)
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self.watch, args=(callback,), daemon=True)
        self.thread.start()

    def cancelled(self) -> bool:
        return bool(self.event and _check(self.event, 0) == 0)

    def watch(self, callback: Callable) -> None:
        if not _register(None, 5, _MOD_NOREPEAT, win32.VK_ESCAPE):
            return  # An active translation or another tool already owns Escape.
        msg = wt.MSG()
        try:
            while not self.stopped.is_set():
                if _peek(ct.byref(msg), None, _WM_HOTKEY, _WM_HOTKEY, _PM_REMOVE):
                    if msg.wParam == 5:
                        callback()
                        return
                _wait(0, None, False, 25, _QS_HOTKEY)
        finally:
            _unregister(None, 5)

    def close(self) -> None:
        self.stopped.set()
        self.thread.join(timeout=0.2)
        if self.event:
            _close(self.event)
            self.event = None
