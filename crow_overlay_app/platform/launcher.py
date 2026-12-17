"""Wake an Inkwing peer or launch it from this checkout or executable. No Tk access."""

import subprocess
import sys
from pathlib import Path

from crow_overlay_app.paths import CODE_ENTRY, OVERLAY_ENTRY
from crow_overlay_app.platform import hotkeys, shortcut, win32


def _start(*, code: bool, ticket: int | None = None) -> None:
    executable = Path(sys.executable)
    if getattr(sys, "frozen", False):
        args = [str(executable)]
        if code:
            args.append("--code")
        folder = executable.parent
    else:
        entry = CODE_ENTRY if code else OVERLAY_ENTRY
        if not entry.is_file():
            raise FileNotFoundError(str(entry))
        pythonw = executable.with_name("pythonw.exe")
        args = [str(pythonw if pythonw.is_file() else executable), "-B", str(entry)]
        folder = entry.parent
    if ticket is not None:
        args.extend(("--capture", f"--ticket={ticket}"))
    subprocess.Popen(args, cwd=folder, creationflags=subprocess.CREATE_NO_WINDOW)


def show_app(*, code: bool = False) -> None:
    """Bring the existing toolbar or reader forward without requesting a capture."""
    event = shortcut.READER_SHOW_EVENT if code else hotkeys.SHOW_EVENT
    if not win32.notify(event):
        _start(code=code)


def capture_code(ticket: int) -> None:
    """Hand off the caller's existing ticket. Never allocate another capture here."""
    if not win32.notify(shortcut.READER_CAPTURE_EVENT):
        _start(code=True, ticket=ticket)
