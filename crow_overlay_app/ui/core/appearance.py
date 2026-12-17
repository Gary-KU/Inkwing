"""Deliver HKCU appearance changes on the owning Tk thread."""

import tkinter as tk
import winreg
from collections.abc import Callable
from ctypes import wintypes as wt
from typing import TypeVar

from crow_overlay_app.config.settings import REGISTRY_PATH
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core.theme import theme_name

REG_NOTIFY_CHANGE_LAST_SET = 4
T = TypeVar("T")
_notify = win32.bind(
    "advapi32",
    "RegNotifyChangeKeyValue",
    wt.LONG,
    wt.HKEY,
    wt.BOOL,
    wt.DWORD,
    wt.HANDLE,
    wt.BOOL,
)


class ThemeWatch:
    """One asynchronous native notification per root, with no worker or registry writes."""

    def __init__(self, root: tk.Misc, callback: Callable[[str], None], initial: str) -> None:
        self.root = root
        self._listeners: list[Callable[[], None]] = []
        self.subscribe(theme_name, callback, initial)
        self.key = self.event = self.timer = None
        self._arm()
        self._tick(first=True)

    def subscribe(
        self, read: Callable[[], T], changed: Callable[[T], None], initial: T
    ) -> Callable[[], None]:
        """Deliver only value changes. Writers may refresh before the native event arrives."""
        previous = initial

        def sample() -> None:
            nonlocal previous
            value = read()
            if previous != value:
                previous = value
                changed(value)

        def unsubscribe() -> None:
            if sample in self._listeners:
                self._listeners.remove(sample)

        self._listeners.append(sample)
        return unsubscribe

    def refresh(self) -> None:
        """Take one snapshot per subscription on the Tk thread."""
        for sample in tuple(self._listeners):
            if sample in self._listeners:
                sample()

    def _arm(self) -> None:
        try:
            if self.key is None:
                self.key = winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER, REGISTRY_PATH, 0, winreg.KEY_NOTIFY
                )
                self.event, _ = win32.create_event(None)
            if not self.event or _notify(
                int(self.key), False, REG_NOTIFY_CHANGE_LAST_SET, self.event, True
            ):
                self._release()
        except OSError:
            self._release()

    def _tick(self, first: bool = False) -> None:
        # The preference key might not exist until a user saves their first setting.
        changed = not self.event or win32.signalled(self.event)
        if changed:
            self._arm()
        self.timer = self.root.after(240 if self.event else 2500, self._tick)
        if first or changed:
            self.refresh()

    def _release(self) -> None:
        if self.key is not None:
            self.key.Close()
            self.key = None
        if self.event:
            win32.close_handle(self.event)
            self.event = None

    def close(self) -> None:
        self._listeners.clear()
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self._release()


def watch_theme(root: tk.Misc, callback: Callable[[str], None], initial: str) -> ThemeWatch:
    return ThemeWatch(root, callback, initial)
