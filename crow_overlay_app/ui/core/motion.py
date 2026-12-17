"""Short, interruptible transitions sharing one Tk timer per window."""

from collections.abc import Callable
from contextlib import ExitStack
from time import perf_counter

from crow_overlay_app.platform import win32


class Motion:
    """Run on Tk's thread. A new animation with the same key replaces the old one."""

    def __init__(self, win):
        self.win = win
        self.tracks: dict[str, tuple[float, float, Callable[[float], None]]] = {}
        self.timer = None
        self.resources = ExitStack()
        win.bind("<Destroy>", self._destroy, add="+")

    def _destroy(self, event):
        if event.widget is self.win:
            self.stop()

    def stop(self):
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.tracks.clear()
        self.resources.close()

    def play(self, key: str, seconds: float, paint: Callable[[float], None]):
        if not win32.animations_enabled():
            pending = self.tracks.copy()
            self.stop()
            for name, (_, _, finish) in pending.items():
                if name != key:
                    finish(1.0)
            paint(1.0)
            return
        try:
            if not self.tracks:
                self.period = 1 / win32.refresh_hz(self.win.winfo_id())
                self.resources.enter_context(win32.animation_timer())
                self.deadline = perf_counter()
            self.tracks[key] = perf_counter(), seconds, paint
            paint(0.0)
            if self.timer is None:
                self._schedule()
        except Exception:
            self.stop()
            raise

    def _schedule(self):
        # Anchor to the timeline, not the end of rendering. Skip missed frames.
        now = perf_counter()
        frames = max(1, int((now - self.deadline) / self.period) + 1)
        self.deadline += frames * self.period
        self.timer = self.win.after(max(1, round((self.deadline - now) * 1000)), self._tick)

    def _tick(self):
        self.timer = None
        now = perf_counter()
        try:
            for key, (start, duration, paint) in tuple(self.tracks.items()):
                progress = min(1.0, (now - start) / duration)
                paint(progress)
                if progress == 1:
                    del self.tracks[key]
            if self.tracks:
                self._schedule()
            else:
                self.resources.close()
        except Exception:
            self.stop()
            raise
