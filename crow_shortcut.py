"""Share the optional Alt+C shortcut across Crow windows in a Windows session."""

import ctypes as ct
import logging
import threading
import time
import winreg
from ctypes import wintypes as wt

_KEY = r"Software\CrowOverlay"
_VALUE = "CodeHotkey"
_EVENT = r"Local\CrowCodeAltCActive"
_ID = 4
_VK_C, _VK_ALT = ord("C"), 0x12
_MOD_ALT, _MOD_NOREPEAT = 0x0001, 0x4000
_WM_HOTKEY, _QS_HOTKEY, _PM_REMOVE = 0x0312, 0x0080, 1
_SYNCHRONIZE = 0x00100000

# Private ctypes bindings avoid changing the translation listener's prototypes.
_user = ct.WinDLL("user32", use_last_error=True)
_kernel = ct.WinDLL("kernel32", use_last_error=True)


def _bind(fn, result, *args):
    fn.argtypes, fn.restype = args, result
    return fn


_register = _bind(_user.RegisterHotKey, wt.BOOL, wt.HWND, ct.c_int, wt.UINT, wt.UINT)
_unregister = _bind(_user.UnregisterHotKey, wt.BOOL, wt.HWND, ct.c_int)
_pressed = _bind(_user.GetAsyncKeyState, wt.SHORT, ct.c_int)
_peek = _bind(_user.PeekMessageW, wt.BOOL, ct.POINTER(wt.MSG), wt.HWND,
              wt.UINT, wt.UINT, wt.UINT)
_wait = _bind(_user.MsgWaitForMultipleObjects, wt.DWORD, wt.DWORD,
              ct.POINTER(wt.HANDLE), wt.BOOL, wt.DWORD, wt.DWORD)
_create = _bind(_kernel.CreateEventW, wt.HANDLE, ct.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR)
_open = _bind(_kernel.OpenEventW, wt.HANDLE, wt.DWORD, wt.BOOL, wt.LPCWSTR)
_check = _bind(_kernel.WaitForSingleObject, wt.DWORD, wt.HANDLE, wt.DWORD)
_signal = _bind(_kernel.SetEvent, wt.BOOL, wt.HANDLE)
_reset = _bind(_kernel.ResetEvent, wt.BOOL, wt.HANDLE)
_close = _bind(_kernel.CloseHandle, wt.BOOL, wt.HANDLE)


def enabled() -> bool:
    """Read the shared preference without creating a key on first launch."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KEY, 0, winreg.KEY_QUERY_VALUE) as key:
            value, kind = winreg.QueryValueEx(key, _VALUE)
            return kind == winreg.REG_DWORD and value == 1
    except OSError:
        return False


def set_enabled(value: bool) -> None:
    """Persist the user's choice. Callers can surface write failures as OSError."""
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, _VALUE, 0, winreg.REG_DWORD, int(bool(value)))


class Shortcut:
    """The registering thread owns both the hotkey and its availability event."""

    def __init__(self, callback):
        self._callback = callback
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="CrowAltC", daemon=True)

    def start(self):
        if self._thread.ident is None and not self._stop.is_set():
            self._thread.start()

    def close(self):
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
            if (enabled() and not self.active() and not (_pressed(_VK_C) & 0x8000)
                    and _register(None, _ID, _MOD_ALT | _MOD_NOREPEAT, _VK_C)):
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
        found = False
        while _peek(ct.byref(message), None, _WM_HOTKEY, _WM_HOTKEY, _PM_REMOVE):
            if message.wParam == _ID:
                found = True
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
                if self._drain() and pending is None:
                    pending = time.monotonic()
                if pending is not None:
                    # Give Alt a moment to come up, but also support holding the chord.
                    if time.monotonic()-pending < .12 and (_pressed(_VK_ALT) | _pressed(_VK_C)) & 0x8000:
                        self._stop.wait(0.015)
                        continue
                    if self._stop.is_set() or not enabled():
                        return
                    pending = None
                    try:
                        self._callback()
                    except Exception:
                        logging.exception("Crow Alt+C callback failed")
                _wait(0, None, False, 80, _QS_HOTKEY)
        finally:
            _reset(handle)
            _close(handle)


class SelectionEscape:
    """Only while a visible picker lacks focus, handle Esc if nobody owns it."""
    def __init__(self, callback):
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self.watch, args=(callback,), daemon=True)
        self.thread.start()

    def watch(self, callback):
        if not _register(None, 5, _MOD_NOREPEAT, 27):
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

    def close(self):
        self.stopped.set()
        self.thread.join(timeout=.2)
