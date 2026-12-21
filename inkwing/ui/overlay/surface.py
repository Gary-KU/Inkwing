"""Own translation, veil, resize handles, capture affinity and wheel interception."""

import queue
import time
import tkinter as tk
from typing import Protocol

from PIL import Image, ImageTk

from inkwing.config import settings, view_modes
from inkwing.config.language import ui
from inkwing.platform import orb_host, wheel, win32
from inkwing.translate.session import TranslationSession
from inkwing.ui.core import geometry as geo
from inkwing.ui.core.immersive import Fade
from inkwing.ui.core.theme import THEMES, TRANSPARENT_KEY, WHITE, ThemeTokens, dpi_scale, px, tokens
from inkwing.ui.overlay import material
from inkwing.ui.overlay.placement import dock, floating_window, inside, place, workarea
from inkwing.ui.overlay.policy import OverlayPolicy


class SurfaceActions(Protocol):
    def pause_for_resize(self) -> None: ...
    def restart(self, box: win32.Rect) -> None: ...
    def adjust_selection(self, event: tk.Event | None = None) -> str: ...
    def finish_inline(self) -> str: ...
    def consume_click(self) -> None: ...
    def reset_bar(self) -> None: ...
    def paint(self) -> None: ...


class OverlaySurface:
    """Use only the registered HWNDs for screenshot exclusion. Never hide windows to grab."""

    def __init__(
        self, root: tk.Tk, session: TranslationSession, palette: ThemeTokens, policy: OverlayPolicy,
        actions: SurfaceActions, keys: queue.Queue, neighbors: tuple[tk.Toplevel, ...],
        scroll_lock: wheel.WheelLock,
    ) -> None:
        self.root, self.session, self.tokens = root, session, palette
        self.policy, self.actions, self.keys = policy, actions, keys
        self.neighbors = neighbors
        self.capture_enabled = view_modes.capture_enabled()
        self.opening: win32.Rect | None = None
        self.progress = False
        self.frame = 0
        self.window = floating_window(root)
        self.pane = tk.Label(self.window, bg=TRANSPARENT_KEY, bd=0)
        self.pane.pack(fill="both", expand=True)
        self.pane.bind("<Double-ButtonRelease-1>", lambda _: actions.finish_inline())
        self.veil = floating_window(root)
        self.veil.attributes("-transparentcolor", "")
        self.rim = floating_window(root)
        self.outline = tk.Canvas(
            self.rim, bg=TRANSPARENT_KEY, highlightthickness=0, bd=0, cursor="fleur"
        )
        self.outline.pack(fill="both", expand=True)
        self._adjusting = None
        self._editing_bounds = False
        self.focus_dark = None
        self.allow_shade = True
        self.scroll_lock = scroll_lock
        self.scroll_mode = settings.scroll_mode()
        self.wait_scroll_mode = settings.scroll_mode(waiting=True)
        self._applied_scroll: str | None = None
        self._focus: orb_host.SelectionFocus | None = None
        self.overlay_fade = Fade(self.window)
        self.outline.bind("<Motion>", self.rim_hover)
        self.outline.bind("<ButtonPress-1>", self.rim_down)
        self.outline.bind("<B1-Motion>", self.rim_drag)
        self.outline.bind("<ButtonRelease-1>", self.rim_up)
        for window in (self.window, self.rim):
            window.bind("<ButtonRelease-3>", actions.adjust_selection)

    @property
    def tool_scale(self) -> float:
        return dpi_scale(self.root)

    def apply_theme(self, palette: ThemeTokens) -> None:
        self.tokens = palette

    def visible(self) -> bool:
        return bool(self.window.winfo_ismapped())

    def contains(self, x: int, y: int) -> bool:
        return inside(self.rim, x, y) or (
            self.session.show and self.replacing() and inside(self.window, x, y)
        )

    @property
    def resizing(self) -> bool:
        return self._editing_bounds or self._adjusting is not None

    def edit_bounds(self, box: win32.Rect) -> None:
        """Expose the existing handles over the source while the projection is hidden."""
        dark = self.tokens.dark if self.focus_dark is None else self.focus_dark
        self.hide_layer()
        self._editing_bounds = True
        self.focus_dark = dark
        self.draw_rim(box, dark)

    def release_selection(self) -> None:
        self._focus = None
        self._applied_scroll = None
        self.scroll_lock.close()
        self._adjusting = None
        self._editing_bounds = False
        if self.outline.grab_current() == self.outline:
            self.outline.grab_release()

    def prepare_selection(self) -> None:
        """Remember the foreground window before the picker takes focus."""
        if self.policy.dismiss_on_click:
            self._focus = orb_host.SelectionFocus()

    def left_source(self) -> bool:
        return self._focus is not None and self._focus.left(self.scroll_lock.source)

    def select(self, box: win32.Rect) -> None:
        if self._focus is None:
            self.prepare_selection()
        self.allow_shade = True
        self.scroll_lock.select(box)
        self._applied_scroll = None
        self.refresh_scroll(preserve=False)

    @property
    def effective_scroll_mode(self) -> str:
        return self.scroll_mode if self.session.result_ready else self.wait_scroll_mode

    def set_scroll(self, mode: str, *, waiting: bool = False) -> None:
        if waiting:
            self.wait_scroll_mode = mode
        else:
            self.scroll_mode = mode
        self.refresh_scroll(preserve=False)

    def refresh_scroll(self, *, preserve: bool = True) -> None:
        mode = self.effective_scroll_mode
        if (
            self.policy.wheel and self.session.region and self.session.phase == "run"
            and mode != self._applied_scroll
        ):
            keep_owner = preserve and self._applied_scroll is not None
            self._applied_scroll = mode
            self.scroll_lock.watch_selection(
                self.session.region, self.keys,
                dismiss_scroll=mode == settings.SCROLL_DISMISS,
                lock_scroll=mode == settings.SCROLL_LOCK,
                keep_scroll=mode == settings.SCROLL_ALLOW,
                preserve=keep_owner,
            )

    def reset_scroll_notice(self) -> None:
        if self.scroll_lock.selection is not None:
            self.scroll_lock.selection.scrolled = False

    def owns_dismiss(self, request: wheel.SelectionDismiss) -> bool:
        return self.scroll_lock.selection is request

    @property
    def scroll_active(self) -> bool:
        return self.scroll_lock.locked

    def owns(self, click: wheel.InlineClick) -> bool:
        return self.scroll_lock.gesture is click

    @property
    def opacity(self) -> float:
        return self.overlay_fade.target

    def peek(self, original: bool) -> None:
        self.inline_clicks(not original)
        self.overlay_fade.set(0.0 if original else 1.0, 0.15)

    def allow_focus(self) -> None:
        self.allow_shade = True

    def suppress_shade(self) -> None:
        self.allow_shade = False
        self.veil.withdraw()
        self.rim.withdraw()

    def wait(self) -> None:
        self.refresh_scroll()
        self.hide_layer()
        if self.session.compact and self.session.view_mode == view_modes.DUAL:
            self.focus_dark = True

    def show_page(self, image: Image.Image) -> None:
        self.image = ImageTk.PhotoImage(image)
        self.pane.configure(image=self.image)

    def animate_progress(self) -> None:
        if not self.progress or not self.visible():
            return
        frame = int(time.monotonic() * 6) % 3
        if frame != self.frame:
            self.frame = frame
            self.show_page(material.progress_panel(self.focus_dark, frame, scale=self.tool_scale))

    def apply_capture(self, window: tk.Toplevel) -> bool:
        include = self.session.phase != "run" or self.capture_enabled
        return win32.set_capture(win32.get_hwnd(window), include)

    def capture_windows(self) -> list[tk.Toplevel]:
        return [
            window
            for window in (self.window, *self.neighbors, self.veil, self.rim)
            if window.winfo_ismapped()
        ]

    def change_capture(self, enabled: bool) -> None:
        previous = self.capture_enabled
        self.capture_enabled = enabled
        self.actions.consume_click()
        active = self.capture_windows()
        try:
            if not all(self.apply_capture(window) for window in active):
                raise OSError("affinity")
            if self.policy.persist:
                view_modes.save_capture(self.capture_enabled)
        except OSError:
            self.capture_enabled = previous
            for window in active:
                self.apply_capture(window)
            from tkinter import messagebox

            messagebox.showwarning(
                ui("墨翎"), ui("无法更改截图选项，已恢复之前的设置。"), parent=self.window
            )
        self.actions.paint()

    def grab_source(self, box: win32.Rect) -> Image.Image:
        # On Windows even SRCCOPY can include layered windows. Change only the
        # capture affinity, never the visible stacking order or keyboard focus.
        """Temporarily exclude intersecting surfaces while reading a live source."""
        changed = []
        try:
            if self.capture_enabled:
                x, y, right, bottom = box
                for window in self.capture_windows():
                    if window is self.veil and self.opening == box:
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

    def replacing(self) -> bool:
        return bool(
            self.session.compact
            and self.session.view_mode == view_modes.REPLACE
            and self.session.answer
            and self.session.layers
            and self.session.layers[0] is not None
            and self.window.winfo_ismapped()
        )

    def inline_clicks(self, visible: bool) -> None:
        # Use the selection's input filter so even a transparent gap in the
        # translated text can be double-clicked without opening the file behind it.
        handle = win32.get_hwnd(self.window)
        if visible and self.policy.wheel:
            # Tk can still receive clicks on the painted glyphs if the hook fails.
            passthrough = self.scroll_lock.watch(self.session.region, handle, self.keys)
        else:
            self.scroll_lock.watch()
            passthrough = True
        win32.click_through(handle, passthrough)

    def hide_layer(self) -> None:
        self.scroll_lock.panel(0, None)
        self.scroll_lock.watch()
        self.focus_dark = None
        self.veil.withdraw()
        self.rim.withdraw()
        self.window.withdraw()
        if self.overlay_fade.target != 1 or self.overlay_fade.job is not None:
            self.overlay_fade.set(1.0)
        self.actions.reset_bar()

    def shade(self, area: win32.Rect, opening: win32.Rect) -> None:
        left, top, right, bottom = area
        self.veil.configure(bg=tokens(THEMES[1]).shadow)
        self.veil.attributes("-alpha", 0.43)
        handle = win32.get_hwnd(self.veil)
        win32.click_through(handle)
        win32.cutout(handle, area, opening)
        self.opening = opening
        place(self.veil, left, top, right - left, bottom - top)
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
        place(self.rim, x - 6, y - 6, width + 12, height + 12)
        self.apply_capture(self.rim)
        self.rim.lift()

    def rim_edge(self, event: tk.Event) -> str:
        hit = self.outline.find_closest(event.x, event.y)
        return self.outline.gettags(hit[0])[0] if hit else "move"

    def rim_hover(self, event: tk.Event) -> None:
        if self._adjusting:
            return
        edge = self.rim_edge(event)
        cursor = {
            "n": "sb_v_double_arrow",
            "s": "sb_v_double_arrow",
            "e": "sb_h_double_arrow",
            "w": "sb_h_double_arrow",
            "nw": "size_nw_se",
            "se": "size_nw_se",
            "ne": "size_ne_sw",
            "sw": "size_ne_sw",
        }
        self.outline.configure(cursor=cursor.get(edge, "fleur"))

    def rim_down(self, event: tk.Event) -> None:
        if self.session.phase != "run" or not self.session.region:
            return
        self.actions.consume_click()
        self._adjusting = (
            self.session.region,
            workarea(self.session.region),
            self.rim_edge(event),
            event.x_root,
            event.y_root,
            self.focus_dark,
        )
        self.outline.grab_set()

    def rim_drag(self, event: tk.Event) -> None:
        if not self._adjusting:
            return
        initial, area, edge, x, y, dark = self._adjusting
        box = geo.resize(initial, area, edge, event.x_root - x, event.y_root - y)
        if box == self.session.region:
            return
        if self.window.winfo_ismapped():
            self.actions.pause_for_resize()
            self.scroll_lock.panel(0, None)
            self.window.withdraw()
        self.session.region = box
        if not self._editing_bounds:
            self.shade(area, box)
        self.draw_rim(box, dark)

    def rim_up(self, event: tk.Event) -> None:
        if not self._adjusting:
            return
        self.rim_drag(event)
        editing = self._editing_bounds
        self._adjusting = None
        self._editing_bounds = False
        self.actions.consume_click()
        if self.outline.grab_current() == self.outline:
            self.outline.grab_release()
        if editing or not self.window.winfo_ismapped():
            self.actions.restart(self.session.region)

    def draw_layer(
        self, bar_size: tuple[int, int], status: str = ""
    ) -> tuple[int, int] | None:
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
            else self.session.layers[0 if self.session.view_mode == view_modes.REPLACE else 1]
        )
        work = workarea(self.session.region)
        panel = positions = None
        bilingual = self.session.view_mode == view_modes.DUAL
        self.focus_dark = True if bilingual else None
        if (bilingual or status) and self.session.cached:
            work_left, work_top, work_right, work_bottom = work
            space = (work_right - work_left, work_bottom - work_top)
            panel = material.focus_panel(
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
                    bar_size,
                    self.session.pinned,
                )
            if positions:
                (x, y), bar_pos = positions
            else:
                # A near-full-screen crop may have no exterior space. Stack the texts.
                bounds = material.text_bounds(*self.session.cached)
                panel = material.focus_panel(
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
                return None
            image = self.session.layers[2]
            if image is None or image.width > work[2] - work[0]:
                return None
            x = min(max(work[0], x), work[2] - image.width)
            if y - image.height - 6 >= work[1]:
                y -= image.height + 6
            elif bottom + image.height + 6 <= work[3]:
                y = bottom + 6
            else:
                return None
        inline = (
            self.session.view_mode == view_modes.REPLACE and not status and image is self.session.layers[0]
        )
        if inline and self.session.cached:
            self.focus_dark = (
                self.session.cached[0].convert("L").resize((1, 1)).getpixel((0, 0)) < 128
            )
        self.actions.reset_bar()
        if inline and not self.window.winfo_ismapped():
            self.overlay_fade.set(0.01)
        elif not inline:
            self.overlay_fade.set(1.0)
        self.progress = bool(positions and status and self.session.busy)
        self.frame = 0
        self.show_page(image)
        place(self.window, x, y, image.width, image.height)
        self.apply_capture(self.window)
        if inline:
            self.overlay_fade.set(1.0, 0.15)
        if panel and self.allow_shade and bilingual:
            self.shade(work, self.session.region)
            if positions:
                self.draw_rim(self.session.region, self.focus_dark)
            self.window.lift()
        self.inline_clicks(inline)
        self.scroll_lock.panel(win32.get_hwnd(self.window), (x, y, x + image.width, y + image.height))
        if not positions:
            bounds = (
                min(x, self.session.region[0]),
                min(y, self.session.region[1]),
                max(x + image.width, right),
                max(y + image.height, bottom),
            )
            bar_pos = dock(bounds, *bar_size, work, self.session.pinned, center=True)
        return bar_pos
