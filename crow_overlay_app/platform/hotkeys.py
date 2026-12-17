"""Register translation hotkeys on one thread, deliver requests to Tk by queue."""

import ctypes as ct
import queue
import threading
from ctypes import wintypes as wt

from . import shortcut, win32

SINGLE, LIVE, ESCAPE, CODE = 1, 2, 3, 4
SHOW_EVENT = r"Local\CrowOverlayAppShow"


class StartupSignal:
    """A second launch asks the owner to show its translation toolbar."""

    def __init__(self, *, notify_existing: bool = True) -> None:
        self.handle, existing = win32.create_event(SHOW_EVENT)
        if not self.handle:
            raise ct.WinError(ct.get_last_error())
        self.owner = not existing
        if existing and notify_existing:
            win32.signal(self.handle)

    def requested(self) -> bool:
        return win32.signalled(self.handle)

    def close(self) -> None:
        if self.handle:
            win32.close_handle(self.handle)
            self.handle = None


class HotkeyCoordinator:
    """Register and release on one thread. Tk only consumes the event queue."""

    def __init__(self, captures, events: queue.Queue) -> None:
        self.captures = captures
        self.events = events
        self.needs_escape = threading.Event()
        self.stopping = threading.Event()
        self.ready = threading.Event()
        self.registered = False
        self.thread = threading.Thread(target=self._listen, daemon=True, name="crow-hotkeys")
        self.code = shortcut.Shortcut(lambda ticket: events.put((CODE, ticket)))

    def start(self) -> bool:
        self.thread.start()
        self.ready.wait()
        if self.registered:
            self.code.start()
        return self.registered

    def set_active(self, active: bool) -> None:
        if active != self.needs_escape.is_set():
            if active:
                self.needs_escape.set()
            else:
                self.needs_escape.clear()

    def close(self) -> None:
        self.stopping.set()
        if self.registered:
            self.code.close()
        self.thread.join(timeout=0.4)

    def _listen(self) -> None:
        msg = wt.MSG()
        bound = set()
        try:
            for ident, flags in ((SINGLE, win32.MOD_ALT), (LIVE, win32.MOD_ALT | win32.MOD_SHIFT)):
                if not win32.register_hotkey(None, ident, win32.MOD_NOREPEAT | flags, ord("X")):
                    return
                bound.add(ident)
            self.registered = True
            self.ready.set()
            while not self.stopping.is_set():
                if self.needs_escape.is_set():
                    if ESCAPE not in bound and win32.register_hotkey(
                        None, ESCAPE, win32.MOD_NOREPEAT, win32.VK_ESCAPE
                    ):
                        bound.add(ESCAPE)
                elif ESCAPE in bound:
                    win32.unregister_hotkey(None, ESCAPE)
                    bound.remove(ESCAPE)
                while win32.peek_message(
                    ct.byref(msg), None, win32.WM_HOTKEY, win32.WM_HOTKEY, win32.PM_REMOVE
                ):
                    if msg.wParam in (SINGLE, LIVE):
                        ticket = self.captures.request(False, msg.time)
                        if ticket:
                            self.events.put((msg.wParam, ticket))
                    else:
                        self.events.put(msg.wParam)
                win32.wait_messages(0, None, False, 40, win32.QS_HOTKEY)
        finally:
            for ident in bound:
                win32.unregister_hotkey(None, ident)
            self.ready.set()
