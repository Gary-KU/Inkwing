"""Reader menu commands and Tk event callbacks. No widget construction or polling loop."""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING

from crow_overlay_app.config.language import ui
from crow_overlay_app.config.providers import CLI_DEFAULT, PRESETS
from crow_overlay_app.platform import shortcut
from crow_overlay_app.ui.core.preferences import language_row, sound_row
from crow_overlay_app.ui.core.theme import THEMES
from crow_overlay_app.ui.dialogs.updater import support_row

if TYPE_CHECKING:
    from crow_overlay_app.ui.core.controls import Button
    from crow_overlay_app.ui.reader.window import CodeReaderWindow

VIEWS = (ui("源代码"), ui("中文注释"))
KEY_CHECK_SECONDS = 0.3


class ReaderActions:
    """Bind one reader's controls to its controller on the owning Tk thread."""

    def __init__(self, window: CodeReaderWindow) -> None:
        self.window = window
        self._shortcut_since = time.monotonic()
        self._next_key_check = 0.0
        self._key_activity = False
        self.last_key: tuple[bool, bool, bool] | None = None
        self._prior_status = ""
        self._shown_hint: str | None = None

    def _open_menu(self, button: Button, rows: list[dict]) -> None:
        """Anchor the menu using current screen coordinates and scaled spacing."""
        window = self.window
        window.theme_menu.open(
            rows,
            window.theme,
            button.winfo_rootx(),
            button.winfo_rooty() + button.winfo_height() + window.size(window.t.space.xs),
        )

    def appearance_menu(self) -> None:
        """Read preferences at open time, including changes made by the other app."""
        window = self.window
        rows = [
            dict(
                kind="radio",
                label=name,
                icon="swatch",
                selected=name == window.theme,
                command=partial(window.switch_theme, name, save=True),
            )
            for name in THEMES
        ]
        rows.extend(
            (
                dict(kind="separator"),
                language_row(window.root),
                support_row(window.host),
                dict(kind="separator"),
                sound_row(window.root),
            )
        )
        self._open_menu(window.theme_button, rows)

    def _providers(self) -> list[dict]:
        return [
            dict(
                kind="command",
                label=provider,
                command=partial(self.window.configure_service, provider),
            )
            for provider in PRESETS
        ]

    def model_menu(self) -> None:
        """Reuse an open settings dialog and treat custom model IDs as literal text."""
        window = self.window
        if window.settings:
            window.show()
            return
        rows = [
            dict(
                kind="radio",
                label=name,
                literal=name != CLI_DEFAULT,
                selected=name == window.model_name,
                command=partial(window.controller.select_model, name),
            )
            for name in window.controller.available_models()
            if name
        ]
        if rows:
            rows.append(dict(kind="separator"))
        rows.extend(
            (
                dict(kind="cascade", label="切换提供商", icon="swap", children=self._providers),
                dict(label="模型设置…", icon="settings", command=window.configure_service),
            )
        )
        self._open_menu(window.model_btn, rows)

    def tools(self) -> tuple[tuple[str, str, Callable[[], object]], ...]:
        """Resolve editor callbacks on click. The toolbar is built before the editor."""
        window = self.window
        return (
            ("crop", ui("框选代码"), window.controller.capture),
            ("paste", ui("粘贴代码"), lambda: window.editor.paste()),
            ("copy", ui("复制当前文本"), lambda: window.editor.copy_text()),
            ("clear", ui("清空代码"), lambda: window.editor.clear()),
        )

    def switch_view(self, value: str) -> None:
        """Keep the selected tab in sync when notes are unavailable or work is active."""
        window = self.window
        if window.controller.job or (value == VIEWS[1] and not window.editor.result):
            window.tabs.set(VIEWS[int(window.viewing)])
            if not window.controller.job:
                window.set_status(ui("点击「生成注释」后可查看中文注释。"))
            return
        window.editor.view(value == VIEWS[1])

    def bind_hint(self, button: Button, caption: str) -> None:
        """Restore the previous hint only if a later status has not replaced it."""
        window = self.window

        def enter(event: tk.Event) -> None:
            if window.controller.job or button.disabled:
                return
            self._prior_status = window.status["text"]
            self._shown_hint = caption
            window.set_status(caption)

        def leave(event: tk.Event) -> None:
            if window.status["text"] == caption and self._shown_hint == caption:
                window.set_status(self._prior_status)
            self._shown_hint = None

        for event in ("<Enter>", "<FocusIn>"):
            button.bind(event, enter, add="+")
        for event in ("<Leave>", "<FocusOut>"):
            button.bind(event, leave, add="+")

    def opacity(self, value: int) -> None:
        self.window.root.attributes("-alpha", int(value) / 100)
        self.window.opacity_label.configure(text=ui("不透明度 {0}%", int(value)))

    def escape(self, event: tk.Event) -> str:
        """Cancel active work or selection before minimizing an idle reader."""
        controller = self.window.controller
        if controller.job:
            controller.generate()
        elif controller.selection:
            controller.end_selection()
        else:
            self.window.root.iconify()
        return "break"

    def toggle_key(self) -> None:
        """Update the shared preference and immediately refresh registration feedback."""
        try:
            shortcut.set_enabled(not shortcut.enabled())
        except OSError:
            self.window.set_status(ui("无法保存快捷键偏好。"))
            return
        self._shortcut_since = time.monotonic()
        self.sync_key(force=True)

    def activated(self, event: tk.Event) -> None:
        if event.widget is self.window.root:
            self._next_key_check = 0.0
            self.sync_key()

    @property
    def key_active(self) -> bool:
        """Repaint the shortcut with its last known state without a native query."""
        return bool(self.last_key and self.last_key[1])

    def sync_key(self, force: bool = False) -> None:
        """Throttle registry and kernel queries except on user or activity changes."""
        window = self.window
        now = time.monotonic()
        activity = window.controller.active
        if not force and activity == self._key_activity and now < self._next_key_check:
            return
        self._key_activity = activity
        self._next_key_check = now + KEY_CHECK_SECONDS
        enabled = shortcut.enabled()
        active = enabled and window.controller.hotkey.active()
        pending = enabled and not active and now - self._shortcut_since < 0.8
        state = enabled, active, pending
        if not force and state == self.last_key:
            return
        previous, self.last_key = self.last_key, state
        text = "Alt + C" if active or not enabled else ui("注册中") if pending else ui("已占用")
        window.key_btn.configure(text=text, switch=active, fg=window.ink if active else window.mute)
        if enabled and not active and not pending:
            window.set_status(ui("Alt + C 被占用，释放后会自动重试。"))
        elif not window.controller.job and (force or (previous and previous[1] != active)):
            window.set_status(
                ui("Alt + C 已启用，翻译或解读运行时可用。")
                if active
                else ui("正在注册 Alt + C…")
                if pending
                else ui("Alt + C 已关闭。")
            )
