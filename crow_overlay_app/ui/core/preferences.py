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

    return dict(label="完成提示音", icon="volume", kind="check", selected=selected, command=toggle)


def language_row(parent: tk.Misc) -> dict:
    """Keep native language names readable regardless of the current UI."""
    names = {"system": "跟随系统", **language.NAMES}

    def select(name: str) -> None:
        try:
            settings.write_choice(language.PREFERENCE, name, language.CHOICES)
        except OSError:
            messagebox.showwarning(ui("墨翎"), ui("无法保存语言设置。"), parent=parent)
            return
        messagebox.showinfo(
            "Inkwing",
            language.localized(
                language.system_language() if name == "system" else name,
                "语言更改将在下次打开墨翎时生效。",
            ),
            parent=parent,
        )

    def rows() -> list[dict]:
        selected = language.preference()
        return [
            dict(
                kind="radio",
                label=label,
                literal=name != "system",
                selected=name == selected,
                command=lambda name=name: select(name),
            )
            for name, label in names.items()
        ]

    preference = language.preference()
    return dict(
        label="界面语言", icon="language",
        kind="cascade",
        detail=names[preference],
        detail_literal=preference != "system",
        children=rows,
    )
