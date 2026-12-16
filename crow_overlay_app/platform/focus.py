"""Session controls for the translation HUD. Windows only."""
import ctypes as ct
from ctypes import wintypes as wt
import threading
import time
import winreg

_PREFS = r"Software\CrowOverlay"
LOCK = "LockTranslationScroll"
IMMERSIVE = "ImmersiveReplace"


def preference(name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PREFS) as key:
            value, kind = winreg.QueryValueEx(key, name)
            return kind != winreg.REG_DWORD or value != 0
    except OSError:
        return True


def save(name, enabled):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _PREFS, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(enabled))


_user = ct.WinDLL("user32", use_last_error=True)
_kernel = ct.WinDLL("kernel32", use_last_error=True)
_CALLBACK = ct.WINFUNCTYPE(ct.c_ssize_t, ct.c_int, wt.WPARAM, wt.LPARAM)
_WHEELS = (0x020a, 0x020e)  # WM_MOUSEWHEEL and WM_MOUSEHWHEEL


def _bind(fn, result, *args):
    fn.argtypes, fn.restype = args, result
    return fn


_window_at = _bind(_user.WindowFromPoint, wt.HWND, wt.POINT)
_root = _bind(_user.GetAncestor, wt.HWND, wt.HWND, wt.UINT)
_get_module = _bind(_kernel.GetModuleHandleW, wt.HMODULE, wt.LPCWSTR)
_hook = _bind(_user.SetWindowsHookExW, wt.HANDLE, ct.c_int, _CALLBACK, wt.HMODULE, wt.DWORD)
_unhook = _bind(_user.UnhookWindowsHookEx, wt.BOOL, wt.HANDLE)
_next = _bind(_user.CallNextHookEx, ct.c_ssize_t, wt.HANDLE, ct.c_int, wt.WPARAM, wt.LPARAM)
_get = _bind(_user.GetMessageW, ct.c_int, ct.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT)
_post = _bind(_user.PostThreadMessageW, wt.BOOL, wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)
_peek = _bind(_user.PeekMessageW, wt.BOOL, ct.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT)


def window_at(point):
    return _root(_window_at(point), 2)  # GA_ROOT includes the application's child controls.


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

    def select(self, rect):
        self.close()
        x, y, r, b = rect
        self.source = window_at(wt.POINT((x+r)//2, (y+b)//2))

    def enable(self, enabled):
        if not enabled:
            # Pass through immediately, even before the worker receives WM_QUIT.
            self.active = False
            thread, self.thread = self.thread, None
            if thread and thread.is_alive():
                _post(thread.native_id, 0x12, 0, 0)
                thread.join(.1)
            return True
        if self.active or not self.source:
            return self.active
        ready = threading.Event()
        self.thread = threading.Thread(target=self._pump, args=(ready,), daemon=True)
        self.thread.start()
        if not ready.wait(.35):
            self.enable(False)
        return self.active

    def close(self):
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

        handle = _hook(14, filter_wheel, _get_module(None), 0)  # WH_MOUSE_LL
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
        self.alpha = self.target = 1.
        self.job = None

    def set(self, target, duration=0):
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
            t = min(1., (time.monotonic()-start)/duration) if duration else 1.
            self.alpha = target if t == 1 else initial+(target-initial)*t*t*(3-2*t)
            self.window.attributes("-alpha", self.alpha)
            if t < 1:
                self.job = self.window.after(15, step)
        step()


def near(box, x, y, margin=20):
    a,b,r,d = box
    return a-margin <= x < r+margin and b-margin <= y < d+margin


class AutoHide:
    """A still pointer left at the end of a selection shouldn't pin the bar."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.point = None
        self.until = time.monotonic()+1.5

    def visible(self, region, bar, x, y, hold=False):
        now = time.monotonic()
        if hold or near(bar,x,y,10):
            self.until = now+.7
        elif near(region,x,y) and self.point != (x,y):
            self.until = max(self.until, now+1.)
        self.point = (x,y)
        return now < self.until
