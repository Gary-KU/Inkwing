"""Own process startup, the Tk event loop and ordered desktop shutdown."""

import sys
import tkinter as tk
from tkinter import ttk

from inkwing.config import view_modes
from inkwing.paths import ICON
from inkwing.config.language import ui
from inkwing.platform import shortcut, win32
from inkwing.platform.hotkeys import StartupSignal
from inkwing.translate import engine as tr
from inkwing.translate import saved
from inkwing.translate.session import TranslationSession
from inkwing.translate.workers import WorkerPool
from inkwing.ui.overlay import projection
from inkwing.ui.overlay.controller import OverlayController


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
        if app.settings_dialog is not None:
            app.settings_dialog.close()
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
        # Use a solid, themeable combobox field and the product icon on new dialogs.
        ttk.Style(root).theme_use("clam")
        if ICON.is_file():
            root.iconbitmap(default=str(ICON))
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
