"""Position the overlay windows, route dragging and guard capture visibility."""

import tkinter as tk

from PIL import ImageTk

from crow_overlay_app.platform import focus, win32
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.ui import layout as geo
from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui.theme import THEMES, TRANSPARENT_KEY, WHITE, tokens, px


class OverlayWindows:
    def build_windows(self) -> None:
        self.bar = self.window()
        self.canvas = tk.Canvas(self.bar, bg=TRANSPARENT_KEY, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.overlay = self.window()
        self.pane = tk.Label(self.overlay, bg=TRANSPARENT_KEY, bd=0)
        self.pane.pack(fill="both", expand=True)
        self.veil = self.window()
        self.veil.attributes("-transparentcolor", "")
        self.rim = self.window()
        self.outline = tk.Canvas(self.rim, bg=TRANSPARENT_KEY, highlightthickness=0, bd=0, cursor="fleur")
        self.outline.pack(fill="both", expand=True)
        self.adjusting = None
        self.focus_dark = None
        self.allow_shade = True
        self.scroll_lock = focus.WheelLock()
        self.scroll_enabled = focus.preference(focus.LOCK)
        self.immersive = focus.preference(focus.IMMERSIVE)
        self.bar_fade = focus.Fade(self.bar)
        self.overlay_fade = focus.Fade(self.overlay)
        self.autohide = focus.AutoHide()
        self.outline.bind("<Motion>", self.rim_hover)
        self.outline.bind("<ButtonPress-1>", self.rim_down)
        self.outline.bind("<B1-Motion>", self.rim_drag)
        self.outline.bind("<ButtonRelease-1>", self.rim_up)
        self.selector = tk.Toplevel(self.root)
        self.selector.withdraw()
        self.selector.overrideredirect(True)
        self.selector.configure(bg=self.tokens.selector)
        self.selector.attributes("-topmost", True)
        self.selector.attributes("-alpha", 0.29)
        self.selection_canvas = tk.Canvas(
            self.selector, bg=self.tokens.selector, cursor="crosshair", highlightthickness=0
        )
        self.selection_canvas.pack(fill="both", expand=True)
        self.anchor = None

    def window(self):
        w = tk.Toplevel(self.root)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=TRANSPARENT_KEY)
        w.attributes("-transparentcolor", TRANSPARENT_KEY)
        return w

    def place(self, w, x, y, width, height):
        if w.winfo_ismapped() and (
            w.winfo_rootx(),
            w.winfo_rooty(),
            w.winfo_width(),
            w.winfo_height(),
        ) == (x, y, width, height):
            return
        w.geometry(f"{width}x{height}+{x}+{y}")
        w.update_idletasks()
        w.deiconify()
        w.update_idletasks()
        win32.place(win32.get_hwnd(w), x, y, width, height)

    def apply_capture(self, w):
        include = self.capture_choice.get() and self.session.phase == "run"
        return win32.set_capture(win32.get_hwnd(w), include)

    def capture_windows(self):
        return [
            w
            for w in (self.overlay, self.bar, self.card, self.veil, self.rim)
            if w.winfo_ismapped()
        ]

    def change_capture(self):
        self.mouse_was_down = True
        active = self.capture_windows()
        try:
            if not all(self.apply_capture(w) for w in active):
                raise OSError("affinity")
            if self.policy.persist:
                pr.save_capture(self.capture_choice.get())
        except OSError:
            self.capture_choice.set(not self.capture_choice.get())
            for w in active:
                self.apply_capture(w)
            from tkinter import messagebox

            messagebox.showwarning(
                "小乌鸦", "无法更改截图选项，已恢复之前的设置。", parent=self.bar
            )
        self.paint()

    def grab_source(self, box):
        # On Windows even SRCCOPY can include layered windows. Change only the
        # capture affinity, never the visible stacking order or keyboard focus.
        changed = []
        try:
            if self.capture_choice.get():
                x, y, r, b = box
                for w in self.capture_windows():
                    if w is self.veil and getattr(w, "opening", None) == box:
                        continue
                    l, t, e, d = win32.window_rect(w)
                    if r <= l or x >= e or b <= t or y >= d:
                        continue
                    if not win32.set_capture(win32.get_hwnd(w)):
                        raise OSError("affinity")
                    changed.append(w)
                if changed:
                    win32.flush()
            return win32.grab_region(box)
        finally:
            for w in changed:
                self.apply_capture(w)

    def bar_opacity(self):
        return self.tokens.overlay_alpha

    def reset_bar(self):
        self.autohide.reset()
        if self.bar_fade.target != self.bar_opacity() or self.bar_fade.job is not None:
            self.bar_fade.set(self.bar_opacity())

    def replacing(self):
        return bool(
            self.session.compact
            and self.session.view_mode == pr.REPLACE
            and self.session.answer
            and self.session.layers
            and self.session.layers[0] is not None
            and self.overlay.winfo_ismapped()
        )

    def hide_layer(self):
        self.focus_dark = None
        self.veil.withdraw()
        self.rim.withdraw()
        self.overlay.withdraw()
        if self.overlay_fade.target != 1 or self.overlay_fade.job is not None:
            self.overlay_fade.set(1.0)
        self.reset_bar()

    def shade(self, area, dark, opening=None):
        a, b, r, d = area
        self.veil.configure(bg=tokens(THEMES[int(dark)]).shadow if dark else tokens(THEMES[0]).frost)
        self.veil.attributes("-alpha", 0.56 if dark else 0.58)
        h = win32.get_hwnd(self.veil)
        win32.click_through(h)
        win32.cutout(h, area, opening)
        self.veil.opening = opening
        self.place(self.veil, a, b, r - a, d - b)
        self.apply_capture(self.veil)

    def draw_rim(self, box, dark):
        x, y, r, b = box
        w, h = r - x, b - y
        accent = tokens(THEMES[int(dark)]).mark
        self.outline.delete("all")
        self.outline.create_rectangle(5, 5, w + 7, h + 7, outline=accent, width=2, tags="move")
        for col, xx in zip(("w", "", "e"), (5, w // 2 + 6, w + 7)):
            for row, yy in zip(("n", "", "s"), (5, h // 2 + 6, h + 7)):
                if col or row:
                    self.outline.create_oval(
                        xx - 4,
                        yy - 4,
                        xx + 4,
                        yy + 4,
                        fill=WHITE,
                        outline=accent,
                        width=2,
                        tags=row + col,
                    )
        self.place(self.rim, x - 6, y - 6, w + 12, h + 12)
        self.apply_capture(self.rim)
        self.rim.lift()

    def workarea(self, rect):
        return win32.monitor_work_area(rect) or (
            self.desktop_left,
            self.desktop_top,
            self.desktop_left + self.desktop_width,
            self.desktop_top + self.desktop_height,
        )

    def dock(self, rect, w, h, area, center=False):
        x, y, r, b = rect
        l, t, e, d = area

        def clamp(a, b):
            return max(l, min(a, e - w)), max(t, min(b, d - h))

        if self.session.pinned:
            return clamp(*self.session.pinned)
        start = (x + r - w) // 2 if center else x
        pts = [
            (start, b + 12),
            (start, y - h - 12),
            (r + 10, y),
            (x - w - 10, y),
            (e - w, d - h),
            (l, t),
            (e - w, t),
            (l, d - h),
        ]

        def overlap(pt):
            a, c = pt
            return max(0, min(a + w, r) - max(a, x)) * max(0, min(c + h, b) - max(c, y))

        return min([clamp(*pt) for pt in pts], key=overlap)

    def grab(self, e):
        if e.widget in self.buttons or e.widget in self.icon_buttons.values():
            return
        if self.session.phase != "run" or (e.widget == self.body and e.state & 1):
            return
        if self.dragging:
            self.release(None)
        self.dragging = [
            e.widget,
            e.x_root,
            e.y_root,
            win32.window_rect(self.card if self.card.winfo_ismapped() else self.bar)[0],
            win32.window_rect(self.bar)[1],
            False,
            (e.x,e.y),
        ]
        e.widget.grab_set()
        if e.widget == self.body:
            self.body.focus_set()
        self.root.after(15, self.follow, self.dragging)
        return "break"

    def shift(self, x, y):
        if not self.dragging or not self.session.region:
            return
        owner, x0, y0, left, top, moved, _ = self.dragging
        dx = x - x0
        dy = y - y0
        if not moved and max(abs(dx), abs(dy)) < 5:
            return
        self.dragging[5] = True
        self.session.pinned = left + dx, top + dy
        visible = self.card.winfo_ismapped()
        bar_w, bar_h = (
            self.tool_layout().size
        )
        w = win32.window_rect(self.card)[2] - win32.window_rect(self.card)[0] if visible else bar_w
        h = (
            win32.window_rect(self.card)[3] - win32.window_rect(self.card)[1] + bar_h + self.card_gap
            if visible
            else bar_h
        )
        a, b = self.dock(self.session.region, w, h, self.workarea((x, y, x + 1, y + 1)))
        self.session.pinned = (a, b)
        for win, xx, yy in (
            (self.bar, a + (w - bar_w) // 2, b),
            (self.card, a, b + bar_h + self.card_gap),
        ):
            if win == self.card and not visible:
                continue
            win.geometry(f"+{xx}+{yy}")
            win32.move(win32.get_hwnd(win), xx, yy)

    def follow(self, state):
        if self.dragging is not state:
            return
        if not win32.button_down():
            if state[5]:
                self.release(None)
            return
        self.shift(*self.root.winfo_pointerxy())
        self.root.after(15, self.follow, state)

    def move(self, e):
        if self.dragging:
            self.shift(e.x_root, e.y_root)
            return "break"

    def release(self, e):
        if not self.dragging:
            return
        if e:
            self.shift(e.x_root, e.y_root)
        owner, _, _, _, _, moved, point = self.dragging
        self.dragging = None
        self.mouse_was_down = True
        if owner.grab_current() == owner:
            owner.grab_release()
        if not moved and e and owner == self.canvas:
            e.x,e.y = point
            self.click(e)
        return "break"

    def bar_press(self, e):
        if self.session.phase == "run":
            return self.grab(e)
        self.click(e)
        return "break"

    def draw_layer(self, status=""):
        if (
            not self.session.compact
            or not self.session.show
            or not self.session.region
            or not (status or (self.session.answer and self.session.layers))
        ):
            self.hide_layer()
            return
        x, y, r, b = self.session.region
        image = (
            None
            if status
            else self.session.layers[0 if self.session.view_mode == pr.REPLACE else 1]
        )
        work = self.workarea(self.session.region)
        panel = positions = None
        self.focus_dark = None
        if (self.session.view_mode == pr.DUAL or status) and self.session.cached:
            a, c, e, f = work
            space = (e - a, f - c)
            panel = pr.focus_panel(
                self.session.cached[0],
                self.session.original,
                status or self.session.answer,
                space,
                scale=self.tool_scale, separate=True,
                waiting=bool(status and self.session.busy),
            )
            if panel:
                positions = geo.layout(
                    self.session.region,
                    work,
                    panel[0].size,
                    self.tool_layout(compact=True).size,
                    self.session.pinned,
                )
            if positions:
                (x, y), bar_pos = positions
            else:
                # A near-full-screen crop may have no exterior space. Stack the texts.
                bounds = pr.text_bounds(*self.session.cached)
                panel = pr.focus_panel(
                    self.session.cached[0].crop(bounds),
                    self.session.original,
                    status or self.session.answer,
                    space, scale=self.tool_scale,
                )
                if panel:
                    x = max(a, min(x + bounds[0] - px(self.tokens.space.lg+self.tokens.space.xs,self.tool_scale), e - panel[0].width))
                    y = max(
                        c,
                        min(
                            y + (bounds[1] + bounds[3] - panel[0].height) // 2, f - panel[0].height
                        ),
                    )
            if panel:
                image, self.focus_dark = panel
        if not positions or not self.allow_shade or self.session.view_mode != pr.DUAL:
            self.rim.withdraw()
        if not panel or not self.allow_shade or self.session.view_mode != pr.DUAL:
            self.veil.withdraw()
        if image is None:
            if status:
                return False
            image = self.session.layers[2]
            if image is None or image.width > work[2] - work[0]:
                return False
            x = min(max(work[0], x), work[2] - image.width)
            if y - image.height - 6 >= work[1]:
                y -= image.height + 6
            elif b + image.height + 6 <= work[3]:
                y = b + 6
            else:
                return False
        inline = (
            self.session.view_mode == pr.REPLACE and not status and image is self.session.layers[0]
        )
        if inline and self.session.cached:
            self.focus_dark = (
                self.session.cached[0].convert("L").resize((1, 1)).getpixel((0, 0)) < 128
            )
        self.reset_bar()
        if inline and not self.overlay.winfo_ismapped():
            self.overlay_fade.set(0.01)
        elif not inline:
            self.overlay_fade.set(1.0)
        self.pane.progress = bool(positions and status and self.session.busy)
        self.pane.frame = 0
        self.pane.image = ImageTk.PhotoImage(image)
        self.pane.configure(image=self.pane.image)
        self.place(self.overlay, x, y, image.width, image.height)
        self.apply_capture(self.overlay)
        if inline:
            self.overlay_fade.set(1.0, 0.15)
        if panel and self.allow_shade and self.session.view_mode == pr.DUAL:
            self.shade(work, self.focus_dark, self.session.region if positions else None)
            if positions:
                self.draw_rim(self.session.region, self.focus_dark)
            self.overlay.lift()
        win32.click_through(win32.get_hwnd(self.overlay))
        if not positions:
            bounds = (
                min(x, self.session.region[0]),
                min(y, self.session.region[1]),
                max(x + image.width, r),
                max(y + image.height, b),
            )
            bar_pos = self.dock(bounds, *self.tool_layout(compact=True).size, work, center=True)
        self.place(self.bar, *bar_pos, *self.tool_layout(compact=True).size)
        self.apply_capture(self.bar)
        self.bar.lift()
        return True

    def wait_view(self):
        self.hide_layer()
        self.session.compact = self.session.engine != tr.LOCAL
        if self.session.compact:
            self.card.withdraw()
            x, y = self.dock(
                self.session.region,
                *self.tool_layout(compact=True).size,
                self.workarea(self.session.region),
                center=True,
            )
            self.place(self.bar, x, y, *self.tool_layout(compact=True).size)
            self.apply_capture(self.bar)
        else:
            self.position(
                *self.dock(
                    self.session.region, *self.tool_layout(compact=False).size, self.workarea(self.session.region)
                )
            )

    def hide_all(self):
        self.card.withdraw()
        self.hide_layer()

    def position(self, x, y):
        self.place(
            self.bar,
            max(self.desktop_left, min(x, self.desktop_left + self.desktop_width - self.tool_layout(compact=False).width)),
            max(self.desktop_top, min(y, self.desktop_top + self.desktop_height - self.tool_layout(compact=False).height)),
            *self.tool_layout(compact=False).size,
        )
        self.apply_capture(self.bar)

    def inside(self, w, x, y):
        if not w.winfo_ismapped():
            return False
        a, b, r, d = win32.window_rect(w)
        return a <= x < r and b <= y < d
