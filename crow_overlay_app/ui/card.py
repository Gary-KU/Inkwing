"""Present, compare and copy translation results and session history."""

import os
import re
import subprocess
import threading
import tkinter as tk
from pathlib import Path

from PIL import ImageTk

from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import win32
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate.workers import OPTIONS
from crow_overlay_app.ui.controls import Button, surface
from crow_overlay_app.ui.theme import font, px, tk_font
from crow_overlay_app.ui.toolbar_art import (
    card_icon,
)


class ResultCard:
    def build_card(self) -> None:
        scale = self.tool_scale
        t = self.tokens
        self.card = self.window()
        self.card.attributes("-transparentcolor", "")
        self.card.attributes("-alpha", 0.98)
        self.card_box = tk.Frame(self.card)
        self.card_box.pack(fill="both", expand=True, padx=0, pady=(1, 0))
        self.card_header = tk.Frame(self.card_box)
        self.card_header.pack(fill="x", padx=11, pady=(4, 3))
        self.title = tk.Label(
            self.card_header,
            text=ui("译文"),
            font=tk_font(t.type.body, True, scale=scale),
            bd=0,
            padx=3,
        )
        self.title.pack(side="left")
        self.divider = tk.Frame(self.card_box, height=1)
        self.divider.pack(fill="x", padx=15)
        self.preview = tk.Label(
            self.card_box,
            font=tk_font(t.type.small, scale=scale),
            anchor="w",
            bd=0,
            padx=11,
            pady=1,
        )
        self.card_footer = tk.Frame(self.card_box)
        self.card_footer.pack(side="bottom", fill="x", padx=9, pady=(3, 4))
        self.metric = tk.Label(self.card_footer, font=tk_font(t.type.caption, scale=scale))
        self.metric.pack(side="right", padx=4)
        self.panel = tk.Frame(self.card_box)
        self.panel.pack(fill="both", expand=True, padx=10, pady=(5, 0))
        self.body = tk.Text(
            self.panel,
            font=tk_font(t.type.summary, scale=scale),
            bd=0,
            highlightthickness=0,
            wrap="char",
            spacing3=3,
            padx=11,
            pady=5,
            cursor="xterm",
            width=1,
            height=1,
        )
        self.body.pack(fill="both", expand=True)
        for widget in (
            self.card_header,
            self.title,
            self.metric,
            self.canvas,
            self.body,
            self.card_box,
            self.card,
            self.preview,
            self.panel,
            self.divider,
            self.card_footer,
        ):
            widget.bind("<ButtonPress-1>", self.bar_press if widget == self.canvas else self.grab)
            widget.bind("<B1-Motion>", self.move)
            widget.bind("<ButtonRelease-1>", self.release)
            if widget not in (self.canvas, self.card):
                widget.configure(cursor="fleur")
        for w in (self.preview, self.panel):
            w.bind("<Configure>", self.clip_panel)
        self.bar.bind("<Left>", lambda e: self.turn_page(-1))
        self.bar.bind("<Right>", lambda e: self.turn_page(1))
        self.canvas.bind("<MouseWheel>", lambda e: self.turn_page(-1 if e.delta > 0 else 1))
        self.buttons = []
        for text, cmd in [
            (ui("原文"), self.compare),
            (ui("显示模式"), self.view_menu),
            (ui("最近翻译"), self.recent),
            (ui("引擎 · ") + ui(self.session.engine), lambda: self.engine_popup()),
        ]:
            w = tk.Label(
                self.card_footer,
                text=text,
                font=tk_font(t.type.caption, scale=scale),
                cursor="hand2",
                padx=5,
                pady=4,
                bd=0,
            )
            w.pack(side="left", padx=2)
            self.buttons.append(w)
            w.bind("<Button-1>", lambda e, c=cmd: c())
            w.bind("<Enter>", lambda e: e.widget.configure(bg=self.soft))
            w.bind("<Leave>", lambda e: e.widget.configure(bg=self.bg))
        self.icon_buttons = {}
        for name, cmd in [
            ("close", lambda: self.stop()),
            ("copy", self.copy_text),
            ("pin", self.pin),
            ("voice", self.speak),
        ]:
            w = tk.Label(self.card_header, bd=0, padx=0, pady=0, cursor="hand2")
            w.pack(side="right", padx=3)
            self.icon_buttons[name] = w
            w.bind("<Button-1>", lambda e, c=cmd: c())
            w.bind("<Enter>", lambda e, n=name: self.paint_icon(e.widget, n, True))
            w.bind("<Leave>", lambda e, n=name: self.paint_icon(e.widget, n))
        self.body.bind("<Double-Button-1>", lambda e: self.copy_text())
        for w in (self.bar, self.card):
            w.bind("<KeyPress-space>", lambda e: self.peek(True))
            w.bind("<KeyRelease-space>", lambda e: self.peek(False))
            w.bind("<FocusOut>", lambda e: self.peek(False))
        self.tip = self.window()
        self.tip_label = tk.Label(self.tip, borderwidth=0)
        self.tip_label.pack()
        self.tip_target = None
        self.tip_since = 0

    def clip_panel(self, event: tk.Event) -> None:
        if event.width < 2 or event.height < 2:
            return
        diameter = px(self.tokens.radius.button * 2, self.tool_scale)
        if getattr(event.widget, "clip_size", None) == (event.width, event.height, diameter):
            return
        event.widget.clip_size = (event.width, event.height, diameter)
        win32.round_region(event.widget.winfo_id(), event.width, event.height, diameter)

    def round_card(self, width: int, height: int) -> None:
        win32.round_region(
            win32.get_hwnd(self.card),
            width,
            height,
            px(self.tokens.radius.card * 2, self.tool_scale),
        )
        win32.rounded_corners(win32.get_hwnd(self.card))

    def fade(self, step: int = 0) -> None:
        if not self.card.winfo_ismapped():
            return
        self.card.attributes("-alpha", (0.76, 0.86, 0.94, self.tokens.overlay_alpha)[step])
        if step < 3:
            self.root.after(22, self.fade, step + 1)

    def show_tip(self, text: str = "") -> None:
        if self.tip_job:
            self.root.after_cancel(self.tip_job)
        self.notice = text
        self.metric.configure(text=self.notice or f"{self.session.elapsed:.2f} s")
        if self.session.compact:
            self.paint()
        self.tip_job = self.root.after(1300, self.show_tip) if text else None

    def copy_text(self, txt: str | None = None) -> str | None:
        value = txt if txt is not None else self.body.get("1.0", "end-1c")
        if value:
            self.root.clipboard_clear()
            self.root.clipboard_append(value)
            self.show_tip(ui("已复制 ✓"))
        return "break"

    def quiet(self) -> None:
        if self.speech and self.speech.poll() is None:
            self.speech.terminate()
        self.speech = None

    def speak(self) -> None:
        if self.speech and self.speech.poll() is None:
            self.quiet()
            self.show_tip(ui("朗读已停止"))
            return
        content = self.body.get("1.0", "end-1c")
        if not content:
            return
        code = """[Console]::InputEncoding=[Text.Encoding]::UTF8;$t=[Console]::In.ReadToEnd();$v=New-Object -ComObject SAPI.SpVoice;$lang=if($t -match '[一-鿿]'){'804'}else{'409'};$voices=$v.GetVoices("Language=$lang");if($voices.Count){$v.Voice=$voices.Item(0)};[void]$v.Speak($t,16)"""
        self.speech = subprocess.Popen(
            [
                str(
                    Path(os.environ["SystemRoot"])
                    / "System32/WindowsPowerShell/v1.0/powershell.exe"
                ),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                code,
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        proc = self.speech
        threading.Thread(
            target=lambda: proc.communicate(content.encode("utf8")), daemon=True
        ).start()
        self.show_tip(ui("再点一次停止"))

    def recent(self) -> None:
        """List this process’s recent translations without persisting any text."""
        if self.popup and self.popup.winfo_exists():
            self.popup.lift()
            return
        self.popup = tk.Toplevel(self.root)
        self.popup.title(ui("墨翎  ·  本次翻译"))
        scale = self.tool_scale
        theme = self.tokens
        self.popup.geometry(f"{px(480, scale)}x{px(390, scale)}")
        win32.titlebar(self.popup, theme.dark, theme.bg, transient=True)
        self.popup.configure(bg=self.bg)
        self.popup.attributes("-topmost", True)
        head = tk.Frame(self.popup, bg=self.bg)
        head.pack(fill="x", padx=18, pady=14)
        tk.Label(
            head,
            text=ui("最近翻译"),
            bg=self.bg,
            fg=self.fg,
            font=tk_font(theme.type.summary, True, scale=scale),
        ).pack(side="left")
        Button(
            head,
            ui("清空"),
            lambda: (self.session.history.clear(), self.popup.destroy()),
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
        items = list(self.session.history)
        inset = px(theme.space.lg, scale)
        group = surface(
            self.popup,
            theme.paper,
            theme.radius.panel,
            specular=theme.specular,
            fill="both",
            expand=True,
            padx=inset,
        )
        history_list = tk.Listbox(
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
        history_list.pack(
            fill="both", expand=True, padx=px(theme.space.sm, scale), pady=px(theme.space.xs, scale)
        )
        for _, translation in items:
            history_list.insert("end", "  " + translation.replace("\n", " ")[:48])
        original = surface(
            self.popup,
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
            padx=10,
            pady=6,
        )
        preview.pack(fill="x", padx=px(theme.space.xs, scale))

        def select(e=None):
            preview.config(state="normal")
            preview.delete("1.0", "end")
            preview.insert(
                "1.0",
                "\n\n".join(items[history_list.curselection()[0]])
                if history_list.curselection()
                else ui("暂无记录"),
            )
            preview.config(state="disabled")

        history_list.bind("<<ListboxSelect>>", select)
        history_list.bind(
            "<Double-1>",
            lambda e: (
                self.copy_text(items[history_list.curselection()[0]][1])
                if history_list.curselection()
                else None
            ),
        )
        if items:
            history_list.selection_set(0)
        select()
        tk.Label(
            self.popup,
            text=ui("双击复制译文   ·   仅保留最近 20 条，退出后清空"),
            fg=self.muted,
            bg=self.bg,
            font=tk_font(theme.type.caption, scale=scale),
        ).pack(pady=(0, 10))
        self.popup.bind("<Escape>", lambda e: self.popup.destroy())

    def paint_icon(self, widget: tk.Label, name: str, over: bool = False) -> None:
        selected = name == "pin" and self.session.locked
        fill = self.soft if over or selected else self.bg
        color = self.accent if selected or over else self.fg
        if name == "close" and over:
            color = self.tokens.danger
            fill = self.tokens.danger_bg
        widget.photo = card_icon(name, color, fill, self.tool_scale)
        widget.configure(image=widget.photo, bg=fill)

    def draw_card(self, text: str, heading: str) -> None:
        """Size a scrollable card from measured text and the current toolbar layout."""
        if not self.session.region or not text:
            self.card.withdraw()
            return
        size = self.tokens.type.summary
        scale = self.tool_scale
        area = self.workarea(self.session.region)
        bar_w, bar_h = self.tool_layout().size
        lines = text.splitlines()
        typeface = font(px(size, scale))
        spans = [typeface.getlength(line[:256]) for line in lines]
        width = max(
            bar_w,
            min(px(self.tokens.size.card_width, scale), int(max(spans, default=0)) + px(48, scale)),
        )
        count = sum(max(1, 1 + int(span / (width - px(46, scale)))) for span in spans)
        source = (
            "  ".join(self.session.original.splitlines()).strip()
            if self.session.show
            and self.session.answer
            and self.session.original
            and self.session.engine != tr.OCR_ONLY
            else ""
        )
        if source:
            source = source[:140]
            if len(source) == 140 or font(px(self.tokens.type.small, scale)).getlength(
                source
            ) > width - px(46, scale):
                lower, upper = 0, len(source)
                while lower < upper:
                    middle = (lower + upper + 1) // 2
                    if font(px(self.tokens.type.small, scale)).getlength(
                        source[:middle] + "…"
                    ) <= width - px(46, scale):
                        lower = middle
                    else:
                        upper = middle - 1
                source = source[:lower].rstrip() + "…"
            self.preview.configure(text=source)
            self.preview.pack(before=self.panel, fill="x", padx=10, pady=(6, 0))
        else:
            self.preview.pack_forget()
        if self.session.compact:
            self.buttons[1].pack_forget()
            for name in ("close", "copy"):
                self.icon_buttons[name].pack_forget()
        elif not self.buttons[1].winfo_manager():
            self.buttons[1].pack(side="left", before=self.buttons[2], padx=2)
            for name in ("close", "copy"):
                self.icon_buttons[name].pack(side="right", before=self.icon_buttons["pin"], padx=3)
        limit = px(self.tokens.size.card_height, scale)
        height = min(limit, px(95 + (27 if source else 0) + count * 26, scale))
        left, top = self.dock(
            self.session.region,
            width,
            height + bar_h + self.card_gap,
            area,
            center=self.session.compact,
        )
        self.place(self.bar, left + (width - bar_w) // 2, top, bar_w, bar_h)
        self.apply_capture(self.bar)
        direction_text = ui(OPTIONS[self.session.direction][0])
        if not self.session.direction:
            direction_text = (
                ui("中文 → 英文")
                if len(re.findall("[一-鿿]", self.session.original))
                > len(re.findall("[A-Za-z]", self.session.original))
                else ui("自动 → 中文")
            )
        self.title.configure(
            text=(ui("离线识别") if self.session.engine == tr.OCR_ONLY else direction_text)
            if heading == ui("译文")
            else heading
        )
        self.metric.configure(
            text=self.notice
            or (ui("滚动查看") if height >= limit else f"{self.session.elapsed:.2f} s")
        )
        self.body.configure(state="normal", font=tk_font(size, scale=scale))
        self.body.delete("1.0", "end")
        self.body.insert("1.0", text)
        self.body.configure(state="disabled")
        fresh = not self.card.winfo_ismapped()
        if fresh:
            self.card.attributes("-alpha", 0.76)
        self.place(self.card, left, win32.window_rect(self.bar)[3] + self.card_gap, width, height)
        self.round_card(width, height)
        self.apply_capture(self.card)
        self.card.lift()
        self.bar.lift()
        if fresh:
            self.fade()
        if fresh and not self.session.live and self.policy.focus and not self.menu.visible():
            self.body.focus_force()

    def pin(self) -> None:
        self.session.locked = not self.session.locked
        self.session.pinned = win32.window_rect(self.bar)[:2] if self.session.locked else None
        if self.session.answer:
            self.display()
        self.paint()
        self.show_tip(ui("位置已固定") if self.session.locked else ui("自动避让"))

    def compare(self) -> None:
        if not self.session.answer and not (self.session.compact and self.pending_note()):
            return
        self.session.show = not self.session.show
        self.display()

    def peek(self, on: bool) -> str | None:
        if (
            on
            and not self.session.peeking
            and self.session.show
            and (self.session.answer or (self.session.compact and self.pending_note()))
        ):
            self.session.peeking = True
            if self.replacing():
                self.session.show = False
                self.inline_clicks(False)
                self.overlay_fade.set(0.0, 0.15)
            else:
                self.compare()
        elif not on and self.session.peeking:
            self.session.peeking = False
            if not self.session.show:
                self.session.show = True
                if self.replacing():
                    self.inline_clicks(True)
                    self.overlay_fade.set(1.0, 0.15)
                elif self.session.answer or self.pending_note():
                    self.display()
        return "break"

    def turn_page(self, delta: int) -> str | None:
        pages = self.page_controls()
        if not pages or not self.replacing() or not self.session.show:
            return
        if pages.turn(delta):
            self.pane.image = ImageTk.PhotoImage(pages.image)
            self.pane.configure(image=self.pane.image)
            self.reset_bar()
            self.paint()
        return "break"
