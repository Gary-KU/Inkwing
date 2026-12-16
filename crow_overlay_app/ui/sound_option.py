"""A shared, per-user completion sound option in both applications."""

import tkinter as tk
from tkinter import messagebox

from crow_overlay_app.config import settings
from crow_overlay_app.platform import sound


def sound_row(parent: tk.Misc) -> dict:
    """Read once on menu open. Enabling also previews the cue."""
    selected = settings.read_flag(settings.READY_SOUND)

    def toggle() -> None:
        try:
            settings.write_flag(settings.READY_SOUND, not selected)
        except OSError:
            messagebox.showwarning("小乌鸦", "无法保存提示音设置。", parent=parent)
            return
        if not selected:
            sound.notify_ready()

    return dict(label="完成提示音", icon="volume", kind="check", selected=selected, command=toggle)
