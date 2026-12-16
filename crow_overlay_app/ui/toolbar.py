"""Connect toolbar interactions and tooltips to the active translation."""

import time
import tkinter as tk

from PIL import ImageTk

from crow_overlay_app.platform import win32
from crow_overlay_app.translate.workers import OPTIONS
from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui.theme import THEMES, palette, save_theme, theme_name
from crow_overlay_app.ui.toolbar_art import (
    BAR_WIDTH,
    HOME_TOOLS,
    RUN_TOOLS,
    mascot,
    toolbar_image,
)


class ToolbarController:
    def page_controls(self):
        if (
            self.session.compact
            and self.session.view_mode == pr.REPLACE
            and self.session.answer
            and self.session.layers
            and len(self.session.layers) > 3
            and self.session.layers[3].count > 1
        ):
            return self.session.layers[3]

    def result_width(self):
        return pr.WIDTH + (pr.PAGER_WIDTH if self.page_controls() else 0)

    def tool_at(self, x):
        if self.session.compact:
            if self.page_controls():
                if 0 <= x < pr.PAGER_WIDTH - 6:
                    return "prev" if x < pr.PAGER_WIDTH // 2 else "next"
                x -= pr.PAGER_WIDTH
            return next((tool for tool, right in pr.TOOLS if 0 <= x < right), "")
        if not 0 <= x < BAR_WIDTH:
            return ""
        if self.session.phase == "pick":
            return "close" if x >= 509 else ""
        return next(
            tool
            for tool, right in (HOME_TOOLS if self.session.phase == "idle" else RUN_TOOLS)
            if x < right
        )

    def theme(self):
        if not self.dragging and self.session.phase != "pick":
            name = theme_name()
            if self.appearance != name:
                self.apply_theme(name)
        self.root.after(1400, self.theme)

    def choose_theme(self, name):
        try:
            save_theme(name)
        except OSError:
            from tkinter import messagebox

            messagebox.showwarning("小乌鸦", "无法保存外观设置。", parent=self.bar)
            return
        self.apply_theme(name)

    def apply_theme(self, name):
        self.appearance = name
        self.colors = palette(name)
        self.dark = name == THEMES[1]
        self.fg, self.bg, self.plate, self.accent, self.soft, self.muted = (
            self.colors[k] for k in ("ink", "bg", "paper", "accent", "hover", "mute")
        )
        glass = name == THEMES[0]
        self.card.configure(bg="#ffffff" if glass else self.colors["line"])
        self.bar_fade.set(self.bar_opacity())
        if self.card.winfo_ismapped():
            self.card.attributes("-alpha", 0.965 if glass else 0.99)
        for w in (self.card_box, self.card_header, self.metric, self.title, self.card_footer):
            w.configure(bg=self.bg)
        self.divider.configure(bg="#f7fbff" if glass else self.colors["line"])
        self.title.configure(fg=self.fg)
        self.metric.configure(fg=self.muted)
        self.preview.configure(fg=self.muted, bg=self.bg)
        self.panel.configure(bg=self.plate)
        self.body.configure(
            bg=self.plate,
            fg=self.fg,
            selectbackground=self.colors["active"],
            selectforeground=self.colors["on_primary"],
        )
        for w in self.buttons:
            w.configure(bg=self.bg, fg=self.accent)
        for name, w in self.icon_buttons.items():
            self.paint_icon(w, name)
        self.paint()

    def bird(self, blink=False):
        if self.session.compact:
            return
        self.canvas.delete("bird")
        mood = (
            "busy"
            if self.session.busy
            else "error"
            if self.session.phase == "run"
            and any(s in self.hint for s in ("失败", "没看清", "小差"))
            else ""
        )
        self.canvas.bird = ImageTk.PhotoImage(mascot(self.appearance, blink, mood))
        self.canvas.create_image(5, 4, image=self.canvas.bird, anchor="nw", tags="bird")

    def wink(self):
        self.bird(True)
        self.root.after(130, self.bird)
        self.root.after(4100, self.wink)

    def paint(self, msg=None):
        if msg is not None:
            self.hint = msg
        self.canvas.delete("all")
        waiting = self.session.busy or (
            not self.session.answer and not self.hint.startswith("网络")
        )
        if self.session.compact:
            spinning = (
                waiting
                and not self.session.live
                and not self.overlay.winfo_ismapped()
                and not self.card.winfo_ismapped()
            )
            self.canvas.frame = int(time.monotonic() * 8) % 8 if spinning else None
            image = pr.toolbar(
                self.appearance,
                self.session.view_mode,
                self.hover,
                self.session.live,
                self.session.paused,
                waiting,
                self.focus_dark,
                self.capture_choice.get(),
                self.notice == "已复制 ✓",
                self.canvas.frame,
            )
            if self.page_controls():
                image = pr.with_pager(image, self.page_controls(), self.focus_dark)
        else:
            image = toolbar_image(
                self.appearance,
                self.session.phase,
                self.hover,
                self.expanded,
                OPTIONS[self.session.direction][0],
                self.session.live,
                self.session.paused,
                self.session.locked,
                self.hint,
                self.code_ready,
            )
        self.canvas.toolbar = ImageTk.PhotoImage(image)
        self.canvas.create_image(0, 0, image=self.canvas.toolbar, anchor="nw")
        self.bird()
        self.buttons[0].configure(text="原文" if self.session.show else "译文")
        self.buttons[1].configure(text="显示模式")
        self.paint_icon(self.icon_buttons["pin"], "pin")

    def over_toolbar(self, e):
        if self.session.phase == "run":
            return
        target = self.tool_at(e.x) if e.type != tk.EventType.Leave else ""
        if self.hover != target:
            self.hover = target
            self.paint()

    def tool_hint(self, tool=""):
        target = None
        if (
            tool
            and self.session.compact
            and not self.dragging
            and not self.adjusting
            and not self.menu.visible()
        ):
            label = pr.tool_label(
                tool,
                self.session.live,
                self.session.paused,
                self.capture_choice.get(),
                self.notice == "已复制 ✓",
                self.session.busy,
            )
            if tool in ("prev", "next"):
                label = "上一页  ←" if tool == "prev" else "下一页  →"
            target = (
                tool,
                label,
                win32.window_rect(self.bar),
                self.focus_dark if self.focus_dark is not None else self.dark,
            )
        if self.tip_target != target:
            self.tip.withdraw()
            self.tip_target = target
            self.tip_since = time.monotonic()
        if not target or self.tip.winfo_ismapped() or time.monotonic() - self.tip_since < 0.38:
            return
        tool, label, rect, is_dark = target
        a, b, r, d = rect
        l, t, e, f = self.workarea(rect)
        first = 0
        for name, last in pr.TOOLS:
            if name == tool:
                break
            first = last
        if self.page_controls():
            if tool in ("prev", "next"):
                first = 0 if tool == "prev" else 48
                last = first + 48
            else:
                first += pr.PAGER_WIDTH
                last += pr.PAGER_WIDTH
        image = pr.tooltip(label, is_dark)
        w, h = image.size
        x = max(l, min(a + (first + last - w) // 2, e - w))
        y = d + 6 if d + h + 6 <= f and not self.card.winfo_ismapped() else b - h - 6
        if y < t:
            y = min(f - h, d + 6)
        self.tip_label.image = ImageTk.PhotoImage(image)
        self.tip_label.configure(image=self.tip_label.image)
        self.tip.update_idletasks()
        hwnd = win32.get_hwnd(self.tip)
        win32.click_through(hwnd)
        self.place(self.tip, x, y, w, h)
        win32.set_capture(win32.get_hwnd(self.tip))

    def animate_progress(self):
        if not self.session.busy or not self.session.compact:
            return
        if not self.overlay.winfo_ismapped():
            if (
                not self.session.live
                and not self.card.winfo_ismapped()
                and self.canvas.frame != int(time.monotonic() * 8) % 8
            ):
                self.paint()
            return
        if not getattr(self.pane, "progress", False):
            return
        frame = int(time.monotonic() * 6) % 3
        if frame == self.pane.frame:
            return
        self.pane.frame = frame
        self.pane.image = ImageTk.PhotoImage(pr.progress_panel(self.focus_dark, frame))
        self.pane.configure(image=self.pane.image)

    def interaction(self):
        if self.session.phase == "run":
            x, y = self.root.winfo_pointerxy()
            down = bool(win32.button_down())
            if self.immersive and self.replacing():
                hold = bool(
                    self.session.locked or self.dragging or self.menu.visible() or self.notice
                )
                visible = self.autohide.visible(
                    self.session.region, win32.window_rect(self.bar), x, y, hold
                )
                self.bar_fade.set(self.bar_opacity() if visible else 0.0, 0.15)
            around = self.inside(self.bar, x, y) or self.inside(self.card, x, y)
            if (
                self.card.winfo_ismapped()
                and win32.window_rect(self.bar)[0] <= x < win32.window_rect(self.bar)[2]
                and win32.window_rect(self.bar)[3] <= y < win32.window_rect(self.card)[1]
            ):
                around = True
            over = self.inside(self.bar, x, y)
            h = self.tool_at(x - win32.window_rect(self.bar)[0]) if over else ""
            if (self.expanded, self.hover) != (around, h):
                self.expanded = around
                self.hover = h
                self.paint()
            self.animate_progress()
            self.tool_hint(h if not down else "")
            if (
                down
                and not self.mouse_was_down
                and not around
                and not self.dragging
                and not self.adjusting
                and not self.inside(self.rim, x, y)
                and not self.capture_choice.get()
                and not self.session.live
                and not self.session.locked
                and self.policy.dismiss_on_click
                and not self.menu.visible()
                and not (self.popup and self.popup.winfo_exists())
            ):
                self.stop()
            self.mouse_was_down = down
        self.root.after(45 if self.session.phase == "run" else 140, self.interaction)

    def home(self):
        self.position((win32.primary_width() - BAR_WIDTH) // 2, 60)
        self.paint()
