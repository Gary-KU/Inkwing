"""Passive companion window checks and application handoff. Never inject keys."""

import ctypes as ct
import subprocess
import sys
import winreg
from ctypes import wintypes as wt
from functools import lru_cache
from pathlib import Path

from crow_overlay_app.platform import hotkeys, shortcut, win32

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
_layer_attributes = win32.user_api(
    "GetLayeredWindowAttributes", wt.BOOL, wt.HWND, ct.POINTER(wt.DWORD),
    ct.POINTER(ct.c_ubyte), ct.POINTER(wt.DWORD),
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
    # Both selectors use a translucent Tk window (19% to 35% alpha).
    # The translation picker can be captured until it withdraws, so display
    # affinity alone cannot identify a selection in progress.
    name = ct.create_unicode_buffer(64)
    _class_name(active, name, len(name))
    if name.value == "TkTopLevel":
        alpha, flags = ct.c_ubyte(), wt.DWORD()
        if _layer_attributes(active, None, ct.byref(alpha), ct.byref(flags)):
            if flags.value & 2 and 0 < alpha.value < 128:  # LWA_ALPHA
                return True
    pid = wt.DWORD()
    return bool(_owner(active, ct.byref(pid))) and _snipper(pid.value)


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


def show_app(*, code: bool = False) -> None:
    """Wake an existing window or start the executable at its actual location."""
    if win32.notify(shortcut.READER_SHOW_EVENT if code else hotkeys.SHOW_EVENT):
        return
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        subprocess.Popen([str(exe), *(["--code"] if code else [])], cwd=exe.parent)
        return
    key = (
        r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
        r"\{FB5324CE-9B64-4B27-AE5C-25BD4FAF4968}_is1"
    )
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as record:
        folder = Path(winreg.QueryValueEx(record, "InstallLocation")[0])
    if not folder.is_absolute() or folder.drive.startswith("\\\\"):
        raise FileNotFoundError
    exe = folder / "CrowOverlay.exe"
    subprocess.Popen([str(exe), *(["--code"] if code else [])], cwd=folder)
