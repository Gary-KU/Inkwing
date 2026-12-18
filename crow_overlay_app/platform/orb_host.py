"""Identify foreground and clipping windows for the companion and translation surfaces."""

import ctypes as ct
import os
from ctypes import wintypes as wt
from functools import lru_cache
from pathlib import Path

from crow_overlay_app.platform import win32

foreground = win32.user_api("GetForegroundWindow", wt.HWND)
_class_name = win32.user_api("GetClassNameW", ct.c_int, wt.HWND, wt.LPWSTR, ct.c_int)
_monitor = win32.user_api("MonitorFromWindow", wt.HANDLE, wt.HWND, wt.DWORD)
_get_rect = win32.user_api("GetWindowRect", wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
_info = win32.user_api("GetMonitorInfoW", wt.BOOL, wt.HANDLE, ct.POINTER(win32.MONITORINFO))
double_click_ms = win32.user_api("GetDoubleClickTime", wt.UINT)
_owner = win32.user_api("GetWindowThreadProcessId", wt.DWORD, wt.HWND, ct.POINTER(wt.DWORD))
_open = win32.kernel_api("OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
_image = win32.kernel_api(
    "QueryFullProcessImageNameW", wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD)
)
_SNIPPERS = {"snippingtool.exe", "screenclippinghost.exe", "screensketch.exe"}


@lru_cache(maxsize=1)
def _snipper(pid: int) -> bool:
    """Classify a foreground process once, without keeping its path or handle."""
    handle = _open(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        path = ct.create_unicode_buffer(1024)
        length = wt.DWORD(len(path))
        return bool(_image(handle, 0, path, ct.byref(length))) and (
            Path(path.value).name.casefold() in _SNIPPERS
        )
    finally:
        win32.close_handle(handle)


def capture_active(active: int | None = None) -> bool:
    """Keep the companion in a screenshot while a picker owns focus."""
    if active is None:
        active = foreground()
    if not active:
        # Foreground ownership can be temporarily empty during Win+Shift+S.
        return True
    if win32.is_picker(active):
        return True
    return is_snipping_window(active)


def is_snipping_window(hwnd: int) -> bool:
    """Recognize a Windows clipping overlay without confusing it with our picker."""
    pid = wt.DWORD()
    return bool(_owner(hwnd, ct.byref(pid))) and _snipper(pid.value)


class SelectionFocus:
    """Track external foreground changes without mistaking our windows for a switch."""

    def __init__(self) -> None:
        self.previous = foreground()
        self._ignored: int | None = None

    def left(self, source: int | None) -> bool:
        active = foreground()
        if not active:
            return False
        if active == source:
            self.previous = None
            return False
        # The user may select an inactive window on a second monitor. Hiding
        # the picker can hand focus back to the previously active window.
        if active == self.previous or active == self._ignored:
            return False
        pid = wt.DWORD()
        if not _owner(active, ct.byref(pid)):
            return False
        if pid.value == os.getpid() or capture_active(active):
            self._ignored = active
            return False
        return True


def fullscreen(hwnd: int) -> bool:
    """Yield to full-screen apps without hiding the subject of a screenshot."""
    active = foreground()
    if not active or active == hwnd:
        return False
    name = ct.create_unicode_buffer(64)
    _class_name(active, name, len(name))
    if name.value in {"Progman", "WorkerW", "Shell_TrayWnd"}:
        return False
    rect = wt.RECT()
    monitor = _monitor(hwnd, win32.MONITOR_DEFAULTTONEAREST)
    info = win32.MONITORINFO(ct.sizeof(win32.MONITORINFO))
    if not _get_rect(active, ct.byref(rect)) or not _info(monitor, ct.byref(info)):
        return False
    area = info.screen
    return (
        rect.left <= area.left and rect.top <= area.top
        and rect.right >= area.right and rect.bottom >= area.bottom
        and not capture_active(active)
    )
