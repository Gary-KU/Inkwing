"""Keyboard and pointer navigation for Crow's screen-edge-aware popovers."""

import tkinter as tk

from PIL import ImageTk

from crow_overlay_app.platform import orb_host, win32
from crow_overlay_app.ui.core.menu_art import render
from crow_overlay_app.ui.core.theme import TRANSPARENT_KEY, dpi_scale, px, tokens

work_area = win32.work_area


class Menu:
    """Coordinate one popup, its submenus, and cached hover states."""

    include_in_capture = True
    compact = False

    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self.win = None
        self.stack: list[tuple[list[dict], str, int]] = []

    def visible(self) -> bool:
        return self.win is not None

    def close(self) -> None:
        """Release the local grab before destroying the popup and its artwork."""
        if self.win is not None:
            win, self.win = self.win, None
            if win.grab_current() == win:
                win.grab_release()
            win.destroy()
        self.stack.clear()
        self.frames = {}

    def open(self, rows: list[dict], theme: str, x: int, y: int) -> str:
        """Open at a screen coordinate and constrain the popup to that monitor."""
        self.close()
        self.theme = theme
        self.area = work_area(x, y)
        self.anchor = x, y
        self.base_scale = dpi_scale(self.root)
        self.margin = px(tokens(theme).space.sm, self.base_scale)
        win = self.win = tk.Toplevel(self.root, bg=TRANSPARENT_KEY)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-transparentcolor", TRANSPARENT_KEY)
        self.view = tk.Label(win, bg=TRANSPARENT_KEY, bd=0, highlightthickness=0)
        self.view.pack()
        win.bind("<Motion>", self.motion)
        win.bind("<Button-1>", self.click)
        win.bind("<Button-3>", lambda event: self.back())
        win.bind("<Escape>", lambda event: self.back())
        for key in ("Up", "Down", "Left", "Right", "Return", "space", "BackSpace"):
            win.bind("<" + key + ">", self.key)
        win.bind("<FocusOut>", lambda event: self.root.after_idle(self.check_focus, win))
        self.page(rows)
        win.grab_set()
        win.focus_force()
        return "break"

    def check_focus(self, win: tk.Toplevel) -> None:
        """Ignore queued focus events belonging to an earlier popup."""
        if self.win is not win or win.focus_displayof() == win:
            return
        if orb_host.capture_active():
            # Snipping Tool takes focus before it freezes the screen.
            self.root.after(320, self.check_focus, win)
            return
        self.close()

    def page(self, rows: list[dict], title: str = "", hover: int = -1) -> None:
        """Scale the current page to its work area before showing the window."""
        self.rows, self.title = rows, title
        self.frames = {}
        self.scale = self.base_scale
        left, top, right, bottom = self.area
        margin = self.margin
        self.hover = None
        self.highlight(hover)
        width, height = self.view.photo.width(), self.view.photo.height()
        factor = min((right - left - 2 * margin) / width, (bottom - top - 2 * margin) / height)
        if factor < 1:
            self.scale *= factor
            self.frames.clear()
            self.hover = None
            self.highlight(hover)
            width, height = self.view.photo.width(), self.view.photo.height()
        x, y = self.anchor
        # Compact pages sit beside the badge. Keep their vertical span next to it.
        if not self.compact and y + height + margin > bottom and y - height - margin >= top:
            y -= height + margin
        x = max(left + margin, min(x, right - width - margin))
        y = max(top + margin, min(y, bottom - height - margin))
        win = self.win
        win.geometry(f"{width}x{height}+{x}+{y}")
        win.update_idletasks()
        win.deiconify()
        win.update_idletasks()
        hwnd = win32.get_hwnd(win)
        win32.place(hwnd, x, y, width, height)
        win32.set_capture(hwnd, include=self.include_in_capture)

    def highlight(self, index: int) -> None:
        """Reuse the rendered page for each visited highlight position."""
        if self.hover == index:
            return
        if index not in self.frames:
            image, self.hits = render(
                self.rows, self.theme, index, self.title, self.scale, compact=self.compact
            )
            self.frames[index] = ImageTk.PhotoImage(image, master=self.win)
        self.hover = index
        self.view.photo = self.frames[index]
        self.view.configure(image=self.view.photo, cursor="hand2" if index >= 0 else "arrow")

    def hit(self, event: tk.Event) -> int:
        """Return the enabled row under the pointer, or -1."""
        x, y = event.x_root - self.view.winfo_rootx(), event.y_root - self.view.winfo_rooty()
        for index, box in enumerate(self.hits):
            if (
                box
                and box[0] <= x < box[2]
                and box[1] <= y < box[3]
                and not self.rows[index].get("disabled")
            ):
                return index
        return -1

    def motion(self, event: tk.Event) -> None:
        self.highlight(self.hit(event))

    def click(self, event: tk.Event) -> str:
        """Dismiss outside clicks and dispatch hits within the active page."""
        if not (
            self.view.winfo_rootx()
            <= event.x_root
            < self.view.winfo_rootx() + self.view.winfo_width()
            and self.view.winfo_rooty()
            <= event.y_root
            < self.view.winfo_rooty() + self.view.winfo_height()
        ):
            self.close()
        else:
            self.invoke(self.hit(event))
        return "break"

    def invoke(self, index: int) -> None:
        """Open a submenu or close the menu before invoking a command."""
        if index < 0 or self.rows[index].get("disabled"):
            return
        row = self.rows[index]
        if row.get("kind") == "back":
            self.back()
        elif "children" in row:
            self.stack.append((self.rows, self.title, index))
            title = row["label"]
            back = dict(kind="back", label=title, icon="prev")
            for key in ("literal", "label_args"):
                if key in row:
                    back[key] = row[key]
            self.page(
                [back, dict(kind="separator"), *row["children"]()], title
            )
        elif "command" in row:
            self.close()
            row["command"]()

    def back(self) -> str:
        """Restore the previous page and its selection, or dismiss the menu."""
        if self.stack:
            self.page(*self.stack.pop())
        else:
            self.close()
        return "break"

    def key(self, event: tk.Event) -> str:
        """Move between enabled rows with wrapping and keyboard activation."""
        if event.keysym in ("Left", "BackSpace"):
            return self.back()
        if event.keysym in ("Return", "space"):
            self.invoke(self.hover)
        elif event.keysym == "Right":
            if self.hover >= 0 and "children" in self.rows[self.hover]:
                self.invoke(self.hover)
        else:
            choices = [
                index
                for index, box in enumerate(self.hits)
                if box and not self.rows[index].get("disabled")
            ]
            if choices:
                step = 1 if event.keysym == "Down" else -1
                position = (
                    choices.index(self.hover) if self.hover in choices else (-1 if step == 1 else 0)
                )
                self.highlight(choices[(position + step) % len(choices)])
        return "break"
