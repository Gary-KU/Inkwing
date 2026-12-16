"""Exercise the real picker, OCR and window layers on a controlled sample."""

import os
import sys
import tkinter as tk
from ctypes import wintypes as wt

from crow_overlay_app.ocr.tesseract import shutdown
from crow_overlay_app.ocr.translation import read
from crow_overlay_app.platform import focus as focus
from crow_overlay_app.platform import shortcut as crow_shortcut
from crow_overlay_app.platform import win32
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate import offline
from crow_overlay_app.translate import paragraph as paragraph
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.translate.workers import WorkerPool
from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui.overlay import OverlayController, OverlayPolicy
from crow_overlay_app.ui.theme import THEMES, tokens
from PIL import Image, ImageChops, ImageDraw, ImageFont


class SmokeOverlay(OverlayController):
    def demo(self):
        self.stage = 0
        self.session.live = "--single" not in sys.argv
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.geometry("420x110+180+180")
        self.sample = tk.Label(
            win, text="Good morning", font=("Arial", -40), bg="white", fg="black"
        )
        self.sample.pack(fill="both", expand=True)

        def challenge():
            assert self.session.phase == "pick"
            win.lift()
            self.root.after(120, drag_sample)

        def drag_sample():
            # Cover the actual picker, not just start(box). Check Windows' mouse
            # targets after another topmost window jumps in front of the selector.
            for x, y in ((240, 220), (540, 267), (win32.window_rect(self.bar)[0] + 90, 65)):
                assert win32.window_at(x, y) == self.selection_canvas.winfo_id()

            def send(event, x, y):
                self.selection_canvas.event_generate(
                    event, x=x - self.desktop_left, y=y - self.desktop_top
                )

            send("<ButtonPress-1>", 220, 220)
            send("<ButtonRelease-1>", 221, 221)
            assert (
                self.session.phase == "pick"
                and self.anchor is None
                and not self.selection_canvas.grab_current()
            )
            send("<ButtonPress-1>", 180, 180)
            assert (
                self.anchor == (180, 180)
                and self.selection_canvas.grab_current() == self.selection_canvas
            )
            send("<B1-Motion>", 600, 290)
            send("<ButtonRelease-1>", 600, 290)
            assert (
                self.session.phase == "run"
                and self.session.region == (180, 180, 600, 290)
                and not self.selection_canvas.grab_current()
            )
            assert self.scroll_lock.source == win32.get_hwnd(win)
            assert not win32.is_click_through(win32.get_hwnd(self.bar))

        def test_pick():
            self.keys.put(2 if self.session.live else 1)
            self.root.after(120, challenge)

        self.root.after(900, test_pick)
        self.root.after(14000, self.root.quit)

    def verify(self, txt, note):
        print(self.stage, ascii(txt), ascii(note), flush=True)
        if self.stage == 0 and txt == "早上好":
            assert win32.window_rect(self.card)[1] - win32.window_rect(self.bar)[3] == self.card_gap
            print(
                "card gap",
                win32.window_rect(self.card)[1] - win32.window_rect(self.bar)[3],
                flush=True,
            )
            assert (
                not self.overlay.winfo_ismapped()
                and win32.window_rect(self.bar)[1] >= 290
                and win32.window_rect(self.card)[1]
                == win32.window_rect(self.bar)[3] + self.card_gap
            )
            self.switch_view(pr.REPLACE)
            assert (
                self.session.compact
                and self.overlay.winfo_ismapped()
                and not self.card.winfo_ismapped()
            )
            self.peek(True)
            assert self.session.peeking and self.overlay_fade.target == 0
            self.peek(False)
            assert self.overlay.winfo_ismapped() and self.overlay_fade.target == 1
            self.switch_view(pr.DUAL)
            assert (
                self.session.compact
                and self.overlay.winfo_ismapped()
                and self.veil.winfo_ismapped()
            )
            assert self.rim.winfo_ismapped() and self.veil.opening == self.session.region
            assert self.focus_dark and self.veil.cget("bg") == tokens(THEMES[1]).shadow
            assert self._interaction_timer is not None and self._result_timer is not None
            assert (
                win32.window_rect(self.overlay)[3] < self.session.region[1]
                and win32.window_rect(self.bar)[1] > self.session.region[3]
            )
            initial = self.capture_choice.get()
            for enabled in (False, True, initial):
                self.capture_choice.set(enabled)
                self.change_capture()
                for w in self.capture_windows():
                    assert win32.capture_included(win32.get_hwnd(w)) == enabled
                assert not ImageChops.difference(
                    self.grab_source(self.session.region), self.session.cached[0]
                ).getbbox()
            assert win32.is_click_through(win32.get_hwnd(self.veil))
            self.peek(True)
            assert not self.veil.winfo_ismapped() and not self.rim.winfo_ismapped()
            self.peek(False)
            assert self.veil.winfo_ismapped()
            self.switch_view(pr.REPLACE)
            assert not self.veil.winfo_ismapped()
            self.switch_view(pr.DUAL)
            assert self.veil.winfo_ismapped()
            self.switch_view(pr.CARD)
            assert (
                not self.veil.winfo_ismapped()
                and self.card.winfo_ismapped()
                and not self.overlay.winfo_ismapped()
            )
            assert (
                win32.window_rect(self.bar)[2] - win32.window_rect(self.bar)[0]
                == self.tool_layout().width
                and win32.window_rect(self.bar)[3] - win32.window_rect(self.bar)[1]
                == self.tool_layout().height
            )
            assert (
                self.tool_at(22) == pr.REPLACE
                and self.tool_at(self.tool_layout().width - 15) == "close"
            )
            self.root.update_idletasks()
            print("sizes", self.body.winfo_height(), self.card_footer.winfo_height(), flush=True)
            assert self.body.winfo_height() > 25 and self.card_footer.winfo_height() > 15
            self.peek(True)
            assert self.body.get("1.0", "end-1c") == "Good morning"
            self.peek(False)
            assert self.session.show
            self.pin()
            assert self.session.locked
            self.pin()
            assert not self.session.locked
            self.recent()
            assert self.popup.winfo_exists()
            self.popup.destroy()
            # Also exercise the dynamic translator import in the frozen Windows build.
            assert not self.policy.persist
            self.open_translator()
            dialog = self.translator_settings
            for index in (1, 2, 0):
                dialog.provider._select(index)
                dialog.win.update_idletasks()
                assert dialog.combo.winfo_ismapped() == (index != 2)
                assert dialog.key_entry.winfo_ismapped() == (index != 0)
            dialog.close()
            assert self.translator_settings is None
            print(
                "ux",
                self.dark,
                win32.window_rect(self.card),
                self.card_footer.winfo_height(),
                len(self.session.history),
                flush=True,
            )
            self.stage = -1
            self.choose(1)
            return
        if self.stage == -1 and txt == "早上好":
            self.stage = 1
            self.root.after(200, lambda: self.sample.configure(text="Hello world"))
            if not self.session.live:
                self.root.after(400, self.scan, self.session.epoch)
        elif self.stage == 1 and txt == "你好世界":
            self.switch_view(pr.REPLACE)
            self.root.after(180, self.verify_inline_close)

    def verify_inline_close(self):
        # Exercise real Windows hit testing, without installing a system hook
        # or moving the user's pointer. Test both a clear gap and translated ink.
        assert self.replacing()
        box = self.session.region
        handle = win32.get_hwnd(self.overlay)
        assert win32.is_click_through(handle)
        gesture = focus.InlineClick(box, self.scroll_lock.source, handle, self.keys)
        self.scroll_lock.gesture = gesture
        for x, y in ((box[0] + 4, box[1] + 4), ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)):
            point = wt.POINT(x, y)
            assert gesture.button(0x201, point)
            assert gesture.button(0x202, point)
            self._dispatch_keys()
            assert self.replacing()
        assert gesture.button(0x201, point)
        assert gesture.button(0x202, point)
        self._dispatch_keys()
        assert self.session.phase == "idle" and self.session.region is None
        assert not self.overlay.winfo_ismapped() and not self.bar.winfo_ismapped()
        assert self.scroll_lock.source is None and self.scroll_lock.gesture is None
        self.stage = 2
        self.root.after(100, self.root.quit)

    def on_result(self, txt, note):
        print(
            "rects",
            self.session.region,
            win32.window_rect(self.bar),
            win32.window_rect(self.card),
            "layer",
            self.overlay.winfo_ismapped(),
            flush=True,
        )
        print(
            "card",
            self.card.winfo_ismapped(),
            self.body.get("1.0", "end-1c") == txt,
            round(self.session.elapsed, 2),
            flush=True,
        )
        if self.card.winfo_ismapped() and self.body.get("1.0", "end-1c") == txt:
            self.root.after(170, self.verify, txt, note)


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
            answer, provider = translator.translate(text, "auto", "", tr.OFFLINE)
            assert expected in answer.lower() and provider == "本机翻译", answer
        assert translator.translate("Good night", "auto", "", tr.OFFLINE) == ("晚安", "本地词条")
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
        app = SmokeOverlay(
            root,
            captures=captures,
            session=TranslationSession(
                tr.AUTO if translator.remote is None else tr.load_engine(), pr.CARD
            ),
            workers=WorkerPool(pr.render, translator),
            policy=OverlayPolicy(False, False, False, False),
        )
        app.demo()
        app.run()
        return 0 if app.stage == 2 and not errors else 1
    finally:
        captures.close()


if __name__ == "__main__":
    raise SystemExit(main())
