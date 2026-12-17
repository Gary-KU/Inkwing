"""Coordinate exclusive drag selection and resizing on the virtual desktop."""

import tkinter as tk

from crow_overlay_app.platform import shortcut as crow_shortcut
from crow_overlay_app.platform import win32
from crow_overlay_app.ui import geometry as geo
from crow_overlay_app.ui.theme import WHITE, px


class SelectionController:
    def raise_picker(self) -> None:
        # Do not reactivate the application on every check. Keep the hint above
        # the picker but route mouse input through it to the selection canvas.
        for window in (self.selector, self.bar):
            if window.winfo_ismapped():
                win32.raise_window(win32.get_hwnd(window))

    def guard_picker(self, token: int) -> None:
        if self.session.phase != "pick" or token != self.session.epoch:
            return
        if not self.current_translation():
            self.stop()
            return
        if crow_shortcut.picker_obscured(win32.get_hwnd(self.selector), win32.get_hwnd(self.bar)):
            self.raise_picker()
        self.root.after(30, self.guard_picker, token)

    def end_pick(self) -> None:
        self.anchor = None
        if self.selection_canvas.grab_current() == self.selection_canvas:
            self.selection_canvas.grab_release()
        if self.session.phase == "pick":
            win32.clear_picker(win32.get_hwnd(self.selector))
        self.selector.withdraw()
        if self.session.phase == "pick":
            handle = win32.get_hwnd(self.bar)
            win32.click_through(handle, False)

    def current_translation(self) -> bool:
        return self.session.capture_ticket == self.captures.current()

    def stop(self, idle: bool = False, keep_capture: bool = False) -> None:
        """Dismiss the entire selection and invalidate outstanding work."""
        self.scroll_lock.close()
        self.tool_hint()
        self.menu.close()

        self.adjusting = None
        if self.outline.grab_current() == self.outline:
            self.outline.grab_release()
        self.session.compact = False
        self.session.layers = None
        if self.dragging:
            self.release(None)
        self.session.peeking = False
        self.expanded = False
        self.hover = ""
        self.quiet()
        self.session.cached = None
        self.session.original = ""
        self.end_pick()
        self.invalidate()
        self.session.region = None
        self.session.busy = False
        self.session.phase = "idle"
        self.session.answer = ""
        self.hide_all()
        self.bar.withdraw()
        if not keep_capture:
            self.session.capture_ticket = None
            self.captures.release()
        if idle:
            self.home()

    def begin(self, mode: bool, ticket: int | None = None) -> None:
        """Replace any existing session, then wait for the desktop capture mutex."""
        if ticket is None:
            ticket = self.captures.request(False)
        if ticket != self.captures.current():
            return
        self.stop()
        self.session.live = mode
        self.session.phase = "waiting"
        self.session.capture_ticket = ticket
        self.start_picker(self.session.epoch)
        self.workers.prepare_translation(self.session.engine)

    def position_picker_hint(self) -> None:
        """Position the visible hint using logical pixels, including after a small drag."""
        width = self.tool_layout(compact=False).width
        self.position((win32.primary_width() - width) // 2, px(38, self.tool_scale))

    def start_picker(self, token: int) -> None:
        if token != self.session.epoch or self.session.phase != "waiting":
            return
        if not self.current_translation():
            self.stop()
            return
        if not self.captures.acquire(self.session.capture_ticket):
            self.root.after(10, self.start_picker, token)
            return
        self.session.phase = "pick"
        self.ensure_result_poll()
        self.desktop_left, self.desktop_top, self.desktop_width, self.desktop_height = (
            win32.virtual_screen()
        )
        self.selection_canvas.delete("all")
        self.place(
            self.selector,
            self.desktop_left,
            self.desktop_top,
            self.desktop_width,
            self.desktop_height,
        )
        handle = win32.get_hwnd(self.selector)
        win32.activate_picker(
            handle, self.desktop_left, self.desktop_top, self.desktop_width, self.desktop_height
        )
        self.selection_canvas.focus_force()
        self.position_picker_hint()
        self.paint()
        hint_hwnd = win32.get_hwnd(self.bar)
        win32.click_through(hint_hwnd)
        self.raise_picker()
        self.root.after(16, self.guard_picker, self.session.epoch)

    def down(self, event: tk.Event) -> None:
        if self.session.phase != "pick":
            return
        if (
            self.inside(self.bar, event.x_root, event.y_root)
            and self.tool_at(
                event.x_root - win32.window_rect(self.bar)[0],
                event.y_root - win32.window_rect(self.bar)[1],
            )
            == "close"
        ):
            self.stop()
            return
        self.selection_canvas.grab_set()
        self.anchor = (event.x_root, event.y_root)
        self.bar.withdraw()

    def drag(self, event: tk.Event) -> None:
        if self.session.phase != "pick" or not self.anchor:
            return
        self.selection_canvas.delete("all")
        self.selection_canvas.create_rectangle(
            self.anchor[0] - self.desktop_left,
            self.anchor[1] - self.desktop_top,
            event.x_root - self.desktop_left,
            event.y_root - self.desktop_top,
            outline=self.tokens.mark,
            fill=WHITE,
            width=px(3, self.tool_scale),
        )

    def up(self, event: tk.Event) -> None:
        if self.session.phase != "pick" or not self.anchor:
            return
        if not self.current_translation():
            self.stop()
            return
        start_x, start_y = self.anchor
        x, y = event.x_root, event.y_root
        if abs(start_x - x) < 24 or abs(start_y - y) < 12:
            # A tap or a very short drag shouldn't let the next click hit the desktop.
            self.anchor = None
            if self.selection_canvas.grab_current() == self.selection_canvas:
                self.selection_canvas.grab_release()
            self.selection_canvas.delete("all")
            self.position_picker_hint()
            self.raise_picker()
            return
        self.start((min(start_x, x), min(start_y, y), max(start_x, x), max(start_y, y)))

    def start(self, box: win32.Rect) -> None:
        self.allow_shade = True
        self.session.pinned = self.session.pinned if self.session.locked else None
        self.session.cached = None
        self.session.original = ""
        self.end_pick()
        self.session.region = box
        self.session.phase = "run"
        self.session.first_result_seen = False
        self.ensure_result_poll()
        self.session.paused = False
        self.session.show = True
        self.session.last = None
        # Resolve the original window after removing the picker and before placing any HUD.
        self.scroll_lock.select(box)
        if self.scroll_enabled and self.policy.wheel:
            self.scroll_lock.enable(True)
        self.wait_view()
        self.ensure_interaction()
        self.paint("读字中…")
        self.root.after(32, self.scan, self.session.epoch)

    def rim_edge(self, event: tk.Event) -> str:
        hit = self.outline.find_closest(event.x, event.y)
        return self.outline.gettags(hit[0])[0] if hit else "move"

    def rim_hover(self, event: tk.Event) -> None:
        if self.adjusting:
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
        self.mouse_was_down = True
        self.adjusting = (
            self.session.region,
            self.workarea(self.session.region),
            self.rim_edge(event),
            event.x_root,
            event.y_root,
            self.focus_dark,
        )
        self.outline.grab_set()

    def rim_drag(self, event: tk.Event) -> None:
        if not self.adjusting:
            return
        initial, area, edge, x, y, dark = self.adjusting
        box = geo.resize(initial, area, edge, event.x_root - x, event.y_root - y)
        if box == self.session.region:
            return
        if self.overlay.winfo_ismapped():
            self.invalidate()
            self.session.busy = False
            self.overlay.withdraw()
            self.bar.withdraw()
        self.session.region = box
        self.shade(area, box)
        self.draw_rim(box, dark)

    def rim_up(self, event: tk.Event) -> None:
        if not self.adjusting:
            return
        self.rim_drag(event)
        self.adjusting = None
        self.mouse_was_down = True
        if self.outline.grab_current() == self.outline:
            self.outline.grab_release()
        if not self.overlay.winfo_ismapped():
            box = self.session.region
            self.stop(keep_capture=True)
            self.start(box)
