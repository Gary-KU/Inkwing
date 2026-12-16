"""Present, compare and copy translation results and session history."""

import os
import re
import subprocess
import threading
import tkinter as tk
from pathlib import Path

from PIL import ImageTk

from crow_overlay_app.platform import win32
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate.workers import OPTIONS
from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui.theme import THEMES
from crow_overlay_app.ui.toolbar_art import (
    BAR_HEIGHT,
    BAR_WIDTH,
    CARD_GAP,
    card_icon,
)


class ResultCard:
    def build_card(self) -> None:
        self.card = self.window()
        self.card.attributes("-transparentcolor", "")
        self.card.attributes("-alpha", 0.98)
        self.card_box = tk.Frame(self.card)
        self.card_box.pack(fill="both", expand=True, padx=1, pady=1)
        self.card_header = tk.Frame(self.card_box)
        self.card_header.pack(fill="x", padx=11, pady=(4, 3))
        self.title = tk.Label(
            self.card_header, text="译文", font=("Microsoft YaHei UI", -14, "bold"), bd=0, padx=3
        )
        self.title.pack(side="left")
        self.divider = tk.Frame(self.card_box, height=1)
        self.divider.pack(fill="x", padx=15)
        self.preview = tk.Label(
            self.card_box, font=("Microsoft YaHei UI", -13), anchor="w", bd=0, padx=11, pady=1
        )
        self.card_footer = tk.Frame(self.card_box)
        self.card_footer.pack(side="bottom", fill="x", padx=9, pady=(3, 4))
        self.metric = tk.Label(self.card_footer, font=("Microsoft YaHei UI", -12))
        self.metric.pack(side="right", padx=4)
        self.panel = tk.Frame(self.card_box)
        self.panel.pack(fill="both", expand=True, padx=10, pady=(5, 0))
        self.body = tk.Text(
            self.panel,
            font=("Microsoft YaHei UI", -19, "bold"),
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
            ("原文", self.compare),
            ("显示模式", self.view_menu),
            ("最近翻译", self.recent),
            ("引擎 · " + self.session.engine, lambda: self.engine_popup()),
        ]:
            w = tk.Label(
                self.card_footer,
                text=text,
                font=("Microsoft YaHei UI", -12),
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

    def clip_panel(self, e):
        if e.width < 2 or e.height < 2:
            return
        d = 20 if self.appearance != THEMES[1] else 12
        if getattr(e.widget, "clip_size", None) == (e.width, e.height, d):
            return
        e.widget.clip_size = (e.width, e.height, d)
        win32.round_region(e.widget.winfo_id(), e.width, e.height, d)

    def round_card(self, w, h):
        win32.round_region(win32.get_hwnd(self.card), w, h, 32)
        win32.rounded_corners(win32.get_hwnd(self.card))

    def fade(self, n=0):
        if not self.card.winfo_ismapped():
            return
        self.card.attributes(
            "-alpha", (0.76, 0.86, 0.94, 0.965 if self.appearance == THEMES[0] else 0.99)[n]
        )
        if n < 3:
            self.root.after(22, self.fade, n + 1)

    def show_tip(self, text=""):
        if self.tip_job:
            self.root.after_cancel(self.tip_job)
        self.notice = text
        self.metric.configure(text=self.notice or f"{self.session.elapsed:.2f} s")
        if self.session.compact:
            self.paint()
        self.tip_job = self.root.after(1300, self.show_tip) if text else None

    def copy_text(self, txt=None):
        value = txt if txt is not None else self.body.get("1.0", "end-1c")
        if value:
            self.root.clipboard_clear()
            self.root.clipboard_append(value)
            self.show_tip("已复制 ✓")
        return "break"

    def quiet(self):
        if self.speech and self.speech.poll() is None:
            self.speech.terminate()
        self.speech = None

    def speak(self):
        if self.speech and self.speech.poll() is None:
            self.quiet()
            self.show_tip("朗读已停止")
            return
        txt = self.body.get("1.0", "end-1c")
        if not txt:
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
        threading.Thread(target=lambda: proc.communicate(txt.encode("utf8")), daemon=True).start()
        self.show_tip("再点一次停止")

    def recent(self):
        if self.popup and self.popup.winfo_exists():
            self.popup.lift()
            return
        self.popup = tk.Toplevel(self.root)
        self.popup.title("小乌鸦  ·  本次翻译")
        self.popup.geometry("480x390")
        self.popup.configure(bg=self.bg)
        self.popup.attributes("-topmost", True)
        head = tk.Frame(self.popup, bg=self.bg)
        head.pack(fill="x", padx=18, pady=14)
        tk.Label(
            head, text="最近翻译", bg=self.bg, fg=self.fg, font=("Microsoft YaHei UI", 13, "bold")
        ).pack(side="left")
        tk.Button(
            head,
            text="清空",
            command=lambda: (self.session.history.clear(), self.popup.destroy()),
            relief="flat",
            fg=self.accent,
            bg=self.soft,
        ).pack(side="right")
        items = list(self.session.history)
        ls = tk.Listbox(
            self.popup,
            font=("Microsoft YaHei UI", 11),
            bg=self.bg,
            fg=self.fg,
            selectbackground=self.soft,
            selectforeground=self.fg,
            highlightthickness=0,
            bd=0,
            activestyle="none",
        )
        ls.pack(fill="both", expand=True, padx=18)
        for _, v in items:
            ls.insert("end", "  " + v.replace("\n", " ")[:48])
        preview = tk.Text(
            self.popup,
            height=6,
            bg=self.plate,
            fg=self.fg,
            wrap="char",
            font=("Microsoft YaHei UI", 10),
            relief="flat",
            padx=10,
            pady=6,
        )
        preview.pack(fill="x", padx=18, pady=12)

        def select(e=None):
            preview.config(state="normal")
            preview.delete("1.0", "end")
            preview.insert(
                "1.0", "\n\n".join(items[ls.curselection()[0]]) if ls.curselection() else "暂无记录"
            )
            preview.config(state="disabled")

        ls.bind("<<ListboxSelect>>", select)
        ls.bind(
            "<Double-1>",
            lambda e: self.copy_text(items[ls.curselection()[0]][1]) if ls.curselection() else None,
        )
        if items:
            ls.selection_set(0)
        select()
        tk.Label(
            self.popup,
            text="双击复制译文   ·   仅保留最近 20 条，退出后清空",
            fg=self.muted,
            bg=self.bg,
        ).pack(pady=(0, 10))
        self.popup.bind("<Escape>", lambda e: self.popup.destroy())

    def paint_icon(self, w, name, over=False):
        selected = name == "pin" and self.session.locked
        fill = self.soft if over or selected else self.bg
        color = self.accent if selected or over else self.fg
        if name == "close" and over:
            color = "#b63748"
            fill = "#ffe0e3"
        w.photo = card_icon(name, color, fill)
        w.configure(image=w.photo, bg=fill)

    def draw_card(self, text, heading):
        if not self.session.region or not text:
            self.card.withdraw()
            return
        size = 16
        area = self.workarea(self.session.region)
        bar_w, bar_h = (pr.WIDTH, pr.HEIGHT) if self.session.compact else (BAR_WIDTH, BAR_HEIGHT)
        lines = text.splitlines()
        f = pr.face(size)
        spans = [f.getlength(line[:256]) for line in lines]
        width = max(bar_w, min(472, int(max(spans, default=0)) + 48))
        count = sum(max(1, 1 + int(span / (width - 46))) for span in spans)
        source = (
            "  ".join(self.session.original.splitlines()).strip()
            if self.session.show
            and self.session.answer
            and self.session.original
            and self.session.engine != tr.LOCAL
            else ""
        )
        if source:
            source = source[:140]
            if len(source) == 140 or pr.face(13).getlength(source) > width - 46:
                lo, hi = 0, len(source)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if pr.face(13).getlength(source[:mid] + "…") <= width - 46:
                        lo = mid
                    else:
                        hi = mid - 1
                source = source[:lo].rstrip() + "…"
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
        height = min(248, 95 + (27 if source else 0) + count * 26)
        left, top = self.dock(
            self.session.region, width, height + bar_h + CARD_GAP, area, center=self.session.compact
        )
        self.place(self.bar, left + (width - bar_w) // 2, top, bar_w, bar_h)
        self.apply_capture(self.bar)
        direction_text = OPTIONS[self.session.direction][0]
        if not self.session.direction:
            direction_text = (
                "中文 → 英文"
                if len(re.findall("[一-鿿]", self.session.original))
                > len(re.findall("[A-Za-z]", self.session.original))
                else "自动 → 中文"
            )
        self.title.configure(
            text=("离线识别" if self.session.engine == tr.LOCAL else direction_text)
            if heading == "译文"
            else heading
        )
        self.metric.configure(
            text=self.notice or ("滚动查看" if height >= 248 else f"{self.session.elapsed:.2f} s")
        )
        self.body.configure(state="normal", font=("Microsoft YaHei UI", -size))
        self.body.delete("1.0", "end")
        self.body.insert("1.0", text)
        self.body.configure(state="disabled")
        fresh = not self.card.winfo_ismapped()
        if fresh:
            self.card.attributes("-alpha", 0.76)
        self.place(self.card, left, win32.window_rect(self.bar)[3] + CARD_GAP, width, height)
        self.round_card(width, height)
        self.apply_capture(self.card)
        self.card.lift()
        self.bar.lift()
        if fresh:
            self.fade()
        if fresh and not self.session.live and self.policy.focus and not self.menu.visible():
            self.body.focus_force()

    def pin(self):
        self.session.locked = not self.session.locked
        self.session.pinned = win32.window_rect(self.bar)[:2] if self.session.locked else None
        if self.session.answer:
            self.display()
        self.paint()
        self.show_tip("位置已固定" if self.session.locked else "自动避让")

    def compare(self):
        if not self.session.answer and not (self.session.compact and self.pending_note()):
            return
        self.session.show = not self.session.show
        self.display()

    def peek(self, on):
        if (
            on
            and not self.session.peeking
            and self.session.show
            and (self.session.answer or (self.session.compact and self.pending_note()))
        ):
            self.session.peeking = True
            if self.replacing():
                self.session.show = False
                self.overlay_fade.set(0.0, 0.15)
            else:
                self.compare()
        elif not on and self.session.peeking:
            self.session.peeking = False
            if not self.session.show:
                self.session.show = True
                if self.replacing():
                    self.overlay_fade.set(1.0, 0.15)
                elif self.session.answer or self.pending_note():
                    self.display()
        return "break"

    def turn_page(self, delta):
        pages = self.page_controls()
        if not pages or not self.replacing() or not self.session.show:
            return
        if pages.turn(delta):
            self.pane.image = ImageTk.PhotoImage(pages.image)
            self.pane.configure(image=self.pane.image)
            self.reset_bar()
            self.paint()
        return "break"
