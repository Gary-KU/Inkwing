"""Pointer-safe, lazy Win32 API bindings shared by the desktop UIs."""

from __future__ import annotations

import ctypes as ct
from contextlib import contextmanager
from ctypes import wintypes as wt
from functools import cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import tkinter as tk

    from PIL import Image

Rect = tuple[int, int, int, int]
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
WS_POPUP = 0x80000000
SW_SHOWNOACTIVATE = 4
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
HWND_TOPMOST = -1
WDA_NONE = 0
WDA_EXCLUDEFROMCAPTURE = 0x11
DWMWA_CLOAKED = 14
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_CAPTION_COLOR = 35
DWMWCP_ROUND = 2
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMSBT_MAINWINDOW = 2
DWMSBT_TRANSIENTWINDOW = 3
WCA_ACCENT_POLICY = 19
ACCENT_ENABLE_BLURBEHIND = 3
MONITOR_DEFAULTTONEAREST = 2
SM_CXSCREEN, SM_CYSCREEN = 0, 1
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
DIB_RGB_COLORS = 0
SRCCOPY = 0x00CC0020
AC_SRC_OVER, AC_SRC_ALPHA, ULW_ALPHA = 0, 1, 2
RGN_DIFF = 4
GW_HWNDPREV = 3
GA_ROOT = 2
EVENT_MODIFY_STATE = 2
ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0, WAIT_ABANDONED, INFINITE = 0, 0x80, 0xFFFFFFFF
MOD_ALT, MOD_SHIFT, MOD_NOREPEAT = 0x0001, 0x0004, 0x4000
WM_HOTKEY, QS_HOTKEY, PM_REMOVE = 0x0312, 0x0080, 1
WM_QUIT = 0x12
WH_MOUSE_LL = 14
VK_ESCAPE, VK_LBUTTON, KEY_PRESSED = 27, 1, 0x8000


