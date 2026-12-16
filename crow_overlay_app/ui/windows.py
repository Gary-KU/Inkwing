"""Position the overlay windows, route dragging and guard capture visibility."""

import tkinter as tk

from PIL import Image, ImageTk

from crow_overlay_app.config import settings
from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import wheel, win32
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.ui import geometry as geo
from crow_overlay_app.ui import immersive
from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui.theme import THEMES, TRANSPARENT_KEY, WHITE, px, tokens


class OverlayWindows:
    def build_windows(self) -> None:
        self.bar = self.window()
        self.canvas = tk.Canvas(self.bar, bg=TRANSPARENT_KEY, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.overlay = self.window()
        self.pane = tk.Label(self.overlay, bg=TRANSPARENT_KEY, bd=0)
        self.pane.pack(fill="both", expand=True)
        self.pane.bind("<Double-ButtonRelease-1>", self.finish_inline)
        self.veil = self.window()
        self.veil.attributes("-transparentcolor", "")
        self.rim = self.window()
        self.outline = tk.Canvas(
            self.rim, bg=TRANSPARENT_KEY, highlightthickness=0, bd=0, cursor="fleur"
        )
        self.outline.pack(fill="both", expand=True)
        self.adjusting = None
        self.focus_dark = None
        self.allow_shade = True
        self.scroll_lock = wheel.WheelLock()
        self.scroll_enabled = settings.read_flag(settings.LOCK_SCROLL)
        self.immersive = settings.read_flag(settings.IMMERSIVE)
        self.bar_fade = immersive.Fade(self.bar)
        self.overlay_fade = immersive.Fade(self.overlay)
        self.autohide = immersive.AutoHide()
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

    def window(self) -> tk.Toplevel:
        window = tk.Toplevel(self.root)
        window.withdraw()
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        window.configure(bg=TRANSPARENT_KEY)
        window.attributes("-transparentcolor", TRANSPARENT_KEY)
        return window

    def place(self, window: tk.Toplevel, x: int, y: int, width: int, height: int) -> None:
        if window.winfo_ismapped() and (
            window.winfo_rootx(),
            window.winfo_rooty(),
            window.winfo_width(),
            window.winfo_height(),
        ) == (x, y, width, height):
            return
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.update_idletasks()
        window.deiconify()
        window.update_idletasks()
        win32.place(win32.get_hwnd(window), x, y, width, height)

    def apply_capture(self, window: tk.Toplevel) -> bool:
        include = self.capture_choice.get() and self.session.phase == "run"
        return win32.set_capture(win32.get_hwnd(window), include)

    def capture_windows(self) -> list[tk.Toplevel]:
        return [
            window
            for window in (self.overlay, self.bar, self.card, self.veil, self.rim)
            if window.winfo_ismapped()
        ]

    def change_capture(self) -> None:
        self.mouse_was_down = True
        active = self.capture_windows()
        try:
            if not all(self.apply_capture(window) for window in active):
                raise OSError("affinity")
            if self.policy.persist:
                pr.save_capture(self.capture_choice.get())
        except OSError:
            self.capture_choice.set(not self.capture_choice.get())
            for window in active:
                self.apply_capture(window)
            from tkinter import messagebox

            messagebox.showwarning(
                ui("墨翎"), ui("无法更改截图选项，已恢复之前的设置。"), parent=self.bar
            )
        self.paint()

    def grab_source(self, box: win32.Rect) -> Image.Image:
        # On Windows even SRCCOPY can include layered windows. Change only the
        # capture affinity, never the visible stacking order or keyboard focus.
        """Temporarily exclude intersecting surfaces while reading a live source."""
        changed = []
        try:
            if self.capture_choice.get():
                x, y, right, bottom = box
                for window in self.capture_windows():
                    if window is self.veil and getattr(window, "opening", None) == box:
                        continue
                    win_left, win_top, win_right, win_bottom = win32.window_rect(window)
                    if right <= win_left or x >= win_right or bottom <= win_top or y >= win_bottom:
                        continue
                    if not win32.set_capture(win32.get_hwnd(window)):
                        raise OSError("affinity")
                    changed.append(window)
                if changed:
                    win32.flush()
            return win32.grab_region(box)
        finally:
            for window in changed:
                self.apply_capture(window)

    def bar_opacity(self) -> float:
        return self.tokens.overlay_alpha

    def reset_bar(self) -> None:
        self.autohide.reset()
        if self.bar_fade.target != self.bar_opacity() or self.bar_fade.job is not None:
            self.bar_fade.set(self.bar_opacity())

    def replacing(self) -> bool:
        return bool(
            self.session.compact
            and self.session.view_mode == pr.REPLACE
            and self.session.answer
            and self.session.layers
            and self.session.layers[0] is not None
            and self.overlay.winfo_ismapped()
        )

    def finish_inline(self, event=None) -> str:
        if (
            self.session.phase == "run"
            and self.session.show
            and not self.session.peeking
            and self.replacing()
            and self.current_translation()
            and not self.dragging
            and not self.adjusting
            and not self.menu.visible()
            and not getattr(self, "translator_settings", None)
            and not (self.popup and self.popup.winfo_exists())
        ):
            self.stop()
        return "break"

    def inline_clicks(self, visible: bool) -> None:
        # Use the selection's input filter so even a transparent gap in the
        # translated text can be double-clicked without opening the file behind it.
        handle = win32.get_hwnd(self.overlay)
        if visible and self.policy.wheel:
            # Tk can still receive clicks on the painted glyphs if the hook fails.
            passthrough = self.scroll_lock.watch(self.session.region, handle, self.keys)
        else:
            self.scroll_lock.watch()
            passthrough = True
        win32.click_through(handle, passthrough)

    def hide_layer(self) -> None:
        self.scroll_lock.watch()
        self.focus_dark = None
        self.veil.withdraw()
        self.rim.withdraw()
        self.overlay.withdraw()
        if self.overlay_fade.target != 1 or self.overlay_fade.job is not None:
            self.overlay_fade.set(1.0)
        self.reset_bar()

    def shade(self, area: win32.Rect, opening: win32.Rect) -> None:
        left, top, right, bottom = area
        self.veil.configure(bg=tokens(THEMES[1]).shadow)
        self.veil.attributes("-alpha", 0.43)
        handle = win32.get_hwnd(self.veil)
        win32.click_through(handle)
        win32.cutout(handle, area, opening)
        self.veil.opening = opening
        self.place(self.veil, left, top, right - left, bottom - top)
        self.apply_capture(self.veil)

    def draw_rim(self, box: win32.Rect, dark: bool) -> None:
        x, y, right, bottom = box
        width, height = right - x, bottom - y
        accent = tokens(THEMES[int(dark)]).mark
        self.outline.delete("all")
        self.outline.create_rectangle(
            5, 5, width + 7, height + 7, outline=accent, width=2, tags="move"
        )
        for col, grip_x in zip(("w", "", "e"), (5, width // 2 + 6, width + 7)):
            for row, grip_y in zip(("n", "", "s"), (5, height // 2 + 6, height + 7)):
                if col or row:
                    self.outline.create_oval(
                        grip_x - 4,
                        grip_y - 4,
                        grip_x + 4,
                        grip_y + 4,
                        fill=WHITE,
                        outline=accent,
                        width=2,
                        tags=row + col,
                    )
        self.place(self.rim, x - 6, y - 6, width + 12, height + 12)
        self.apply_capture(self.rim)
        self.rim.lift()

    def workarea(self, rect: win32.Rect) -> win32.Rect:
        return win32.monitor_work_area(rect) or (
            self.desktop_left,
            self.desktop_top,
            self.desktop_left + self.desktop_width,
            self.desktop_top + self.desktop_height,
        )

    def dock(
        self, rect: win32.Rect, width: int, height: int, area: win32.Rect, center: bool = False
    ) -> tuple[int, int]:
        """Choose the on-screen location with the smallest overlap with the source."""
        x, y, right, bottom = rect
        work_left, work_top, work_right, work_bottom = area

        def clamp(target_x, target_y):
            return max(work_left, min(target_x, work_right - width)), max(
                work_top, min(target_y, work_bottom - height)
            )

        if self.session.pinned:
            return clamp(*self.session.pinned)
        start = (x + right - width) // 2 if center else x
        candidates = [
            (start, bottom + 12),
            (start, y - height - 12),
            (right + 10, y),
            (x - width - 10, y),
            (work_right - width, work_bottom - height),
            (work_left, work_top),
            (work_right - width, work_top),
            (work_left, work_bottom - height),
        ]

        def overlap(point):
            target_x, target_y = point
            return max(0, min(target_x + width, right) - max(target_x, x)) * max(
                0, min(target_y + height, bottom) - max(target_y, y)
            )

        return min([clamp(*point) for point in candidates], key=overlap)

    def grab(self, event: tk.Event) -> str | None:
        if event.widget in self.buttons or event.widget in self.icon_buttons.values():
            return
        if self.session.phase != "run" or (event.widget == self.body and event.state & 1):
            return
        if self.dragging:
            self.release(None)
        self.dragging = [
            event.widget,
            event.x_root,
            event.y_root,
            win32.window_rect(self.card if self.card.winfo_ismapped() else self.bar)[0],
            win32.window_rect(self.bar)[1],
            False,
            (event.x, event.y),
        ]
        event.widget.grab_set()
        if event.widget == self.body:
            self.body.focus_set()
        self.root.after(15, self.follow, self.dragging)
        return "break"

    def shift(self, x: int, y: int) -> None:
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
        bar_w, bar_h = self.tool_layout().size
        width = (
            win32.window_rect(self.card)[2] - win32.window_rect(self.card)[0] if visible else bar_w
        )
        height = (
            win32.window_rect(self.card)[3]
            - win32.window_rect(self.card)[1]
            + bar_h
            + self.card_gap
            if visible
            else bar_h
        )
        target_x, target_y = self.dock(
            self.session.region, width, height, self.workarea((x, y, x + 1, y + 1))
        )
        self.session.pinned = (target_x, target_y)
        for window, new_x, new_y in (
            (self.bar, target_x + (width - bar_w) // 2, target_y),
            (self.card, target_x, target_y + bar_h + self.card_gap),
        ):
            if window == self.card and not visible:
                continue
            window.geometry(f"+{new_x}+{new_y}")
            win32.move(win32.get_hwnd(window), new_x, new_y)

    def follow(self, state: list) -> None:
        if self.dragging is not state:
            return
        if not win32.button_down():
            if state[5]:
                self.release(None)
            return
        self.shift(*self.root.winfo_pointerxy())
        self.root.after(15, self.follow, state)

    def move(self, event: tk.Event) -> str | None:
        if self.dragging:
            self.shift(event.x_root, event.y_root)
            return "break"

    def release(self, event: tk.Event | None) -> str | None:
        if not self.dragging:
            return
        if event:
            self.shift(event.x_root, event.y_root)
        owner, _, _, _, _, moved, point = self.dragging
        self.dragging = None
        self.mouse_was_down = True
        if owner.grab_current() == owner:
            owner.grab_release()
        if not moved and event and owner == self.canvas:
            event.x, event.y = point
            self.click(event)
        return "break"

    def bar_press(self, event: tk.Event) -> str | None:
        if self.session.phase == "run":
            return self.grab(event)
        self.click(event)
        return "break"

    def draw_layer(self, status: str = "") -> bool | None:
        """Position a translation in its original column or next to the selection."""
        if (
            not self.session.compact
            or not self.session.show
            or not self.session.region
            or not (status or (self.session.answer and self.session.layers))
        ):
            self.hide_layer()
            return
        x, y, right, bottom = self.session.region
        image = (
            None
            if status
            else self.session.layers[0 if self.session.view_mode == pr.REPLACE else 1]
        )
        work = self.workarea(self.session.region)
        panel = positions = None
        bilingual = self.session.view_mode == pr.DUAL
        self.focus_dark = True if bilingual else None
        if (bilingual or status) and self.session.cached:
            work_left, work_top, work_right, work_bottom = work
            space = (work_right - work_left, work_bottom - work_top)
            panel = pr.focus_panel(
                self.session.cached[0],
                self.session.original,
                status or self.session.answer,
                space,
                scale=self.tool_scale,
                dark=self.focus_dark,
                separate=True,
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
                    space,
                    dark=self.focus_dark,
                    scale=self.tool_scale,
                )
                if panel:
                    x = max(
                        work_left,
                        min(
                            x
                            + bounds[0]
                            - px(self.tokens.space.lg + self.tokens.space.xs, self.tool_scale),
                            work_right - panel[0].width,
                        ),
                    )
                    y = max(
                        work_top,
                        min(
                            y + (bounds[1] + bounds[3] - panel[0].height) // 2,
                            work_bottom - panel[0].height,
                        ),
                    )
            if panel:
                image, self.focus_dark = panel
        if not positions or not self.allow_shade or not bilingual:
            self.rim.withdraw()
        if not panel or not self.allow_shade or not bilingual:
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
            elif bottom + image.height + 6 <= work[3]:
                y = bottom + 6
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
        if panel and self.allow_shade and bilingual:
            self.shade(work, self.session.region)
            if positions:
                self.draw_rim(self.session.region, self.focus_dark)
            self.overlay.lift()
        self.inline_clicks(inline)
        if not positions:
            bounds = (
                min(x, self.session.region[0]),
                min(y, self.session.region[1]),
                max(x + image.width, right),
                max(y + image.height, bottom),
            )
            bar_pos = self.dock(bounds, *self.tool_layout(compact=True).size, work, center=True)
        self.place(self.bar, *bar_pos, *self.tool_layout(compact=True).size)
        self.apply_capture(self.bar)
        self.bar.lift()
        return True

    def wait_view(self) -> None:
        self.hide_layer()
        self.session.compact = self.session.engine != tr.OCR_ONLY
        if self.session.compact:
            if self.session.view_mode == pr.DUAL:
                self.focus_dark = True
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
                    self.session.region,
                    *self.tool_layout(compact=False).size,
                    self.workarea(self.session.region),
                )
            )

    def hide_all(self) -> None:
        self.card.withdraw()
        self.hide_layer()

    def position(self, x: int, y: int) -> None:
        self.place(
            self.bar,
            max(
                self.desktop_left,
                min(
                    x,
                    self.desktop_left + self.desktop_width - self.tool_layout(compact=False).width,
                ),
            ),
            max(
                self.desktop_top,
                min(
                    y,
                    self.desktop_top + self.desktop_height - self.tool_layout(compact=False).height,
                ),
            ),
            *self.tool_layout(compact=False).size,
        )
        self.apply_capture(self.bar)

    def inside(self, window: tk.Toplevel, x: int, y: int) -> bool:
        if not window.winfo_ismapped():
            return False
        left, top, right, bottom = win32.window_rect(window)
        return left <= x < right and top <= y < bottom
