"""Animate the floating toolbar and decide its visibility on the Tk thread."""

import time

from crow_overlay_app.platform.win32 import Rect


class Fade:
    """One interruptible Tk opacity animation per window."""

    def __init__(self, window):
        self.window = window
        self.alpha = self.target = 1.0
        self.job = None

    def set(self, target: float, duration: float = 0) -> None:
        if duration and target == self.target:
            return
        if self.job is not None:
            self.window.after_cancel(self.job)
            self.job = None
        self.target = target
        initial = self.alpha
        start = time.monotonic()

        def step():
            self.job = None
            t = min(1.0, (time.monotonic() - start) / duration) if duration else 1.0
            self.alpha = target if t == 1 else initial + (target - initial) * t * t * (3 - 2 * t)
            self.window.attributes("-alpha", self.alpha)
            if t < 1:
                self.job = self.window.after(15, step)

        step()


def near(box: Rect, x: int, y: int, margin: int = 20) -> bool:
    left, top, right, bottom = box
    return left - margin <= x < right + margin and top - margin <= y < bottom + margin


class AutoHide:
    """A still pointer left at the end of a selection shouldn't pin the bar."""

    def __init__(self, bar_margin: int = 10) -> None:
        self.bar_margin = bar_margin
        self.reset()

    def reset(self) -> None:
        self.point = None
        self.until = time.monotonic() + 1.5

    def visible(self, region: Rect, bar: Rect, x: int, y: int, hold: bool = False) -> bool:
        now = time.monotonic()
        if hold or near(bar, x, y, self.bar_margin):
            self.until = now + 0.7
        elif near(region, x, y) and self.point != (x, y):
            self.until = max(self.until, now + 1.0)
        self.point = (x, y)
        return now < self.until
