"""Desktop companion on its host's Tk thread, or an isolated local preview."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from time import monotonic
from tkinter import filedialog, messagebox
from typing import TYPE_CHECKING

from PIL import ImageTk

from crow_overlay_app.config import language
from crow_overlay_app.config.characters import CHARACTERS, OFF
from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import launcher, orb_host, orb_sound, win32
from crow_overlay_app.ui.menu import Menu
from crow_overlay_app.ui.motion import Motion
from crow_overlay_app.ui.orb_art import Artwork, Laugh, pose_at
from crow_overlay_app.ui.orb_store import CompanionStore, PreviewStore
from crow_overlay_app.ui.theme import dpi_scale, px, theme_name

if TYPE_CHECKING:
    from crow_overlay_app.ui.host import AppHost

_INSTANCE = r"Local\InkwingMascotPreview"


def constrain(x: int, y: int, size: int, bounds: tuple[int, int, int, int]) -> tuple[int, int]:
    left, top, right, bottom = bounds
    return max(left, min(x, right - size)), max(top, min(y, bottom - size))


class OrbMenu(Menu):
    """Keep the badge interactive and capture the visible page with it."""

    include_in_capture = True
    compact = True

    def __init__(self, owner: Orb) -> None:
        super().__init__(owner.root)
        self.owner = owner

    def open(self, rows: list[dict], theme: str, x: int, y: int) -> str:
        result = super().open(rows, theme, x, y)
        # A normal menu's grab eats the first click meant for the badge.
        self.win.grab_release()
        return result

    def highlight(self, index: int) -> None:
        super().highlight(index)
        # Menu.page reads the anchor after measuring each translated page.
        width = self.view.photo.width()
        gap = px(8, self.owner.scale)
        x = self.owner.x + self.owner.side + gap
        if x + width + self.margin > self.area[2]:
            x = self.owner.x - gap - width
        self.anchor = x, self.owner.y

    def check_focus(self, win: tk.Toplevel) -> None:
        if self.win is not win or self.owner.press:
            return
        if win.focus_displayof() in (self.owner.window, self.owner.view):
            return
        if orb_host.capture_active():
            # A snipper takes keyboard focus. Recheck after the selection has
            # settled, keeping even a nested page visible for the screen grab.
            self.root.after(320, self.check_focus, win)
            return
        super().check_focus(win)

    def close(self) -> None:
        if self.win is not None:
            self.owner.cancel_click()
        super().close()


class Orb:
    """One interactive badge. The host owns dialogs and the store owns preferences."""

    def __init__(self, host: AppHost, folder: Path, store: CompanionStore, skin: str) -> None:
        self.host = host
        self.root = root = host.root
        self.store = store
        self.menu = OrbMenu(self)
        self.skin = skin
        state = store.load()
        self.audible = state.get("sound", True) is not False
        self.scale = dpi_scale(root)
        self.side = px(56, self.scale)
        self.art = Artwork.from_folder(folder, self.side)
        self.laugh = Laugh.load(folder, self.art.size)
        self.custom = None
        self.press = self.pending = self.layer = None
        self.playing = self.hover = self.hidden = False
        self.window = win = tk.Toplevel(root, class_="InkwingOrb")
        win.withdraw()
        self.motion = Motion(win)
        win.title("Inkwing · " + ui("悬浮球"))
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        self.view = tk.Label(win, bd=0, highlightthickness=0, cursor="hand2")
        self.view.pack()
        self.view.bind("<Enter>", lambda _: self.over(True))
        self.view.bind("<Leave>", lambda _: self.over(False))
        self.view.bind("<ButtonPress-1>", self.down)
        self.view.bind("<B1-Motion>", self.drag)
        self.view.bind("<ButtonRelease-1>", self.release)
        self.view.bind("<Button-3>", self.show_menu)
        self.window.protocol("WM_DELETE_WINDOW", self.exit)
        win.bind("<FocusOut>", self.check_card, add="+")
        self.paint()
        left, top, right, bottom = win32.work_area(*root.winfo_pointerxy())
        x, y = state.get("x"), state.get("y")
        if not all(type(v) is int and abs(v) < 1_000_000 for v in (x, y)):
            x = right - self.side - px(22, self.scale)
            y = top + round((bottom - top) * 0.66)
        self.x, self.y = constrain(x, y, self.side, win32.work_area(x, y))
        win.geometry(f"{self.side}x{self.side}+{self.x}+{self.y}")
        win.update_idletasks()
        self.hwnd = win32.get_hwnd(win)
        win32.make_tool_window(self.hwnd)
        win32.round_region(self.hwnd, self.side, self.side, self.side)
        self.show()

    def show(self) -> None:
        self.window.deiconify()
        win32.place(self.hwnd, self.x, self.y, self.side, self.side)
        win32.set_capture(self.hwnd, include=True)

    def check_card(self, event: tk.Event) -> None:
        if self.menu.visible():
            self.root.after_idle(self.menu.check_focus, self.menu.win)

    def save(self) -> None:
        try:
            self.store.save(self.skin, x=self.x, y=self.y, sound=self.audible)
        except OSError:
            messagebox.showwarning(
                ui("墨翎"), ui("无法保存选项，已保留原来的设置。"), parent=self.window
            )

    def check_desktop(self, requested: bool = False) -> None:
        covered = not self.press and orb_host.fullscreen(self.hwnd)
        if covered and not self.hidden:
            self.cancel_click()
            self.end_reaction()
            self.menu.close()
            self.window.withdraw()
            self.hidden = True
        elif not covered and (self.hidden or requested):
            self.hidden = False
            self.show()

    def over(self, value: bool) -> None:
        self.hover = value
        if not self.playing:
            self.paint()

    def paint(self, pose: int = 0) -> None:
        state = "down" if self.press else "hover" if self.hover else "rest"
        key = self.skin, state, pose
        if key != getattr(self, "last", None):
            photo = ImageTk.PhotoImage(self.art.button(*key), master=self.view)
            self.view.configure(image=photo)
            self.view.photo, self.last = photo, key

    def cancel_click(self) -> None:
        if self.pending is not None:
            self.root.after_cancel(self.pending)
            self.pending = None

    def down(self, event: tk.Event) -> None:
        self.card_pressed = self.menu.visible()
        double = self.pending is not None and (
            max(abs(event.x_root - self.last_x), abs(event.y_root - self.last_y))
            <= px(6, self.scale)
        )
        self.cancel_click()
        self.press = event.x_root, event.y_root, self.x, self.y, double
        self.dragging = False
        self.paint()

    def drag(self, event: tk.Event) -> None:
        if not self.press:
            return
        x0, y0, x, y, _ = self.press
        dx, dy = event.x_root - x0, event.y_root - y0
        if not self.dragging and max(abs(dx), abs(dy)) < px(4, self.scale):
            return
        if not self.dragging:
            self.menu.close()
            self.end_reaction()
        self.dragging = True
        self.x, self.y = constrain(
            x + dx, y + dy, self.side, win32.work_area(event.x_root, event.y_root)
        )
        win32.move(self.hwnd, self.x, self.y)

    def release(self, event: tk.Event) -> None:
        if not self.press:
            return
        self.drag(event)
        double = self.press[-1]
        self.press = None
        self.paint()
        if self.dragging:
            self.save()
        elif self.card_pressed:
            self.menu.close()
            # One click already consumed this gesture. Suppress trailing
            # clicks in the same burst before they can start another pair.
            self.card_until = monotonic() + orb_host.double_click_ms() / 1000
            self.react()
        elif monotonic() < getattr(self, "card_until", 0):
            return
        elif double:
            self.paired_until = monotonic() + orb_host.double_click_ms() / 1000
            self.react()
        else:
            self.last_x, self.last_y = event.x_root, event.y_root
            self.click_window = orb_host.foreground()
            # An odd trailing click in a burst must not open or dismiss a card.
            # It can still start a second pair if a fourth click follows.
            action = self.show_menu
            if monotonic() < getattr(self, "paired_until", 0):
                action = self.cancel_click
            self.pending = self.root.after(orb_host.double_click_ms(), action)

    def choose(self, skin: str) -> None:
        self.store.choose(skin)

    def apply_skin(self, skin: str) -> None:
        self.cancel_click()
        self.menu.close()
        self.end_reaction()
        self.skin = skin
        self.paint()

    def sound(self) -> None:
        self.audible = not self.audible
        if not self.audible:
            orb_sound.stop()
        self.save()

    def voices(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.window, title=ui("自选笑声…"), filetypes=[("WAV", "*.wav")]
        )
        if not path:
            return
        try:
            with open(path, "rb") as stream:
                self.custom = orb_sound.short_wav(stream.read(1_000_001))
        except (OSError, ValueError):
            messagebox.showwarning(
                "Inkwing", ui("请选择 5 秒以内的 PCM WAV 音频。"), parent=self.window
            )

    def rows(self) -> list[dict]:
        """Keep frequent actions on the first page and all badge controls together."""
        return [
            dict(label="翻译工具栏", icon="single", command=lambda: self.open_app(False)),
            dict(label="代码解读", icon="code", command=lambda: self.open_app(True)),
            dict(kind="separator"),
            dict(label="使用反馈…", icon="feedback", command=self.host.open_feedback),
            self.host.update_row(),
            dict(label="悬浮球设置", icon="settings", kind="cascade", children=self.settings_rows),
        ]

    def settings_rows(self) -> list[dict]:
        """Resolve the current skin and its available audio controls on each open."""
        rows = [
            dict(label=character.label, selected=self.skin == skin, kind="radio",
                 command=lambda key=skin: self.choose(key))
            for skin, character in CHARACTERS.items()
        ]
        rows.append(dict(kind="separator"))
        rows.append(dict(label="悬浮球音效", kind="check", icon="voice",
                         selected=self.audible, command=self.sound))
        if CHARACTERS[self.skin].laugh:
            rows.append(dict(label="自选笑声…", icon="play", command=self.voices))
            if self.custom:
                rows.append(dict(label="恢复默认笑声", icon="refresh",
                                 command=lambda: setattr(self, "custom", None)))
        rows.extend([
            dict(kind="separator"),
            dict(label=self.store.exit_label, icon="quit", kind="danger", command=self.exit),
        ])
        return rows

    def open_app(self, code: bool) -> None:
        try:
            launcher.show_app(code=code)
        except OSError:
            messagebox.showerror("Inkwing", ui("无法打开墨翎，请检查安装目录。"), parent=self.window)

    def show_menu(self, event: tk.Event | None = None) -> None:
        stale = event is None and self.pending and self.click_window != orb_host.foreground()
        self.cancel_click()
        if self.hidden or stale:
            return
        self.end_reaction()
        self.menu.open(self.rows(), theme_name(), self.x, self.y)

    def end_reaction(self) -> None:
        self.motion.stop()
        orb_sound.stop()
        self.finish()

    def finish(self) -> None:
        self.playing = False
        if self.layer:
            win32.destroy_window(self.layer)
            self.layer = None
        self.paint()

    def react(self) -> None:
        if self.playing:
            self.end_reaction()
        self.playing = True
        character = CHARACTERS[self.skin]
        custom = self.custom if character.laugh else None
        laugh = self.laugh if character.laugh else None
        duration = character.duration
        if laugh:
            duration = laugh.duration
        if custom:
            duration = custom[1] + 0.36
        if character.sprite and win32.animations_enabled():
            area = win32.work_area(self.x, self.y)
            size = self.art.size
            right = self.x + self.side
            x = self.x - size if self.x - size >= area[0] else right
            x, y = constrain(x, self.y + self.side - size, size, area)
            self.layer = win32.layered_window(x, y, size, size, topmost=True)
            if self.layer:
                win32.set_capture(self.layer, include=True)
        if self.audible:
            if laugh and not custom:
                orb_sound.play_recording(laugh.sound)
            else:
                orb_sound.play(self.skin, custom[0] if custom else None)

        previous = -1

        def frame(progress: float) -> None:
            nonlocal previous
            if progress == 1:
                self.finish()
                return
            if laugh:
                index = laugh.index(progress)
                if previous == index:
                    return
                previous = index
                self.paint(2 if 0.04 < progress < 0.94 else 1)
                if self.layer:
                    try:
                        win32.draw_rgba(self.layer, laugh.frame(index), x, y)
                        if not progress:
                            win32.show_inactive(self.layer)
                    except (RuntimeError, OSError, ValueError):
                        self.finish()
            elif character.sprite:
                t = duration * progress
                if custom and duration > character.duration:
                    if t < duration - 0.36:
                        t = t if t < 1.2 else 0.08 + (t - 1.2) % 1.12
                    else:
                        t = character.duration - (duration - t)
                elif custom:
                    t = character.duration * progress
                self.paint(pose_at(t))
                if self.layer:
                    try:
                        win32.draw_rgba(self.layer, self.art.reaction(t), x, y)
                        if not progress:
                            win32.show_inactive(self.layer)
                    except (RuntimeError, OSError):
                        self.finish()
            else:
                self.paint(int(0.03 < progress < 0.37 or 0.48 < progress < 0.91))

        self.motion.play("reaction", duration, frame)

    def exit(self) -> None:
        self.choose(OFF)

    def dispose(self) -> None:
        self.cancel_click()
        self.menu.close()
        self.end_reaction()
        if self.laugh:
            self.laugh.frames.close()
        self.window.destroy()


def _quit_preview(host: AppHost) -> None:
    """Preserve a pending draft before closing the standalone preview."""
    if host.feedback is not None:
        host.open_feedback()
        messagebox.showinfo(
            "Inkwing", ui("请先处理未关闭的反馈草稿。"), parent=host.feedback.win
        )
        return
    host.root.quit()


def run(folder: Path) -> None:
    """Preview owns its own Tk loop, without hotkeys, watchers or background checks."""
    from crow_overlay_app.ui.host import AppHost

    win32.enable_dpi_awareness()
    language.initialize([])
    signal, existing = win32.create_event(_INSTANCE)
    if not signal:
        raise OSError("Unable to create the preview signal")
    try:
        if existing:
            win32.signal(signal)
            return
        root = tk.Tk(className="InkwingOrbPreview")
        root.withdraw()
        host = AppHost(root, root.quit)

        def choose(skin: str) -> None:
            if skin == OFF:
                _quit_preview(host)
            else:
                orb.apply_skin(skin)
                orb.save()

        def tick() -> None:
            orb.check_desktop(win32.signalled(signal))
            root.after(240, tick)

        try:
            store = PreviewStore(folder, choose)
            orb = Orb(host, folder, store, store.skin)
            try:
                tick()
                root.mainloop()
            finally:
                orb.dispose()
        finally:
            host.close()
            root.destroy()
    finally:
        win32.close_handle(signal)
