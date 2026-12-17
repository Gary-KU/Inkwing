"""A Tk snapshot of this process's recent translations. No history is persisted."""

import tkinter as tk
from collections.abc import Callable

from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import win32
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui.core.controls import Button, surface
from crow_overlay_app.ui.core.theme import ThemeTokens, dpi_scale, px, tk_font


def open_history(
    root: tk.Tk,
    session: TranslationSession,
    theme: ThemeTokens,
    copy_text: Callable[[str], str],
) -> tk.Toplevel:
    """Keep list indices stable even while live translations arrive in the session."""
    items = tuple(session.history)
    scale = dpi_scale(root)
    window = tk.Toplevel(root, bg=theme.bg)
    window.title(ui("墨翎  ·  本次翻译"))
    window.geometry(f"{px(480, scale)}x{px(390, scale)}")
    win32.titlebar(window, theme.dark, theme.bg, transient=True)
    window.attributes("-topmost", True)
    window.bind("<Escape>", lambda _: window.destroy())

    def clear() -> None:
        session.history.clear()
        window.destroy()

    head = tk.Frame(window, bg=theme.bg)
    head.pack(fill="x", padx=px(18, scale), pady=px(14, scale))
    tk.Label(
        head,
        text=ui("最近翻译"),
        bg=theme.bg,
        fg=theme.ink,
        font=tk_font(theme.type.summary, True, scale=scale),
    ).pack(side="left")
    Button(
        head,
        ui("清空"),
        clear,
        color=theme.well,
        ink=theme.danger,
        dim=theme.mute,
        hover=theme.danger_bg,
        theme=theme,
        height=30,
        pad=theme.space.md,
        size=theme.type.small,
        radius=theme.radius.notice,
    ).pack(side="right")
    inset = px(theme.space.lg, scale)
    group = surface(
        window,
        theme.paper,
        theme.radius.panel,
        specular=theme.specular,
        fill="both",
        expand=True,
        padx=inset,
    )
    history = tk.Listbox(
        group,
        font=tk_font(theme.type.body, scale=scale),
        bg=theme.paper,
        fg=theme.ink,
        selectbackground=theme.hint,
        selectforeground=theme.accent,
        highlightthickness=0,
        bd=0,
        activestyle="none",
        height=5,
    )
    history.pack(
        fill="both", expand=True, padx=px(theme.space.sm, scale), pady=px(theme.space.xs, scale)
    )
    for _, translation in items:
        history.insert("end", "  " + translation.replace("\n", " ")[:48])
    original = surface(
        window,
        theme.well,
        theme.radius.panel,
        specular=theme.specular,
        fill="x",
        padx=inset,
        pady=px(theme.space.sm, scale),
    )
    preview = tk.Text(
        original,
        height=6,
        bg=theme.well,
        fg=theme.ink,
        wrap="char",
        font=tk_font(theme.type.small, scale=scale),
        relief="flat",
        padx=px(10, scale),
        pady=px(6, scale),
    )
    preview.pack(fill="x", padx=px(theme.space.xs, scale))

    def select(event: tk.Event | None = None) -> None:
        selection = history.curselection()
        preview.configure(state="normal")
        preview.delete("1.0", "end")
        preview.insert("1.0", "\n\n".join(items[selection[0]]) if selection else ui("暂无记录"))
        preview.configure(state="disabled")

    def copy_selected(event: tk.Event) -> None:
        selection = history.curselection()
        if selection:
            copy_text(items[selection[0]][1])

    history.bind("<<ListboxSelect>>", select)
    history.bind("<Double-1>", copy_selected)
    if items:
        history.selection_set(0)
    select()
    tk.Label(
        window,
        text=ui("双击复制译文   ·   仅保留最近 20 条，退出后清空"),
        fg=theme.mute,
        bg=theme.bg,
        font=tk_font(theme.type.caption, scale=scale),
    ).pack(pady=(0, px(10, scale)))
    return window
