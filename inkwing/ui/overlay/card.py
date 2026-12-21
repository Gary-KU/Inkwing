"""Result card, clipboard, and speech on the Tk thread. Placement belongs to the host."""

import os
import re
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from typing import Protocol

from PIL import ImageTk

from inkwing.config.language import ui
from inkwing.platform import win32
from inkwing.translate.engine import display_name
from inkwing.translate.session import TranslationSession
from inkwing.translate.workers import OPTIONS
from inkwing.ui.core.theme import ThemeTokens, dpi_scale, font, px, tk_font
from inkwing.ui.core.toolbar_art import card_icon
from inkwing.ui.overlay.history import open_history
from inkwing.ui.overlay.placement import floating_window


class CardActions(Protocol):
    """The controller owns gestures, session commands and cross-window coordination."""

    def grab(self, event: tk.Event) -> str | None: ...
    def move(self, event: tk.Event) -> str | None: ...
    def release(self, event: tk.Event) -> str | None: ...
    def compare(self) -> None: ...
    def view_menu(self) -> None: ...
    def term_menu(self, event: tk.Event, text: str, *, source: bool) -> str: ...
    def engine_popup(self) -> None: ...
    def stop(self) -> None: ...
    def adjust_selection(self, event: tk.Event | None = None) -> str: ...
    def pin(self) -> None: ...
    def peek(self, on: bool) -> str | None: ...
    def paint(self) -> None: ...
    def card_width(self) -> int: ...
    def place_card(self, width: int, height: int) -> None: ...
    def can_focus_card(self) -> bool: ...


# Only the fixed script is passed as a command. Translated text travels on stdin.
_SPEAK = """[Console]::InputEncoding=[Text.Encoding]::UTF8
$t=[Console]::In.ReadToEnd()
$v=New-Object -ComObject SAPI.SpVoice
$lang=if($t -match '[一-鿿]'){'804'}else{'409'}
$voices=$v.GetVoices("Language=$lang")
if($voices.Count){$v.Voice=$voices.Item(0)}
[void]$v.Speak($t,16)"""