class MONITORINFO(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("screen", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]


class _Composition(ct.Structure):
    _fields_ = [("attribute", ct.c_int), ("data", ct.c_void_p), ("size", ct.c_size_t)]


@cache
def _library(name: str):
    return ct.WinDLL(name, use_last_error=True)


def bind(library: str, name: str, result, *argtypes):
    """Defer loading and binding until first call. Use an independent prototype per binding."""

    @cache
    def resolve():
        # Indexing returns a private function object rather than changing a shared prototype.
        function = _library(library)[name]
        function.restype = result
        function.argtypes = argtypes
        return function

    def call(*args):
        return resolve()(*args)

    return call


def user_api(name: str, result, *args):
    return bind("user32", name, result, *args)


def kernel_api(name: str, result, *args):
    return bind("kernel32", name, result, *args)


user_ui_language = kernel_api("GetUserDefaultUILanguage", wt.WORD)
LOCALE_NAME_MAX_LENGTH = 85
_user_locale_name = kernel_api("GetUserDefaultLocaleName", ct.c_int, wt.LPWSTR, ct.c_int)


def user_locale_name() -> str:
    """Return the user's Windows regional format, or an empty name on failure."""
    name = ct.create_unicode_buffer(LOCALE_NAME_MAX_LENGTH)
    return name.value if _user_locale_name(name, len(name)) else ""


def _gdi(name: str, result, *args):
    return bind("gdi32", name, result, *args)


_set_dpi = user_api("SetProcessDpiAwarenessContext", wt.BOOL, wt.HANDLE)
_metric = user_api("GetSystemMetrics", ct.c_int, ct.c_int)
_get_parent = user_api("GetParent", wt.HWND, wt.HWND)
_get_rect = user_api("GetWindowRect", wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
_monitor_rect = user_api("MonitorFromRect", wt.HANDLE, ct.POINTER(wt.RECT), wt.DWORD)
_monitor_point = user_api("MonitorFromPoint", wt.HANDLE, wt.POINT, wt.DWORD)
_info = user_api("GetMonitorInfoW", wt.BOOL, wt.HANDLE, ct.POINTER(MONITORINFO))
_get_style = user_api("GetWindowLongW", ct.c_long, wt.HWND, ct.c_int)
_set_style = user_api("SetWindowLongW", ct.c_long, wt.HWND, ct.c_int, ct.c_long)
_set_pos = user_api("SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, *([ct.c_int] * 4), wt.UINT)
_set_capture = user_api("SetWindowDisplayAffinity", wt.BOOL, wt.HWND, wt.DWORD)
_get_capture = user_api("GetWindowDisplayAffinity", wt.BOOL, wt.HWND, ct.POINTER(wt.DWORD))
_PICKER_PROPERTY = "Inkwing.SelectionPicker"
_PANEL_PROPERTY = "Inkwing.ApplicationPanel"
_set_prop = user_api("SetPropW", wt.BOOL, wt.HWND, wt.LPCWSTR, wt.HANDLE)
_get_prop = user_api("GetPropW", wt.HANDLE, wt.HWND, wt.LPCWSTR)
_remove_prop = user_api("RemovePropW", wt.HANDLE, wt.HWND, wt.LPCWSTR)
_WINDOW_PROC = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
_enum_windows = user_api("EnumWindows", wt.BOOL, _WINDOW_PROC, wt.LPARAM)
_visible = user_api("IsWindowVisible", wt.BOOL, wt.HWND)
_minimized = user_api("IsIconic", wt.BOOL, wt.HWND)
_set_region = user_api("SetWindowRgn", ct.c_int, wt.HWND, wt.HRGN, wt.BOOL)
_create_rect = _gdi("CreateRectRgn", wt.HRGN, *([ct.c_int] * 4))
_create_round = _gdi("CreateRoundRectRgn", wt.HRGN, *([ct.c_int] * 6))
_combine = _gdi("CombineRgn", ct.c_int, wt.HRGN, wt.HRGN, wt.HRGN, ct.c_int)
_delete = _gdi("DeleteObject", wt.BOOL, wt.HANDLE)
_set_attr = bind(
    "dwmapi", "DwmSetWindowAttribute", ct.c_long, wt.HWND, wt.DWORD, ct.c_void_p, wt.DWORD
)
_get_attr = bind(
    "dwmapi", "DwmGetWindowAttribute", ct.c_long, wt.HWND, wt.DWORD, ct.c_void_p, wt.DWORD
)
_composition = user_api("SetWindowCompositionAttribute", wt.BOOL, wt.HWND, ct.POINTER(_Composition))
flush = bind("dwmapi", "DwmFlush", ct.c_long)
foreground = user_api("SetForegroundWindow", wt.BOOL, wt.HWND)
window_from_point = user_api("WindowFromPoint", wt.HWND, wt.POINT)
destroy_window = user_api("DestroyWindow", wt.BOOL, wt.HWND)
_show = user_api("ShowWindow", wt.BOOL, wt.HWND, ct.c_int)
_key_state = user_api("GetAsyncKeyState", wt.SHORT, ct.c_int)
_create_window = user_api(
    "CreateWindowExW",
    wt.HWND,
    wt.DWORD,
    wt.LPCWSTR,
    wt.LPCWSTR,
    wt.DWORD,
    *([ct.c_int] * 4),
    wt.HWND,
    wt.HMENU,
    wt.HINSTANCE,
    ct.c_void_p,
)
_create_event = kernel_api("CreateEventW", wt.HANDLE, ct.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR)
_open_event = kernel_api("OpenEventW", wt.HANDLE, wt.DWORD, wt.BOOL, wt.LPCWSTR)
_wait = kernel_api("WaitForSingleObject", wt.DWORD, wt.HANDLE, wt.DWORD)
signal = kernel_api("SetEvent", wt.BOOL, wt.HANDLE)
close_handle = kernel_api("CloseHandle", wt.BOOL, wt.HANDLE)


def create_event(name: str | None, initial: bool = False) -> tuple[int, bool]:
    """Return an auto-reset event and its existing-instance flag."""
    handle = _create_event(None, False, initial, name)
    return handle, ct.get_last_error() == ERROR_ALREADY_EXISTS


def signalled(handle: int) -> bool:
    return _wait(handle, 0) == WAIT_OBJECT_0


def event_exists(name: str) -> bool:
    """Observe a peer without waking it or consuming its pending signal."""
    handle = _open_event(0x00100000, False, name)  # SYNCHRONIZE
    if not handle:
        return False
    close_handle(handle)
    return True


def lock_installer(path: str):
    """Keep an installer readable but not writable or replaceable during handoff."""
    import msvcrt
    import os

    create = kernel_api(
        "CreateFileW", wt.HANDLE, wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.c_void_p,
        wt.DWORD, wt.DWORD, wt.HANDLE,
    )
    # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT
    handle = create(path, 0x80000000, 1, None, 3, 0x00200000, None)
    if handle == wt.HANDLE(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        close_handle(handle)
        raise
    return os.fdopen(fd, "rb")


def notify(name: str) -> bool:
    event = _open_event(EVENT_MODIFY_STATE, False, name)
    if not event:
        return False
    try:
        return bool(signal(event))
    finally:
        close_handle(event)


def animations_enabled() -> bool:
    """Respect Windows' accessibility preference for UI motion."""
    get = user_api("SystemParametersInfoW", wt.BOOL, wt.UINT, wt.UINT, ct.c_void_p, wt.UINT)
    active = wt.BOOL()
    return bool(get(0x1042, 0, ct.byref(active), 0) and active.value)  # SPI_GETCLIENTAREAANIMATION


def enable_dpi_awareness() -> None:
    _set_dpi(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)


def virtual_screen() -> Rect:
    """Return (x, y, width, height), retaining negative desktop origins."""
    return (
        _metric(SM_XVIRTUALSCREEN),
        _metric(SM_YVIRTUALSCREEN),
        _metric(SM_CXVIRTUALSCREEN),
        _metric(SM_CYVIRTUALSCREEN),
    )


def primary_width() -> int:
    return _metric(SM_CXSCREEN)


def monitor_work_area(rect: Rect | tuple[int, int]) -> Rect | None:
    """Find the nearest monitor's usable area, excluding its taskbar."""
    if len(rect) == 2:
        monitor = _monitor_point(wt.POINT(*rect), MONITOR_DEFAULTTONEAREST)
    else:
        monitor = _monitor_rect(ct.byref(wt.RECT(*rect)), MONITOR_DEFAULTTONEAREST)
    info = MONITORINFO(ct.sizeof(MONITORINFO))
    if _info(monitor, ct.byref(info)):
        box = info.work
        return box.left, box.top, box.right, box.bottom
    return None


def work_area(x: int, y: int) -> Rect:
    return monitor_work_area((x, y)) or (0, 0, primary_width(), _metric(SM_CYSCREEN))


def get_hwnd(window: tk.Misc) -> int:
    """Tk toplevels have a native wrapper around the client HWND."""
    return _get_parent(window.winfo_id())


def window_rect(window: tk.Misc) -> Rect:
    rect = wt.RECT()
    _get_rect(get_hwnd(window), ct.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def set_capture(hwnd: int, include: bool = False) -> bool:
    return bool(_set_capture(hwnd, WDA_NONE if include else WDA_EXCLUDEFROMCAPTURE))


def capture_included(hwnd: int) -> bool:
    affinity = wt.DWORD()
    if not _get_capture(hwnd, ct.byref(affinity)):
        raise ct.WinError(ct.get_last_error())
    return affinity.value == WDA_NONE


def click_through(hwnd: int, enabled: bool = True) -> None:
    style = _get_style(hwnd, GWL_EXSTYLE)
    flags = WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
    _set_style(hwnd, GWL_EXSTYLE, style | flags if enabled else style & ~flags)


def is_click_through(hwnd: int) -> bool:
    return bool(_get_style(hwnd, GWL_EXSTYLE) & WS_EX_TRANSPARENT)


def make_tool_window(hwnd: int) -> None:
    style = _get_style(hwnd, GWL_EXSTYLE)
    _set_style(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)


def place(
    hwnd: int,
    x: int,
    y: int,
    width: int,
    height: int,
    *,
    behind: int = HWND_TOPMOST,
    activate: bool = False,
) -> bool:
    flags = SWP_SHOWWINDOW if activate else SWP_SHOWWINDOW | SWP_NOACTIVATE
    return bool(_set_pos(hwnd, behind, x, y, width, height, flags))


def move(hwnd: int, x: int, y: int) -> None:
    _set_pos(hwnd, HWND_TOPMOST, x, y, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE)


def raise_window(hwnd: int, *, behind: int = HWND_TOPMOST) -> None:
    """Reorder without moving or activating, optionally just below another HWND."""
    _set_pos(hwnd, behind, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)


def activate_picker(hwnd: int, x: int, y: int, width: int, height: int) -> None:
    # A marker shared by Translate and Code Reader lets either companion host
    # recognize our selectors independently of window class, theme and opacity.
    _set_prop(hwnd, _PICKER_PROPERTY, 1)
    click_through(hwnd, False)
    place(hwnd, x, y, width, height, activate=True)
    foreground(hwnd)


def is_picker(hwnd: int) -> bool:
    return _get_prop(hwnd, _PICKER_PROPERTY) == 1


def clear_picker(hwnd: int) -> None:
    _remove_prop(hwnd, _PICKER_PROPERTY)


def panel_overlaps(region: Rect) -> bool:
    """Guard live OCR against visible Inkwing panels in either process on this desktop."""
    left, top, right, bottom = region

    @_WINDOW_PROC
    def visit(hwnd: int, _: int) -> bool:
        if not _visible(hwnd) or not _get_prop(hwnd, _PANEL_PROPERTY) or _minimized(hwnd):
            return True
        rect = wt.RECT()
        if not _get_rect(hwnd, ct.byref(rect)):
            return False
        if rect.left >= right or rect.right <= left or rect.top >= bottom or rect.bottom <= top:
            return True
        # Windows on another virtual desktop can still have WS_VISIBLE.
        cloaked = wt.DWORD()
        status = _get_attr(hwnd, DWMWA_CLOAKED, ct.byref(cloaked), ct.sizeof(cloaked))
        return status == 0 and bool(cloaked.value)

    # Both a deliberate early stop and incomplete enumeration suppress this frame.
    return not _enum_windows(visit, 0)


def button_down() -> bool:
    return bool(_key_state(VK_LBUTTON) & KEY_PRESSED)


def window_at(x: int, y: int) -> int:
    return window_from_point(wt.POINT(x, y))


def _apply_region(hwnd: int, region: int | None) -> None:
    # Windows takes ownership only on success.
    if not _set_region(hwnd, region, True) and region:
        _delete(region)


def round_region(hwnd: int, width: int, height: int, diameter: int) -> None:
    region = _create_round(0, 0, width + 1, height + 1, diameter, diameter)
    if region:
        _apply_region(hwnd, region)


def cutout(hwnd: int, area: Rect, opening: Rect | None) -> None:
    """Keep the selected rectangle sharp and clickable through the dimmer."""
    if not opening:
        _apply_region(hwnd, None)
        return
    left, top, right, bottom = area
    x, y, r, b = opening
    shape = _create_rect(0, 0, right - left, bottom - top)
    hole = _create_rect(x - left, y - top, r - left, b - top)
    try:
        if shape and hole and _combine(shape, shape, hole, RGN_DIFF):
            _apply_region(hwnd, shape)
            shape = None
    finally:
        if hole:
            _delete(hole)
        if shape:
            _delete(shape)


def _attribute(hwnd: int, key: int, value: int) -> None:
    data = ct.c_int(value)
    _set_attr(hwnd, key, ct.byref(data), ct.sizeof(data))


def rounded_corners(hwnd: int) -> None:
    _attribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)


def titlebar(window: tk.Misc, dark: bool, color: str, *, transient: bool = False) -> None:
    """Mark an application panel for live OCR and request Win11 Mica or Acrylic."""
    window.update_idletasks()
    hwnd = get_hwnd(window)
    if not _get_prop(hwnd, _PANEL_PROPERTY):
        if _set_prop(hwnd, _PANEL_PROPERTY, 1):
            def clear(event: tk.Event) -> None:
                if event.widget is window:
                    _remove_prop(hwnd, _PANEL_PROPERTY)

            window.bind("<Destroy>", clear, add="+")
        else:
            # Never expose an unmarked panel to background capture.
            set_capture(hwnd)
    _attribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, int(dark))
    rounded_corners(hwnd)
    backdrop = DWMSBT_TRANSIENTWINDOW if transient else DWMSBT_MAINWINDOW
    _attribute(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, backdrop)
    _attribute(hwnd, DWMWA_CAPTION_COLOR, int.from_bytes(bytes.fromhex(color[1:]), "little"))


def blur(hwnd: int) -> None:
    """Retain the tint on Windows versions without backdrop blur."""
    policy = (wt.DWORD * 4)(ACCENT_ENABLE_BLURBEHIND, 0, 0, 0)
    data = _Composition(WCA_ACCENT_POLICY, ct.addressof(policy), ct.sizeof(policy))
    try:
        _composition(hwnd, ct.byref(data))
    except AttributeError:
        pass


def layered_window(x: int, y: int, width: int, height: int, *, topmost: bool = False) -> int:
    style = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
    if topmost:
        style |= WS_EX_TOPMOST
    return _create_window(
        style, "STATIC", None, WS_POPUP, x, y, width, height, None, None, None, None
    )


def show_inactive(hwnd: int) -> None:
    _show(hwnd, SW_SHOWNOACTIVATE)


_desktop_dc = user_api("GetDC", wt.HDC, wt.HWND)
_release_dc = user_api("ReleaseDC", ct.c_int, wt.HWND, wt.HDC)
_device_caps = _gdi("GetDeviceCaps", ct.c_int, wt.HDC, ct.c_int)
_begin_period = bind("winmm", "timeBeginPeriod", wt.UINT, wt.UINT)
_end_period = bind("winmm", "timeEndPeriod", wt.UINT, wt.UINT)


def refresh_hz(hwnd: int) -> int:
    """Bound short UI transitions on fast displays and handle virtual desktops."""
    dc = _desktop_dc(hwnd)
    if not dc:
        return 60
    try:
        rate = _device_caps(dc, 116)  # VREFRESH
        return min(rate, 120) if rate > 1 else 60
    finally:
        _release_dc(hwnd, dc)


@contextmanager
def animation_timer():
    """Request finer scheduling only while a foreground transition is in flight."""
    try:
        active = _begin_period(1) == 0
    except (AttributeError, OSError):
        active = False
    try:
        yield
    finally:
        if active:
            _end_period(1)


_create_dc = _gdi("CreateCompatibleDC", wt.HDC, wt.HDC)
_delete_dc = _gdi("DeleteDC", wt.BOOL, wt.HDC)
_select_object = _gdi("SelectObject", wt.HANDLE, wt.HDC, wt.HANDLE)
_create_dib = _gdi(
    "CreateDIBSection",
    wt.HBITMAP,
    wt.HDC,
    ct.c_void_p,
    wt.UINT,
    ct.POINTER(ct.c_void_p),
    wt.HANDLE,
    wt.DWORD,
)
_bitblt = _gdi("BitBlt", wt.BOOL, wt.HDC, *([ct.c_int] * 4), wt.HDC, ct.c_int, ct.c_int, wt.DWORD)
_gdi_flush = _gdi("GdiFlush", wt.BOOL)
_update_layer = user_api(
    "UpdateLayeredWindow",
    wt.BOOL,
    wt.HWND,
    wt.HDC,
    ct.POINTER(wt.POINT),
    ct.POINTER(wt.SIZE),
    wt.HDC,
    ct.POINTER(wt.POINT),
    wt.DWORD,
    ct.c_void_p,
    wt.DWORD,
)


@contextmanager
def _surface(width: int, height: int, desktop: int | None = None):
    """Select a 32-bit top-down DIB into a memory DC for capture or compositing."""
    dc = _create_dc(desktop)
    bitmap = previous = None
    try:
        if not dc:
            raise ct.WinError(ct.get_last_error())
        header = (ct.c_uint32 * 10)(40, width, -height, 1 | (32 << 16))
        data = ct.c_void_p()
        bitmap = _create_dib(dc, header, DIB_RGB_COLORS, ct.byref(data), None, 0)
        if not bitmap or not data:
            raise ct.WinError(ct.get_last_error())
        previous = _select_object(dc, bitmap)
        if not previous:
            raise ct.WinError(ct.get_last_error())
        yield dc, data
    finally:
        if previous:
            _select_object(dc, previous)
        if bitmap:
            _delete(bitmap)
        if dc:
            _delete_dc(dc)


def grab_region(area: Rect) -> Image.Image:
    """Read the selection with SRCCOPY and keep layered annotations out."""
    from PIL import Image, ImageGrab

    x, y, right, bottom = area
    width, height = right - x, bottom - y
    if width < 1 or height < 1:
        raise ValueError("选区为空")
    desktop = _desktop_dc(None)
    if desktop:
        try:
            with _surface(width, height, desktop) as (dc, pixels):
                if _bitblt(dc, 0, 0, width, height, desktop, x, y, SRCCOPY):
                    _gdi_flush()
                    buffer = ct.string_at(pixels, width * height * 4)
                    return Image.frombytes("RGB", (width, height), buffer, "raw", "BGRX")
        except OSError:
            pass
        finally:
            _release_dc(None, desktop)
    return ImageGrab.grab(bbox=area, all_screens=True, include_layered_windows=False)


def draw_rgba(hwnd: int, image: Image.Image, left: int, top: int) -> None:
    """Composite pre-multiplied BGRA pixels with per-pixel alpha."""
    from PIL import Image

    width, height = image.size
    with _surface(width, height) as (dc, data):
        red, green, blue, alpha = image.convert("RGBa").split()
        raw = Image.merge("RGBA", (blue, green, red, alpha)).tobytes()
        ct.memmove(data, raw, len(raw))
        blend = (ct.c_ubyte * 4)(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        if not _update_layer(
            hwnd,
            None,
            ct.byref(wt.POINT(left, top)),
            ct.byref(wt.SIZE(width, height)),
            dc,
            ct.byref(wt.POINT()),
            0,
            blend,
            ULW_ALPHA,
        ):
            raise RuntimeError("无法显示透明图层。")


register_hotkey = user_api("RegisterHotKey", wt.BOOL, wt.HWND, ct.c_int, wt.UINT, wt.UINT)
unregister_hotkey = user_api("UnregisterHotKey", wt.BOOL, wt.HWND, ct.c_int)
peek_message = user_api(
    "PeekMessageW", wt.BOOL, ct.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT
)
wait_messages = user_api(
    "MsgWaitForMultipleObjects",
    wt.DWORD,
    wt.DWORD,
    ct.POINTER(wt.HANDLE),
    wt.BOOL,
    wt.DWORD,
    wt.DWORD,
)
