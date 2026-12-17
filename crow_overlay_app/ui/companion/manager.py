"""Share one opt-in desktop companion between the two application Tk loops."""

import logging
import tkinter as tk
from tkinter import messagebox
from typing import TYPE_CHECKING

from crow_overlay_app.config import settings
from crow_overlay_app.config.language import ui
from crow_overlay_app.paths import COMPANION_ASSETS
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.companion.orb import Orb
from crow_overlay_app.ui.companion.orb_store import RegistryStore

if TYPE_CHECKING:
    from crow_overlay_app.ui.host import AppHost

_OWNER = r"Local\InkwingDesktopCompanion"


def read_skin() -> str:
    return settings.read_choice(settings.COMPANION, settings.COMPANIONS)


def notify_owner() -> None:
    win32.notify(_OWNER)


class Companion:
    """Only the holder of the named event draws. A disabled host has no timer."""

    def __init__(self, host: "AppHost") -> None:
        self.host, self.root = host, host.root
        self.timer: str | None = None
        self.handle: int | None = None
        self.orb: Orb | None = None

    def choose(self, skin: str) -> None:
        try:
            settings.write_choice(settings.COMPANION, skin, settings.COMPANIONS)
        except OSError:
            messagebox.showwarning(ui("墨翎"), ui("无法保存选项，已保留原来的设置。"),
                                   parent=self.orb.window if self.orb else self.root)
            return
        self.host.companion_changed()

    def refresh(self, skin: str) -> None:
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
            self.orb = Orb(self.host, COMPANION_ASSETS, skin=skin, store=RegistryStore(self.choose))
            self.tick()
        except (OSError, ValueError, tk.TclError):
            self.release()
            logging.exception("Could not start the desktop companion")

    def follow(self) -> None:
        self.timer = None
        if win32.event_exists(_OWNER):
            self.timer = self.root.after(1500, self.follow)
        else:
            self.refresh(read_skin())

    def tick(self) -> None:
        self.timer = None
        if win32.signalled(self.handle):
            self.host.refresh()
        if self.orb:
            self.orb.check_desktop()
            self.timer = self.root.after(240, self.tick)

    def release(self) -> None:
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

    def close(self) -> None:
        self.release()
