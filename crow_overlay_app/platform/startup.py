"""Opt-in Windows sign-in for this copy of Inkwing. Never change a peer's Run entry."""

import sys
import winreg
from pathlib import Path

from crow_overlay_app.paths import ROOT

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "Inkwing"


def _command(*, validate: bool = False) -> str:
    """Quote absolute paths and never forward capture, test or language arguments."""
    executable = Path(sys.executable)
    if getattr(sys, "frozen", False):
        paths = (executable,)
    else:
        paths = (executable.with_name("pythonw.exe"), ROOT / "crow_overlay.pyw")
    if any(not path.is_absolute() or '"' in str(path) for path in paths):
        raise OSError("Invalid Inkwing startup path")
    command = " ".join(f'"{path}"' for path in paths) + " --startup"
    if validate:
        # Windows Run command lines are limited to 260 UTF-16 code units.
        if len(command.encode("utf-16-le")) > 520:
            raise OSError("Inkwing startup command exceeds the Run key limit")
        for path in paths:
            if not path.is_file():
                raise FileNotFoundError(str(path))
    return command


def enabled() -> bool:
    """Check registration without creating the Run key or requiring write access."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE
        ) as key:
            return winreg.QueryValueEx(key, VALUE_NAME) == (_command(), winreg.REG_SZ)
    except OSError:
        return False


def set_enabled(value: bool) -> None:
    """Apply an explicit choice. A conflicting entry or failed write raises OSError."""
    command = _command(validate=value)
    access = winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE
    if value:
        handle = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, access)
    else:
        try:
            handle = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, access)
        except FileNotFoundError:
            return
    with handle as key:
        try:
            current = winreg.QueryValueEx(key, VALUE_NAME)
        except FileNotFoundError:
            if value:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
            return
        if current != (command, winreg.REG_SZ):
            if value:
                raise FileExistsError("The Inkwing Run entry belongs to another application")
            return
        if not value:
            winreg.DeleteValue(key, VALUE_NAME)
