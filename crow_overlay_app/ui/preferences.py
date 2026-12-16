"""Menu entries for sound and language preferences shared by both windows."""

import tkinter as tk
from tkinter import messagebox

from crow_overlay_app.config import language, settings
from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import sound


def sound_row(parent: tk.Misc) -> dict:
    """Read once on menu open. Enabling also previews the cue."""
    selected = settings.read_flag(settings.READY_SOUND)

    def toggle() -> None:
        try:
            settings.write_flag(settings.READY_SOUND, not selected)
        except OSError:
            messagebox.showwarning(ui("墨翎"), ui("无法保存提示音设置。"), parent=parent)
            return
        if not selected:
            sound.notify_ready()

    return dict(
        label=ui("完成提示音"), icon="volume", kind="check", selected=selected, command=toggle
    )


def language_row(parent: tk.Misc) -> dict:
    """Keep both language choices readable regardless of the current UI."""
    names = {"system": ui("跟随系统"), "zh": "简体中文", "en": "English"}

    def select(name: str) -> None:
        try:
            settings.write_choice(language.PREFERENCE, name, language.CHOICES)
        except OSError:
            messagebox.showwarning(ui("墨翎"), ui("无法保存语言设置。"), parent=parent)
            return
        messagebox.showinfo(
            "Inkwing · 墨翎",
            "翻译和代码解读窗口下次启动时生效。\nApplies the next time each app starts.",
            parent=parent,
        )

    def rows() -> list[dict]:
        selected = language.preference()
        return [
            dict(
                kind="radio",
                label=label,
                selected=name == selected,
                command=lambda name=name: select(name),
            )
            for name, label in names.items()
        ]

    return dict(
        label="Language / 界面语言",
        kind="cascade",
        detail=names[language.preference()],
        children=rows,
    )
