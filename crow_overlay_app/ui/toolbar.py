"""Connect toolbar interactions and tooltips to the active translation."""

import time
import tkinter as tk

from PIL import ImageTk

from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import win32
from crow_overlay_app.translate.workers import OPTIONS
from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui.theme import dpi_scale, px, save_theme, tk_font, tokens
from crow_overlay_app.ui.tool_layout import ToolbarLayout, layout
from crow_overlay_app.ui.toolbar_art import mascot, render, tooltip


class ToolbarController:
    """Own the active toolbar geometry and expose its exact input map to Tk."""

    @property
    def tool_scale(self) -> float:
        """Read the same DPI scale used for the window and its contents."""
        return dpi_scale(self.root)

    def tool_layout(self, *, compact: bool | None = None) -> ToolbarLayout:
        """Return geometry for the toolbar, including any active page controls."""
        pages = self.page_controls()
        return layout(
            self.session.phase,
            compact=self.session.compact if compact is None else compact,
            scale=self.tool_scale,
            page_index=pages.index if pages else 0,
            page_count=pages.count if pages else 1,
        )

    def page_controls(self) -> pr.InlinePages | None:
        """Show pagination only for a multi-page inline replacement."""
        if (
            self.session.compact
            and self.session.view_mode == pr.REPLACE
            and self.session.answer
            and self.session.layers
            and len(self.session.layers) > 3
            and self.session.layers[3].count > 1
        ):
            return self.session.layers[3]

        return None

    def tool_at(self, x: int, y: int | None = None) -> str:
        """Only the exact frame sent to Tk may dispatch an action."""
        row = getattr(self, "_displayed_tools", None)
        return row.hit(x, y) if row else ""

    def choose_theme(self, name: str) -> None:
        """Save a theme choice before applying it to the current windows."""
        try:
            save_theme(name)
        except OSError:
            from tkinter import messagebox

            messagebox.showwarning(ui("墨翎"), ui("无法保存外观设置。"), parent=self.bar)
            return
        self.apply_theme(name)

    def apply_theme(self, name: str) -> None:
        """Update existing widgets and repaint only the visible toolbar frame."""
        palette = self.tokens = tokens(name)
        scale = self.tool_scale
        self.appearance = palette.name
        self.dark = palette.dark
        self.fg, self.bg = palette.ink, palette.bg
        self.accent, self.soft, self.muted = palette.accent, palette.hover, palette.mute
        self.card.configure(bg=palette.specular)
        self.bar_fade.set(self.bar_opacity())
        if self.card.winfo_ismapped():
            self.card.attributes("-alpha", palette.reader_alpha / 100)
        for widget in (self.card_box, self.card_header, self.metric, self.title, self.card_footer):
            widget.configure(bg=palette.bg)
        self.divider.configure(bg=palette.specular)
        self.title.configure(fg=palette.ink, font=tk_font(palette.type.body, True, scale=scale))
        self.metric.configure(fg=palette.mute, font=tk_font(palette.type.caption, scale=scale))
        self.preview.configure(
            fg=palette.mute, bg=palette.bg, font=tk_font(palette.type.small, scale=scale)
        )
        self.panel.configure(bg=palette.paper)
        self.body.configure(
            bg=palette.paper,
            fg=palette.ink,
            selectbackground=palette.active,
            selectforeground=palette.on_primary,
        )
        for button in self.buttons:
            button.configure(
                bg=palette.bg, fg=palette.accent, font=tk_font(palette.type.caption, scale=scale)
            )
        for action, button in self.icon_buttons.items():
            self.paint_icon(button, action)
        self.paint()

    def bird(self, blink: bool = False) -> None:
        """Refresh the mascot in the current frame without redrawing the rest."""
        row = getattr(self, "_displayed_tools", None)
        if self.session.compact or row is None or row.compact:
            return
        self.canvas.delete("bird")
        mood = (
            "busy"
            if self.session.busy
            else "error"
            if self.session.phase == "run"
            and (self._retry_at or any(s in self.hint for s in ("失败", "没看清")))
            else ""
        )
        self.canvas.bird = ImageTk.PhotoImage(mascot(self.appearance, blink, mood, row.scale))
        self.canvas.create_image(*row.rect("bird").center, image=self.canvas.bird, tags="bird")

    def toolbar_mapped(self, event: tk.Event) -> None:
        """A real remap resumes input. Zero opacity still permits immersive pointer reveal."""
        if event.widget is not self.bar:
            return
        self.ensure_interaction()
        if not self.session.compact and self._wink_timer is None:
            self._wink_timer = self.root.after(2400, self.wink)

    def ensure_interaction(self) -> None:
        """Only track the pointer during a visible or dragged translation session."""
        if (
            self._interaction_timer is None
            and self.session.phase == "run"
            and (self.dragging or self.bar.winfo_ismapped())
        ):
            self._interaction_timer = self.root.after(45, self.interaction)

    def wink(self) -> None:
        """Schedule a brief blink and return to the current mood."""
        self._wink_timer = None
        if self.session.compact or not self.bar.winfo_ismapped():
            return
        self.bird(True)
        self.root.after(130, self.bird)
        self._wink_timer = self.root.after(4100, self.wink)

    def paint(self, msg: str | None = None) -> None:
        """Render and install a matching pair of toolbar artwork and input geometry."""
        if msg is not None:
            self.hint = msg
        self.canvas.delete("all")
        waiting = self.session.busy or (not self.session.answer and not self._retry_at)
        row = self.tool_layout()
        spinning = (
            row.compact
            and waiting
            and not self.session.live
            and not self.overlay.winfo_ismapped()
            and not self.card.winfo_ismapped()
        )
        self.canvas.frame = int(time.monotonic() * 8) % 8 if spinning else None
        image = render(
            row,
            self.appearance,
            hover=self.hover,
            expanded=self.expanded,
            lang=OPTIONS[self.session.direction][0],
            live=self.session.live,
            paused=self.session.paused,
            locked=self.session.locked,
            status=self.hint,
            available=self.code_ready,
            mode=self.session.view_mode,
            waiting=waiting,
            focus_dark=self.focus_dark,
            capture=self.capture_choice.get(),
            copied=self.notice == ui("已复制 ✓"),
            frame=self.canvas.frame,
        )
        self.canvas.toolbar = ImageTk.PhotoImage(image)
        self.canvas.create_image(0, 0, image=self.canvas.toolbar, anchor="nw")
        self._displayed_tools = row
        self.bird()
        self.buttons[0].configure(text=ui("原文") if self.session.show else ui("译文"))
        self.buttons[1].configure(text=ui("显示模式"))
        self.paint_icon(self.icon_buttons["pin"], "pin")

    def over_toolbar(self, event: tk.Event) -> None:
        """Update hover state outside a running translation session."""
        if self.session.phase == "run":
            return
        target = self.tool_at(event.x, event.y) if event.type != tk.EventType.Leave else ""
        if self.hover != target:
            self.hover = target
            self.paint()

    def tool_hint(self, tool: str = "") -> None:
        """Delay the tooltip until the pointer rests over one rendered tool."""
        target = None
        if (
            tool
            and self.session.compact
            and not self.dragging
            and not self.adjusting
            and not self.menu.visible()
        ):
            label = self._displayed_tools.hint(
                tool,
                live=self.session.live,
                paused=self.session.paused,
                capture=self.capture_choice.get(),
                copied=self.notice == ui("已复制 ✓"),
                waiting=self.session.busy,
            )
            if label:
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
        row = self._displayed_tools
        image = tooltip(label, is_dark, row.scale)
        x, y = row.tip_position(
            tool, image.size, rect, self.workarea(rect), above=self.card.winfo_ismapped()
        )
        self.tip_label.image = ImageTk.PhotoImage(image)
        self.tip_label.configure(image=self.tip_label.image)
        self.tip.update_idletasks()
        hwnd = win32.get_hwnd(self.tip)
        win32.click_through(hwnd)
        self.place(self.tip, x, y, *image.size)
        win32.set_capture(win32.get_hwnd(self.tip))

    def animate_progress(self) -> None:
        """Animate either the toolbar or the progress panel while a request runs."""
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
        self.pane.image = ImageTk.PhotoImage(
            pr.progress_panel(self.focus_dark, frame, scale=self.tool_scale)
        )
        self.pane.configure(image=self.pane.image)

    def interaction(self) -> None:
        """Poll pointer transitions across the toolbar, card and click-through regions."""
        self._interaction_timer = None
        self.ensure_interaction()
        if self._interaction_timer is None:
            return
        x, y = self.root.winfo_pointerxy()
        down = bool(win32.button_down())
        left, top, right, bottom = bar_rect = win32.window_rect(self.bar)
        if self.immersive and self.replacing():
            hold = bool(self.session.locked or self.dragging or self.menu.visible() or self.notice)
            visible = self.autohide.visible(self.session.region, bar_rect, x, y, hold)
            self.bar_fade.set(self.bar_opacity() if visible else 0.0, 0.15)
        over = self.bar.winfo_ismapped() and left <= x < right and top <= y < bottom
        around = over
        if not around and self.card.winfo_ismapped():
            card_left, card_top, card_right, card_bottom = win32.window_rect(self.card)
            around = (card_left <= x < card_right and card_top <= y < card_bottom) or (
                left <= x < right and bottom <= y < card_top
            )
        hovered = self.tool_at(x - left, y - top) if over else ""
        if (self.expanded, self.hover) != (around, hovered):
            self.expanded = around
            self.hover = hovered
            self.paint()
        self.animate_progress()
        self.tool_hint(hovered if not down else "")
        if (
            down
            and not self.mouse_was_down
            and not around
            and not self.dragging
            and not self.adjusting
            and not self.inside(self.rim, x, y)
            and not (self.session.show and self.replacing() and self.inside(self.overlay, x, y))
            and not self.capture_choice.get()
            and not self.session.live
            and not self.session.locked
            and self.policy.dismiss_on_click
            and not self.menu.visible()
            and not getattr(self, "translator_settings", None)
            and not (self.popup and self.popup.winfo_exists())
        ):
            self.stop()
        self.mouse_was_down = down

    def home(self) -> None:
        """Center the starter toolbar on the primary monitor."""
        self.position(
            (win32.primary_width() - self.tool_layout(compact=False).width) // 2,
            px(60, self.tool_scale),
        )
        self.paint()
