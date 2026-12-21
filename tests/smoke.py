"""Exercise the real picker, OCR and window layers on a controlled sample."""

import os
import sys
import tkinter as tk
from ctypes import wintypes as wt

from PIL import Image, ImageChops, ImageDraw, ImageFont

from inkwing.config.view_modes import CARD, DUAL, REPLACE
from inkwing.ocr.tesseract import shutdown
from inkwing.ocr.translation import read
from inkwing.platform import shortcut as crow_shortcut
from inkwing.platform import wheel, win32
from inkwing.platform.hotkeys import LIVE, SINGLE
from inkwing.translate import engine as tr
from inkwing.translate import offline
from inkwing.translate.session import TranslationSession
from inkwing.translate.workers import WorkerPool
from inkwing.ui.core.theme import THEMES, tokens
from inkwing.ui.overlay import projection as pr
from inkwing.ui.overlay.controller import OverlayController
from inkwing.ui.overlay.policy import OverlayPolicy
from inkwing.ui.overlay.runtime import run


class SmokeOverlay:
    """Exercise the real controller through its composed views and public commands."""

    def __init__(self, app: OverlayController, lock: wheel.WheelLock) -> None:
        self.app = app
        self.lock = lock
        self.stage = 0

    def demo(self) -> None:
        """Challenge the picker with another topmost window, then select the sample."""
        app = self.app
        app.session.live = "--single" not in sys.argv
        win = tk.Toplevel(app.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.geometry("420x110+180+180")
        self.sample = tk.Label(
            win, text="Good morning", font=("Arial", -40), bg="white", fg="black"
        )
        self.sample.pack(fill="both", expand=True)

        def challenge() -> None:
            assert app.session.phase == "pick"
            assert app.picker.window.winfo_ismapped()
            win.lift()
            app.root.after(120, self.drag_sample, win)

        def test_pick() -> None:
            app.keys.put(LIVE if app.session.live else SINGLE)
            app.root.after(120, challenge)

        app.root.after(900, test_pick)
        app.root.after(14000, app.root.quit)

    def drag_sample(self, win: tk.Toplevel) -> None:
        """Check Windows hit testing and both rejected and accepted picker gestures."""
        app = self.app
        picker = app.picker
        bar = app.toolbar.window
        for x, y in ((240, 220), (540, 267), (win32.window_rect(bar)[0] + 90, 65)):
            assert win32.window_at(x, y) == picker.canvas.winfo_id()

        def send(event: str, x: int, y: int) -> None:
            left, top = picker.origin
            picker.canvas.event_generate(event, x=x - left, y=y - top)

        send("<ButtonPress-1>", 220, 220)
        send("<ButtonRelease-1>", 221, 221)
        assert app.session.phase == "pick"
        assert picker.anchor is None and not picker.canvas.grab_current()
        send("<ButtonPress-1>", 200, 200)
        send("<B1-Motion>", 530, 270)
        send("<Button-3>", 530, 270)
        assert app.session.phase == "pick" and picker.anchor is None and not picker.has_grab()
        send("<ButtonPress-1>", 180, 180)
        assert picker.anchor == (180, 180) and picker.has_grab()
        send("<B1-Motion>", 600, 290)
        send("<ButtonRelease-1>", 600, 290)
        assert app.session.phase == "run" and app.session.region == (180, 180, 600, 290)
        assert not picker.canvas.grab_current() and not picker.window.winfo_ismapped()
        assert self.lock.source == win32.get_hwnd(win)
        assert not win32.is_click_through(win32.get_hwnd(bar))

    def verify_layers(self) -> None:
        """Verify the inline layer, bilingual cutout, capture policy and peek gestures."""
        app = self.app
        session, surface = app.session, app.surface
        bar, card = app.toolbar.window, app.card.window
        gap = win32.window_rect(card)[1] - win32.window_rect(bar)[3]
        print("card gap", gap, flush=True)
        assert gap == app.card_gap
        assert not surface.visible() and win32.window_rect(bar)[1] >= 290
        assert win32.window_rect(card)[1] == win32.window_rect(bar)[3] + app.card_gap
        app.switch_view(REPLACE)
        assert session.compact and surface.visible() and not app.card.visible()
        if session.engine == tr.AUTO and "--offline" in sys.argv:
            assert session.automatic_sources == (tr.GOOGLE,)
            assert app.toolbar.tool_at(30, app.toolbar.tool_layout().height * 4 // 5) == ""
        app.peek(True)
        assert session.peeking and surface.opacity == 0
        app.peek(False)
        assert surface.visible() and surface.opacity == 1
        app.switch_view(DUAL)
        assert session.compact and surface.visible() and surface.veil.winfo_ismapped()
        assert session.region is not None and session.cached is not None
        assert surface.rim.winfo_ismapped() and surface.opening == session.region
        assert surface.focus_dark and surface.veil.cget("bg") == tokens(THEMES[1]).shadow
        assert app.toolbar.tracking and app.flow.polling
        assert win32.window_rect(surface.window)[3] < session.region[1]
        assert win32.window_rect(bar)[1] > session.region[3]
        initial = surface.capture_enabled
        for enabled in (False, True, initial):
            surface.change_capture(enabled)
            assert surface.capture_enabled == enabled
            windows = surface.capture_windows()
            assert {bar, surface.window, surface.veil, surface.rim}.issubset(windows)
            for window in windows:
                assert win32.capture_included(win32.get_hwnd(window)) == enabled
            assert not ImageChops.difference(
                surface.grab_source(session.region), session.cached[0]
            ).getbbox()
        assert win32.is_click_through(win32.get_hwnd(surface.veil))
        app.peek(True)
        assert not surface.veil.winfo_ismapped() and not surface.rim.winfo_ismapped()
        app.peek(False)
        assert surface.veil.winfo_ismapped()
        app.switch_view(REPLACE)
        assert not surface.veil.winfo_ismapped()
        app.switch_view(DUAL)
        assert surface.veil.winfo_ismapped()

    def verify_card(self) -> None:
        """Exercise the toolbar hit map, card, history and translator dialog."""
        app = self.app
        toolbar, card = app.toolbar, app.card
        app.switch_view(CARD)
        assert not app.surface.veil.winfo_ismapped()
        assert card.visible() and not app.surface.visible()
        left, top, right, bottom = win32.window_rect(toolbar.window)
        layout = toolbar.tool_layout()
        assert right - left == layout.width and bottom - top == layout.height
        assert toolbar.tool_at(22) == REPLACE and toolbar.tool_at(layout.width - 15) == "close"
        app.root.update_idletasks()
        body, footer = card.content_sizes()
        print("sizes", body, footer, flush=True)
        assert body > 25 and footer > 15
        app.peek(True)
        assert card.text() == "Good morning"
        app.peek(False)
        assert app.session.show
        app.pin()
        assert app.session.locked
        app.pin()
        assert not app.session.locked
        card.recent()
        assert card.history_visible()
        card.close_history()
        assert not card.history_visible()
        # Exercise the dynamic translator import in the frozen Windows build.
        assert not app.policy.persist
        app.open_translator()
        dialog = app.translator_settings
        assert dialog is not None
        assert not app.toolbar.window.winfo_ismapped() and not app.card.visible()
        app.toolbar.interaction()
        app.display()
        assert not app.toolbar.window.winfo_ismapped() and not app.toolbar.tip.winfo_ismapped()
        for index in (1, 2, 0):
            dialog.provider._select(index)
            dialog.win.update_idletasks()
            assert dialog.combo.winfo_ismapped() == (index != 2)
            assert dialog.key_entry.winfo_ismapped() == (index != 0)
        dialog.close()
        assert app.translator_settings is None
        print(
            "ux",
            app.palette.dark,
            win32.window_rect(card.window),
            card.content_sizes()[1],
            len(app.session.history),
            flush=True,
        )

    def adjust_and_retranslate(self) -> None:
        """Right-click the toolbar, change the source bounds, and keep the same ticket."""
        app = self.app
        session, surface = app.session, app.surface
        original, ticket = session.region, session.capture_ticket
        assert original is not None
        app.toolbar.canvas.event_generate("<ButtonRelease-3>", x=12, y=12)
        assert surface.resizing and surface.rim.winfo_ismapped()
        assert not app.card.visible() and not app.toolbar.window.winfo_ismapped()
        app.root.after(70, self.drag_adjustment, original, ticket)

    def drag_adjustment(self, original: win32.Rect, ticket: int | None) -> None:
        app = self.app
        session, surface = app.session, app.surface
        left, top, right, bottom = original
        assert surface.outline.winfo_viewable()
        grip_x, grip_y = right - left + 7, bottom - top + 7
        surface.outline.event_generate(
            "<ButtonPress-1>", x=grip_x, y=grip_y, rootx=right + 1, rooty=bottom + 1,
        )
        assert surface.outline.grab_current() is surface.outline
        surface.outline.event_generate(
            "<ButtonRelease-1>", x=grip_x - 12, y=grip_y - 8, rootx=right - 11, rooty=bottom - 7,
        )
        assert session.phase == "run" and session.region == (left, top, right - 12, bottom - 8)
        assert session.capture_ticket == ticket and not surface.resizing

    def verify(self, txt: str, note: str) -> None:
        """Require both a retranslation and a subsequent OCR change before dismissal."""
        app = self.app
        print(self.stage, ascii(txt), ascii(note), flush=True)
        if self.stage == 0 and txt == "早上好":
            self.verify_layers()
            self.verify_card()
            self.stage = -4
            app.root.after_idle(self.adjust_and_retranslate)
        elif self.stage == -4 and txt == "早上好":
            self.stage = -1
            app.flow.choose(1)
        elif self.stage == -1 and txt == "早上好":
            self.stage = -2
            app.change_engine(tr.OCR_ONLY)
        elif self.stage == -2 and txt == "Good morning":
            self.verify_ocr()
            self.stage = -3
            app.change_engine(tr.AUTO)
        elif self.stage == -3 and txt == "早上好":
            self.stage = 1
            app.root.after(200, lambda: self.sample.configure(text="Hello world"))
            if not app.session.live:
                app.root.after(400, app.flow.scan, app.session.epoch)
        elif self.stage == 1 and txt == "你好世界":
            app.switch_view(REPLACE)
            app.root.after(180, self.verify_inline_close)

    def verify_ocr(self) -> None:
        """Keep the result compact even when the translation preference is Card."""
        app = self.app
        bar = app.toolbar.window
        assert app.session.engine == tr.OCR_ONLY and app.session.view_mode == CARD
        assert not app.surface.visible() and not app.card.visible()
        assert app.session.compact and app.session.answer == "Good morning"
        width, height = app.toolbar.tool_layout().size

        def check_bar() -> None:
            left, top, right, bottom = win32.window_rect(bar)
            assert (right - left, bottom - top) == (width, height)
            assert app.toolbar.tool_at(20) == REPLACE
            assert app.toolbar.tool_at(width - 16) == "close"

        check_bar()
        app.switch_view(CARD)
        check_bar()
        assert app.card.visible() and app.card.text() == "Good morning"
        app.switch_view(REPLACE)
        check_bar()
        assert not app.card.visible() and app.session.view_mode == CARD
        print("compact OCR", width, height, flush=True)

    def verify_inline_close(self) -> None:
        """Test clear gaps and translated ink without moving the pointer or installing hooks."""
        app = self.app
        assert app.surface.replacing()
        box = app.session.region
        assert box is not None
        handle = win32.get_hwnd(app.surface.window)
        assert win32.is_click_through(handle)
        gesture = wheel.InlineClick(box, self.lock.source, handle, app.keys)
        self.lock.gesture = gesture
        for x, y in ((box[0] + 4, box[1] + 4), ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)):
            point = wt.POINT(x, y)
            assert gesture.button(0x201, point)
            assert gesture.button(0x202, point)
            app.dispatch_keys()
            assert app.surface.replacing()
        assert gesture.button(0x201, point)
        assert gesture.button(0x202, point)
        app.dispatch_keys()
        assert app.session.phase == "idle" and app.session.region is None
        assert not app.surface.visible() and not app.toolbar.window.winfo_ismapped()
        assert self.lock.source is None and self.lock.gesture is None
        self.stage = 2
        app.root.after(100, app.root.quit)

    def on_result(self, txt: str, note: str) -> None:
        """Observe real results in place of the production sound callback."""
        app = self.app
        print(
            "rects",
            app.session.region,
            win32.window_rect(app.toolbar.window),
            win32.window_rect(app.card.window),
            "layer",
            app.surface.visible(),
            flush=True,
        )
        shown = app.card.visible()
        matches = app.card.text() == txt
        print("card", shown, matches, round(app.session.elapsed, 2), flush=True)
        if (shown and matches) or (self.stage == -2 and not note and txt == "Good morning"):
            app.root.after(170, self.verify, txt, note)


SAMPLES = {"Good morning": "早上好", "Hello world": "你好世界"}


class SampleTranslator:
    """Never allow unexpected text from the desktop into a network request."""

    def __init__(self, offline: bool) -> None:
        self.remote = None if offline else tr.Translator()

    def translate(self, text, source, target, engine, active):
        if text not in SAMPLES:
            raise ValueError("Unexpected sample")
        if self.remote is None:
            return SAMPLES[text], tr.GOOGLE
        return self.remote.translate(text, source, target, engine, active)


def check_ocr(translator: SampleTranslator) -> int:
    try:
        for sample in SAMPLES:
            image = Image.new("RGB", (340, 80), "white")
            ImageDraw.Draw(image).text(
                (16, 8), sample, font=ImageFont.truetype("arial.ttf", 40), fill="black"
            )
            result = read(image)
            print(result, flush=True)
            assert result[0][1] == sample
            print(
                ascii(translator.translate(sample, "auto", "", tr.load_engine(), lambda: True)[0]),
                flush=True,
            )
        return 0
    finally:
        shutdown()


def verify_local_pack() -> None:
    """Exercise the installed helper with synthetic text and no HTTP fallback."""
    assert offline.installed()
    client = offline.OfflineClient()
    try:
        translator = tr.Translator(offline=client)
        for text, expected in (
            ("Keep the window open until the file is ready.", "窗口"),
            ("当前文件已保存。", "saved"),
        ):
            answer, provider = translator.translate(text, "auto", "", tr.OFFLINE_PACK)
            assert expected in answer.lower() and provider == "本机翻译", answer
        assert translator.translate("Good night", "auto", "", tr.OFFLINE_PACK) == (
            "晚安",
            "本地词条",
        )
    finally:
        client.close()


def main() -> int:
    if "--offline" in sys.argv and ("--local-pack" in sys.argv or offline.installed()):
        verify_local_pack()
    translator = SampleTranslator("--offline" in sys.argv)
    if "--test" in sys.argv:
        return check_ocr(translator)
    win32.enable_dpi_awareness()
    root = tk.Tk()
    # Tk normally logs callback failures and continues. A smoke run must fail.
    errors = []

    def failed(kind, error, traceback):
        errors.append(error)
        sys.excepthook(kind, error, traceback)
        root.quit()

    root.report_callback_exception = failed
    root.withdraw()
    captures = crow_shortcut.CaptureSwitch("Local\\CrowOverlayVerify" + str(os.getpid()))
    try:
        lock = wheel.WheelLock()
        app = OverlayController(
            root,
            captures=captures,
            session=TranslationSession(
                tr.AUTO if translator.remote is None else tr.load_engine(), CARD
            ),
            workers=WorkerPool(pr.render, translator),
            policy=OverlayPolicy(persist=False, focus=False, dismiss_on_click=False, wheel=False),
            wheel_lock=lock,
        )
        runner = SmokeOverlay(app, lock)
        app.result_listener = runner.on_result
        runner.demo()
        run(app)
        return 0 if runner.stage == 2 and not errors else 1
    finally:
        captures.close()


if __name__ == "__main__":
    raise SystemExit(main())
