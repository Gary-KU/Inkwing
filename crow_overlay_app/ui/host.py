"""Own one Tk thread's shared services, dialogs and preference subscriptions."""

import tkinter as tk
from collections.abc import Callable
from contextlib import ExitStack

from crow_overlay_app.ui.core.appearance import ThemeWatch, watch_theme
from crow_overlay_app.ui.companion.manager import Companion, notify_owner, read_skin
from crow_overlay_app.ui.dialogs.feedback import Feedback
from crow_overlay_app.ui.dialogs.updater import Updates, support_row
from crow_overlay_app.ui.dialogs.welcome import Choices, Welcome
from crow_overlay_app.updates import jobs


class AppHost:
    """Bind services explicitly. The caller retains ownership of the Tcl interpreter."""

    def __init__(
        self,
        root: tk.Tk,
        quit_app: Callable[[], None],
        *,
        reader: bool = False,
        busy: Callable[[], bool] = lambda: False,
    ) -> None:
        self.root = root
        self.reader = reader
        self.watch: ThemeWatch | None = None
        self.companion: Companion | None = None
        self.welcome: Welcome | None = None
        self.feedback: Feedback | None = None
        self.updates = Updates(
            root, quit_app, reader=reader, busy=busy,
            has_feedback=lambda: self.feedback is not None, on_toggle=self._daily_changed,
        )
        self.closed = False

    def observe(self, theme: str, apply: Callable[[str], None]) -> None:
        """Share one HKCU notification across appearance, updates and the companion."""
        if self.watch is None and not self.closed:
            self.watch = watch_theme(self.root, apply, theme)
            self.watch.subscribe(jobs.enabled, self.updates.preferences_changed, jobs.enabled())

    def start(self, *, defer_companion: bool = False) -> None:
        """Capture-only readers defer the badge until their first visible map."""
        if self.closed:
            return
        self.updates.start()
        if not defer_companion:
            self.attach_companion()

    def attach_companion(self) -> None:
        if self.closed or self.companion is not None or self.watch is None:
            return
        self.companion = Companion(self)
        skin = read_skin()
        self.watch.subscribe(read_skin, self.companion.refresh, skin)
        self.companion.refresh(skin)

    def companion_changed(self) -> None:
        """Apply a committed local choice immediately and wake a peer holding the badge."""
        if self.companion is None or not self.companion.handle:
            notify_owner()
        self.refresh()

    def refresh(self) -> None:
        if self.watch is not None:
            self.watch.refresh()

    def _daily_changed(self, enabled: bool) -> None:
        if self.watch is not None:
            self.watch.refresh()
        else:
            self.updates.preferences_changed(enabled)

    def update_row(self) -> dict:
        return support_row(self, compact=True)

    def open_feedback(self) -> None:
        if self.closed:
            return
        if self.feedback is None:
            self.feedback = Feedback(self.root, self._feedback_closed)
        self.feedback.show()

    def _feedback_closed(self) -> None:
        self.feedback = None

    def open_welcome(self) -> None:
        if self.closed:
            return
        if self.welcome is None:
            win = tk.Toplevel(self.root, class_="InkwingWelcome")
            win.withdraw()
            self.welcome = Welcome(
                win, reader=self.reader, saved=self._saved, on_close=self._welcome_closed
            )
        self.welcome.show()

    def _welcome_closed(self) -> None:
        self.welcome = None

    def _saved(self, original: Choices, saved: Choices) -> None:
        if saved.daily != original.daily:
            self._daily_changed(saved.daily)
        if saved.companion != original.companion:
            self.companion_changed()
        elif saved.appearance != original.appearance:
            self.refresh()

    def close(self) -> None:
        """Stop delivery before releasing native ownership, jobs and child windows."""
        if self.closed:
            return
        self.closed = True
        with ExitStack() as stack:
            if self.feedback is not None:
                stack.callback(self.feedback.close)
            if self.welcome is not None:
                stack.callback(self.welcome.close)
            stack.callback(self.updates.close)
            if self.companion is not None:
                stack.callback(self.companion.close)
                self.companion = None
            if self.watch is not None:
                stack.callback(self.watch.close)
                self.watch = None
