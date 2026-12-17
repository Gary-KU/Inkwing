"""Share one opt-in desktop companion between the two application Tk loops."""

import logging
import tkinter as tk
from tkinter import messagebox

from crow_overlay_app.config import settings
from crow_overlay_app.config.language import ui
from crow_overlay_app.paths import COMPANION_ASSETS
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.orb import Orb

_OWNER = r"Local\InkwingDesktopCompanion"
_CHANGED = "<<InkwingCompanionChanged>>"


class Companion:
    """Only the holder of the named event draws. A disabled host has no timer."""

    def __init__(self, root, watch):
        self.root, self.watch = root, watch
        self.timer = self.handle = self.orb = None
        self.binding = root.bind(_CHANGED, self.changed, add="+")
        # Reuse the existing registry notification for changes from a peer.
        watch.preferences_changed = self.refresh
        self.refresh()

    def changed(self, event):
        if not self.handle:
            win32.notify(_OWNER)
        self.refresh()

    def choose(self, skin):
        try:
            settings.write_choice(settings.COMPANION, skin, settings.COMPANIONS)
        except OSError:
            messagebox.showwarning(ui("墨翎"), ui("无法保存选项，已保留原来的设置。"),
                                   parent=self.orb.window)
            return
        self.refresh()

    def refresh(self):
        skin = settings.read_choice(settings.COMPANION, settings.COMPANIONS)
        if skin == "off":
            self.release()
            return
        if self.orb:
            if skin != self.orb.skin:
                self.orb.apply_skin(skin)
            return
        if self.timer is not None:
            return
        handle, existing = win32.create_event(_OWNER)
        if not handle:
            return
        if existing:
            # Never hold another process's event open. Closing the owner
            # releases its name, so a remaining window can take over.
            win32.close_handle(handle)
            self.timer = self.root.after(1500, self.follow)
            return
        self.handle = handle
        try:
            self.orb = Orb(self.root, COMPANION_ASSETS, skin=skin, on_choice=self.choose)
            self.tick()
        except (OSError, ValueError, tk.TclError):
            self.release()
            logging.exception("Could not start the desktop companion")

    def follow(self):
        self.timer = None
        if win32.event_exists(_OWNER):
            self.timer = self.root.after(1500, self.follow)
        else:
            self.refresh()

    def tick(self):
        self.timer = None
        if win32.signalled(self.handle):
            self.refresh()
        if self.orb:
            self.orb.check_desktop()
            self.timer = self.root.after(240, self.tick)

    def release(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        try:
            if self.orb:
                self.orb.dispose()
                self.orb = None
        finally:
            if self.handle:
                win32.close_handle(self.handle)
                self.handle = None

    def close(self):
        self.watch.preferences_changed = None
        if self.binding:
            self.root.unbind(_CHANGED, self.binding)
            self.binding = None
        self.release()


def attach(root, watch):
    return Companion(root, watch)
