"""Own process startup, the Tk event loop and ordered desktop shutdown."""

import sys
import tkinter as tk

from crow_overlay_app.config import view_modes
from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import shortcut, win32
from crow_overlay_app.platform.hotkeys import StartupSignal
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate import saved
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.translate.workers import WorkerPool
from crow_overlay_app.ui.overlay import projection
from crow_overlay_app.ui.overlay.controller import OverlayController


def run(app: OverlayController, signal: StartupSignal | None = None, *, quiet: bool = False) -> int:
    """Own all Tk callbacks and release desktop resources even on startup failure."""
    try:
        app.apply_theme(app.palette.name)
        app.host.observe(app.appearance, app.refresh_appearance)
        if signal is not None:
            if not app.start_hotkeys():
                if quiet:
                    return 2
                from tkinter import messagebox

                messagebox.showerror(
                    ui("墨翎"), ui("快捷键被占用，请检查 Alt + X 和 Alt + Shift + X。")
                )
                return 2
            app.check_event(signal)
            if not quiet:
                app.home()
                app.root.after(6500, app.hide_home)
            app.host.start()
        app.workers.start()
        app.poll_keys()
        app.root.mainloop()
        return 0
    finally:
        app.host.close()
        app.surface.release_selection()
        app.card.quiet()
        if app.hotkeys:
            app.hotkeys.close()
        if app.translator_settings is not None:
            app.translator_settings.close()
        app.workers.close()
        app.captures.release()
        # The app owns the Tcl interpreter. Drop delayed UI work before teardown.
        for timer in app.root.tk.splitlist(app.root.tk.call("after", "info")):
            app.root.tk.call("after", "cancel", timer)
        app.root.destroy()


def main() -> int:
    """Launch one desktop translator per Windows session."""
    win32.enable_dpi_awareness()
    quiet = "--startup" in sys.argv
    signal = StartupSignal(notify_existing=not quiet)
    try:
        if not signal.owner:
            return 0
        root = tk.Tk()
        root.withdraw()
        workers = WorkerPool(projection.render)
        workers.service = saved.load()
        app = OverlayController(
            root,
            captures=shortcut.captures,
            session=TranslationSession(tr.load_engine(), view_modes.preferred()),
            workers=workers,
        )
        return run(app, signal, quiet=quiet)
    finally:
        signal.close()
