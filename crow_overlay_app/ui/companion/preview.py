"""Assemble the standalone preview from a folder of character assets and preview.json."""

import tkinter as tk
from contextlib import ExitStack
from pathlib import Path
from tkinter import messagebox

from crow_overlay_app.config import language
from crow_overlay_app.config.characters import OFF
from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.companion.orb import Orb
from crow_overlay_app.ui.companion.orb_store import PreviewStore
from crow_overlay_app.ui.host import AppHost

_INSTANCE = r"Local\InkwingMascotPreview"


def _quit_preview(host: AppHost) -> None:
    """Preserve a pending draft before closing the standalone preview."""
    if host.feedback is not None:
        host.open_feedback()
        messagebox.showinfo(
            "Inkwing", ui("请先处理未关闭的反馈草稿。"), parent=host.feedback.win
        )
        return
    host.root.quit()


def run(folder: Path) -> None:
    """Own a separate Tk loop without hotkeys, watchers or background update checks."""
    win32.enable_dpi_awareness()
    language.initialize([])
    signal, existing = win32.create_event(_INSTANCE)
    if not signal:
        raise OSError("Unable to create the preview signal")
    with ExitStack() as cleanup:
        cleanup.callback(win32.close_handle, signal)
        if existing:
            win32.signal(signal)
            return
        root = tk.Tk(className="InkwingOrbPreview")
        cleanup.callback(root.destroy)
        root.withdraw()
        host = AppHost(root, root.quit)
        cleanup.callback(host.close)

        def choose(skin: str) -> None:
            if skin == OFF:
                _quit_preview(host)
            else:
                orb.apply_skin(skin)
                orb.save()

        store = PreviewStore(folder, choose)
        orb = Orb(host, folder, store, store.skin)
        cleanup.callback(orb.dispose)

        def tick() -> None:
            orb.check_desktop(win32.signalled(signal))
            root.after(240, tick)

        tick()
        root.mainloop()