class ResultCardView:
    """Own the card widgets and transient history without modifying translation state."""

    def __init__(
        self,
        root: tk.Tk,
        session: TranslationSession,
        palette: ThemeTokens,
        actions: CardActions,
    ) -> None:
        self.root = root
        self.session = session
        self.actions = actions
        self._palette = palette
        self.notice: str = ""
        self._tip_job: str | None = None
        self._fade_job: str | None = None
        self._speech: subprocess.Popen[bytes] | None = None
        self._history: tk.Toplevel | None = None
        self._clips: dict[tk.Misc, tuple[int, int, int]] = {}
        self._images: dict[str, ImageTk.PhotoImage] = {}
        self._buttons: list[tk.Label] = []
        self._icons: dict[str, tk.Label] = {}
        self._selecting = False
        self._showing: bool | None = None
        self._pinned: bool | None = None
        self.window: tk.Toplevel = floating_window(root)
        self.window.attributes("-transparentcolor", "")
        self.window.attributes("-alpha", palette.overlay_alpha)
        scale = dpi_scale(root)
        self._box = tk.Frame(self.window)
        self._box.pack(fill="both", expand=True, pady=(1, 0))
        self._header = tk.Frame(self._box)
        self._header.pack(fill="x", padx=px(11, scale), pady=(px(4, scale), px(3, scale)))
        self._title = tk.Label(self._header, text=ui("译文"), bd=0, padx=px(3, scale))
        self._title.pack(side="left")
        self._divider = tk.Frame(self._box, height=1)
        self._divider.pack(fill="x", padx=px(15, scale))
        self._preview = tk.Label(self._box, anchor="w", bd=0, padx=px(11, scale), pady=1)
        self._footer = tk.Frame(self._box)
        self._footer.pack(
            side="bottom", fill="x", padx=px(9, scale), pady=(px(3, scale), px(4, scale))
        )
        self._metric = tk.Label(self._footer)
        self._metric.pack(side="right", padx=px(4, scale))
        self._panel = tk.Frame(self._box)
        self._panel.pack(fill="both", expand=True, padx=px(10, scale), pady=(px(5, scale), 0))
        self._body = tk.Text(
            self._panel,
            bd=0,
            highlightthickness=0,
            wrap="char",
            spacing3=px(3, scale),
            padx=px(11, scale),
            pady=px(5, scale),
            width=1,
            height=1,
        )
        self._body.pack(fill="both", expand=True)
        self._build_buttons(scale)
        self._bind_card()
        self.apply_theme(palette)

    def _build_buttons(self, scale: float) -> None:
        for text, command in (
            (ui("原文"), self.actions.compare),
            (ui("显示模式"), self.actions.view_menu),
            (ui("最近翻译"), self.recent),
            ("", self.actions.engine_popup),
        ):
            button = tk.Label(
                self._footer, text=text, cursor="hand2", padx=px(5, scale), pady=px(4, scale), bd=0
            )
            button.pack(side="left", padx=px(2, scale))
            self._buttons.append(button)
            button.bind("<Button-1>", lambda _, invoke=command: invoke())
            button.bind("<Enter>", lambda e: e.widget.configure(bg=self._palette.hover))
            button.bind("<Leave>", lambda e: e.widget.configure(bg=self._palette.bg))
        self.set_engine(self.session.engine)
        for name, command in (
            ("close", self.actions.stop),
            ("copy", self.copy_text),
            ("pin", self.actions.pin),
            ("voice", self._speak),
        ):
            button = tk.Label(self._header, bd=0, padx=0, pady=0, cursor="hand2")
            button.pack(side="right", padx=px(3, scale))
            self._icons[name] = button
            button.bind("<Button-1>", lambda _, invoke=command: invoke())
            button.bind("<Enter>", lambda _, key=name: self._paint_icon(key, True))
            button.bind("<Leave>", lambda _, key=name: self._paint_icon(key))

    def _bind_card(self) -> None:
        """Bind only draggable surfaces. Buttons must never start a window drag."""
        gestures = ("<ButtonPress-1>", "<B1-Motion>", "<ButtonRelease-1>")
        for widget in (
            self._box,
            self._header,
            self._title,
            self._metric,
            self._body,
            self._preview,
            self._panel,
            self._divider,
            self._footer,
        ):
            widget.configure(cursor="fleur")
            for sequence in gestures:
                widget.bind(sequence, self._drag)
        for sequence in gestures:
            # The toplevel bindtag also sees events from its children.
            self.window.bind(sequence, lambda e: self._drag(e) if e.widget is self.window else None)
        for widget in (self._preview, self._panel):
            widget.bind("<Configure>", self._clip_panel)
        self._body.bind("<Double-Button-1>", lambda _: self.copy_text())
        self._body.bind("<ButtonRelease-3>", self._selected_menu)
        self.window.bind("<ButtonRelease-3>", self.actions.adjust_selection)
        self.window.bind("<KeyPress-space>", lambda _: self.actions.peek(True))
        self.window.bind("<KeyRelease-space>", lambda _: self.actions.peek(False))
        self.window.bind("<FocusOut>", lambda _: self.actions.peek(False))

    def _selected_menu(self, event: tk.Event) -> str | None:
        """Open the glossary menu on selected glyphs. Let other clicks reach the card."""
        body = self._body
        index = body.index(f"@{event.x},{event.y}")
        if "sel" not in body.tag_names(index):
            return None
        # Tk maps padding and empty line tails to the nearest character.
        box = body.bbox(index)
        if not box:
            return None
        x, y, width, height = box
        if not (x <= event.x < x + width and y <= event.y < y + height):
            return None
        text = body.get("sel.first", "sel.last").strip()
        if not text:
            return None
        source = not self.session.show or not self.session.answer or self.session.showing_ocr
        return self.actions.term_menu(event, text, source=source)

    def _drag(self, event: tk.Event) -> str | None:
        """Leave a Shift drag to the Text class for the whole selection gesture."""
        if event.type == tk.EventType.ButtonPress:
            self._selecting = self.is_body(event.widget) and bool(event.state & 1)
            if self._selecting:
                # Start a fresh native selection. Shift-click normally extends the old anchor.
                self._body.tk.call("tk::TextButton1", self._body, event.x, event.y)
                self._body.tag_remove("sel", "1.0", "end")
                return "break"
        if self._selecting:
            return None
        if event.type == tk.EventType.ButtonPress:
            return self.actions.grab(event)
        if event.type == tk.EventType.Motion:
            return self.actions.move(event)
        return self.actions.release(event)

    def _clip_panel(self, event: tk.Event) -> None:
        if event.width < 2 or event.height < 2:
            return
        diameter = px(self._palette.radius.button * 2, dpi_scale(self.root))
        shape = event.width, event.height, diameter
        if self._clips.get(event.widget) != shape:
            self._clips[event.widget] = shape
            win32.round_region(event.widget.winfo_id(), *shape)

    def apply_theme(self, palette: ThemeTokens) -> None:
        """Retint existing widgets without changing the displayed text or focus."""
        self._palette = palette
        scale = dpi_scale(self.root)
        self.window.configure(bg=palette.specular)
        if self.visible():
            self.window.attributes("-alpha", palette.reader_alpha / 100)
        for widget in (self._box, self._header, self._metric, self._title, self._footer):
            widget.configure(bg=palette.bg)
        self._divider.configure(bg=palette.specular)
        self._title.configure(fg=palette.ink, font=tk_font(palette.type.body, True, scale=scale))
        self._metric.configure(fg=palette.mute, font=tk_font(palette.type.caption, scale=scale))
        self._preview.configure(
            fg=palette.mute, bg=palette.bg, font=tk_font(palette.type.small, scale=scale)
        )
        self._panel.configure(bg=palette.paper)
        self._body.configure(
            bg=palette.paper,
            fg=palette.ink,
            font=tk_font(palette.type.summary, scale=scale),
            selectbackground=palette.active,
            selectforeground=palette.on_primary,
        )
        for button in self._buttons:
            button.configure(
                bg=palette.bg, fg=palette.accent, font=tk_font(palette.type.caption, scale=scale)
            )
        for name in self._icons:
            self._paint_icon(name)
        self.sync_controls()

    def _paint_icon(self, name: str, over: bool = False) -> None:
        theme = self._palette
        selected = name == "pin" and self.session.locked
        if name == "pin":
            self._pinned = self.session.locked
        fill = theme.hover if over or selected else theme.bg
        color = theme.accent if over or selected else theme.ink
        if name == "close" and over:
            color, fill = theme.danger, theme.danger_bg
        self._images[name] = card_icon(name, color, fill, dpi_scale(self.root))
        self._icons[name].configure(image=self._images[name], bg=fill)

    def sync_controls(self) -> None:
        """Refresh only changes to the comparison label and pin indicator."""
        if self._showing != self.session.show:
            self._buttons[0].configure(text=ui("原文") if self.session.show else ui("译文"))
            self._showing = self.session.show
        if self._pinned != self.session.locked:
            self._paint_icon("pin")

    def set_engine(self, name: str, *other_sources: str) -> None:
        """Keep the footer compact; the engine menu can show all result sources."""
        caption = ui(display_name(name))
        if other_sources:
            caption += f" +{len(other_sources)}"
        self._buttons[3].configure(text=ui("引擎 · ") + caption)

    def button_anchor(self, index: int) -> tuple[int, int]:
        """Return the screen coordinate immediately below a footer menu button."""
        button = self._buttons[index]
        return button.winfo_rootx(), button.winfo_rooty() + button.winfo_height() + 5

    def is_body(self, widget: tk.Misc) -> bool:
        """Identify the selectable text without exposing the underlying widget."""
        return widget is self._body

    def content_sizes(self) -> tuple[int, int]:
        """Return the actual body and footer heights in physical pixels."""
        return self._body.winfo_height(), self._footer.winfo_height()

    def text(self) -> str:
        """Read the currently displayed side, including a temporary original preview."""
        return self._body.get("1.0", "end-1c")

    def visible(self) -> bool:
        """Report whether Tk has mapped the card."""
        return bool(self.window.winfo_ismapped())

    def hide(self) -> None:
        """Withdraw the card without interrupting an independent history window."""
        if self._fade_job is not None:
            self.root.after_cancel(self._fade_job)
            self._fade_job = None
        self.window.withdraw()

    def _fade(self, step: int = 0) -> None:
        self._fade_job = None
        if not self.visible():
            return
        self.window.attributes("-alpha", (0.76, 0.86, 0.94, self._palette.overlay_alpha)[step])
        if step < 3:
            self._fade_job = self.root.after(22, self._fade, step + 1)

    def show_tip(self, text: str = "") -> None:
        """Temporarily replace timing text and notify a compact toolbar of the change."""
        if self._tip_job is not None:
            self.root.after_cancel(self._tip_job)
        self.notice = text
        self._metric.configure(text=text or f"{self.session.elapsed:.2f} s")
        self._tip_job = self.root.after(1300, self.show_tip) if text else None
        if self.session.compact:
            self.actions.paint()

    def copy_text(self, txt: str | None = None) -> str:
        """Copy a supplied translation or the side visible in the card."""
        value = txt if txt is not None else self.text()
        if value:
            self.root.clipboard_clear()
            self.root.clipboard_append(value)
            self.show_tip(ui("已复制 ✓"))
        return "break"

    def quiet(self) -> None:
        """Stop only this card's speech process."""
        if self._speech and self._speech.poll() is None:
            self._speech.terminate()
        self._speech = None

    def _speak(self) -> None:
        if self._speech and self._speech.poll() is None:
            self.quiet()
            self.show_tip(ui("朗读已停止"))
            return
        content = self.text()
        if not content:
            return
        host = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        self._speech = subprocess.Popen(
            [str(host), "-NoProfile", "-NonInteractive", "-Command", _SPEAK],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        # Only the pipe write and wait run off the Tk thread.
        threading.Thread(
            target=self._speech.communicate, args=(content.encode("utf8"),), daemon=True
        ).start()
        self.show_tip(ui("再点一次停止"))

    def history_visible(self) -> bool:
        """Keep dismiss-on-click paused until the history popup is closed."""
        return self._history is not None and bool(self._history.winfo_exists())

    def close_history(self) -> None:
        """Close the history window without clearing session data."""
        if self._history is not None and self._history.winfo_exists():
            self._history.destroy()
        self._history = None

    def recent(self) -> None:
        """Keep at most one history popup per translation window."""
        if self._history is not None and self._history.winfo_exists():
            self._history.lift()
            return
        self._history = open_history(self.root, self.session, self._palette, self.copy_text)

    def _source_preview(self, width: int, scale: float) -> str:
        session = self.session
        if not session.show or not session.answer or session.showing_ocr:
            return ""
        source = "  ".join(session.original.splitlines()).strip()[:140]
        face = font(px(self._palette.type.small, scale))
        if len(source) < 140 and face.getlength(source) <= width:
            return source
        lower, upper = 0, len(source)
        while lower < upper:
            middle = (lower + upper + 1) // 2
            if face.getlength(source[:middle] + "…") <= width:
                lower = middle
            else:
                upper = middle - 1
        return source[:lower].rstrip() + "…"

    def _layout_controls(self, scale: float) -> None:
        original, mode, history, _ = self._buttons
        if self.session.showing_ocr:
            original.pack_forget()
        elif not original.winfo_manager():
            first = mode if mode.winfo_manager() else history
            original.pack(side="left", before=first, padx=px(2, scale))
        if self.session.compact:
            self._buttons[1].pack_forget()
            for name in ("close", "copy"):
                self._icons[name].pack_forget()
        elif not self._buttons[1].winfo_manager():
            self._buttons[1].pack(side="left", before=self._buttons[2], padx=px(2, scale))
            for name in ("close", "copy"):
                self._icons[name].pack(side="right", before=self._icons["pin"], padx=px(3, scale))

    def _heading(self, heading: str) -> str:
        if heading != ui("译文"):
            return heading
        if self.session.showing_ocr:
            return ui("离线识别")
        if self.session.direction:
            return ui(OPTIONS[self.session.direction][0])
        original = self.session.original
        if len(re.findall("[一-鿿]", original)) > len(re.findall("[A-Za-z]", original)):
            return ui("中文 → 英文")
        return ui("自动 → 中文")

    def draw_card(self, text: str, heading: str) -> None:
        """Measure text at the current DPI and let the controller place the window pair."""
        if not self.session.region or not text:
            self.hide()
            return
        theme = self._palette
        size = theme.type.summary
        scale = dpi_scale(self.root)
        typeface = font(px(size, scale))
        spans = [typeface.getlength(line[:256]) for line in text.splitlines()]
        width = max(
            self.actions.card_width(),
            min(px(theme.size.card_width, scale), int(max(spans, default=0)) + px(48, scale)),
        )
        available = max(1, width - px(46, scale))
        count = sum(1 + int(span / available) for span in spans)
        source = self._source_preview(available, scale)
        if source:
            self._preview.configure(text=source)
            self._preview.pack(
                before=self._panel, fill="x", padx=px(10, scale), pady=(px(6, scale), 0)
            )
        else:
            self._preview.pack_forget()
        self._layout_controls(scale)
        limit = px(theme.size.card_height, scale)
        height = min(limit, px(95 + (27 if source else 0) + count * 26, scale))
        self._title.configure(text=self._heading(heading))
        self._metric.configure(
            text=self.notice
            or (ui("滚动查看") if height >= limit else f"{self.session.elapsed:.2f} s")
        )
        self._body.configure(state="normal", font=tk_font(size, scale=scale))
        self._body.delete("1.0", "end")
        self._body.insert("1.0", text)
        self._body.configure(state="disabled")
        fresh = not self.visible()
        if fresh:
            self.window.attributes("-alpha", 0.76)
        self.actions.place_card(width, height)
        hwnd = win32.get_hwnd(self.window)
        win32.round_region(hwnd, width, height, px(theme.radius.card * 2, scale))
        win32.rounded_corners(hwnd)
        if fresh:
            self._fade()
            if not self.session.live and self.actions.can_focus_card():
                self._body.focus_force()
