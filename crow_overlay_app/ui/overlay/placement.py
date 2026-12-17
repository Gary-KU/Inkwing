"""Place topmost windows in physical desktop coordinates, including negative origins."""

import tkinter as tk

from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core.theme import TRANSPARENT_KEY


def floating_window(root: tk.Tk) -> tk.Toplevel:
    window = tk.Toplevel(root)
    window.withdraw()
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    window.configure(bg=TRANSPARENT_KEY)
    window.attributes("-transparentcolor", TRANSPARENT_KEY)
    return window


def place(window: tk.Toplevel, x: int, y: int, width: int, height: int) -> None:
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


def workarea(rect: win32.Rect) -> win32.Rect:
    area = win32.monitor_work_area(rect)
    if area:
        return area
    x, y, width, height = win32.virtual_screen()
    return x, y, x + width, y + height


def dock(
    rect: win32.Rect, width: int, height: int, area: win32.Rect,
    pinned: tuple[int, int] | None, *, center: bool = False
) -> tuple[int, int]:
    """Choose the on-screen location with the smallest overlap with the source."""
    x, y, right, bottom = rect
    work_left, work_top, work_right, work_bottom = area

    def clamp(target_x: int, target_y: int) -> tuple[int, int]:
        return max(work_left, min(target_x, work_right - width)), max(
            work_top, min(target_y, work_bottom - height)
        )

    if pinned:
        return clamp(*pinned)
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

    def overlap(point: tuple[int, int]) -> int:
        target_x, target_y = point
        return max(0, min(target_x + width, right) - max(target_x, x)) * max(
            0, min(target_y + height, bottom) - max(target_y, y)
        )

    return min([clamp(*point) for point in candidates], key=overlap)


def inside(window: tk.Toplevel, x: int, y: int) -> bool:
    if not window.winfo_ismapped():
        return False
    left, top, right, bottom = win32.window_rect(window)
    return left <= x < right and top <= y < bottom
