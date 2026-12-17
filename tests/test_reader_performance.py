"""Offline regression checks for reader polling, gutter rendering and notifications."""

import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from crow_overlay_app.code_reader import controller
from crow_overlay_app.code_reader.controller import CodeReaderController
from crow_overlay_app.platform import shortcut, sound, win32
from crow_overlay_app.ui import reader
from crow_overlay_app.ui.editor import CodeEditorPane
from crow_overlay_app.ui.reader import CodeReaderWindow
from crow_overlay_app.ui.theme import THEMES, tokens


class PollTests(unittest.TestCase):
    def setUp(self):
        self.window = window = CodeReaderWindow.__new__(CodeReaderWindow)
        window.root = window.inline = window.hud = MagicMock()
        window.key_btn, window.status = MagicMock(), MagicMock()
        window.mute, window.ink = "gray", "black"
        window.shortcut_since = window._next_key_check = 0.0
        window.last_key, window._key_activity = None, False
        window.controller = self.reader = CodeReaderController(window)
        self.reader.hotkey = MagicMock()
        self.reader.hotkey.active.return_value = True
        self.clock = self.enterContext(patch.object(reader, "time"))
        self.clock.monotonic.return_value = 0.0
        self.enabled = self.enterContext(patch.object(shortcut, "enabled", return_value=True))

    def test_idle_enabled_hotkey_does_not_force_fast_polling(self):
        for elapsed in range(0, 1000, 80):
            self.clock.monotonic.return_value = elapsed / 1000
            self.reader.poll()
        self.assertTrue(self.window.last_key[0])
        self.assertTrue(
            all(80 <= call.args[0] <= 100 for call in self.window.root.after.call_args_list)
        )
        self.assertEqual(self.enabled.call_count, 4)
        self.assertEqual(self.reader.hotkey.active.call_count, 4)

    @patch.object(shortcut, "captures")
    @patch.object(win32, "signalled", return_value=True)
    def test_cross_process_request_processed_before_scheduling_next_poll(self, signal, captures):
        self.reader.capture_event = 42
        captures.current.return_value = 3
        self.reader.request_capture = MagicMock()
        self.reader.poll()
        signal.assert_called_once_with(42)
        self.reader.request_capture.assert_called_once_with(3)
        self.reader.capture_event = None
        self.reader.show_progress = MagicMock()
        for attribute in ("selection", "job", "capture_ticket"):
            setattr(self.reader, attribute, 3)
            self.reader.poll()
            self.window.root.after.assert_called_with(15, self.reader.poll)
            self.reader.poll()
            setattr(self.reader, attribute, None)
            self.reader.poll()
            self.window.root.after.assert_called_with(80, self.reader.poll)
        # Startup plus each activity transition, never the unchanged fast ticks.
        self.assertEqual(self.enabled.call_count, 7)

    def test_switch_force_and_activation_refresh_without_waiting(self):
        window = self.window
        window.sync_key()
        window.sync_key()
        self.assertEqual(self.enabled.call_count, 1)
        self.reader.hotkey.active.return_value = False
        window.sync_key(force=True)
        self.assertEqual(window.last_key, (True, False, True))
        self.reader.hotkey.active.return_value = True
        window._activated(SimpleNamespace(widget=window.root))
        self.assertEqual(window.last_key, (True, True, False))
        with patch.object(
            shortcut,
            "set_enabled",
            side_effect=lambda value: setattr(self.enabled, "return_value", value),
        ):
            window.toggle_key()
        self.assertEqual(window.last_key, (False, False, False))
        self.assertEqual(self.reader.hotkey.active.call_count, 3)

    @patch.object(reader, "sound_row", return_value={"kind": "toggle"})
    def test_sound_toggle_is_in_appearance_menu(self, row):
        self.window.host = MagicMock()
        self.window.theme = THEMES[0]
        self.window.theme_button = MagicMock()
        self.window._menu = MagicMock()
        self.window.appearance_menu()
        row.assert_called_once_with(self.window.root)
        rows = self.window._menu.call_args.args[1]
        self.assertEqual(rows[-2:], [{"kind": "separator"}, row.return_value])


class GutterTests(unittest.TestCase):
    def setUp(self):
        self.pane = pane = CodeEditorPane.__new__(CodeEditorPane)
        pane.window = SimpleNamespace(t=tokens(THEMES[0]), scale=1.0, size=round)
        pane.gutter, pane.ybar, pane.output = MagicMock(), MagicMock(), MagicMock()
        pane.source = pane.output
        pane.row_map = [1, None, 2, 3, 4]
        pane.viewing, pane.peek = True, False
        pane._number_key = None
        self.first, self.last, self.offset = 1, 4, 0
        pane.output.winfo_width.return_value = 320
        pane.output.winfo_height.return_value = 80
        pane.output.index.side_effect = lambda index: (
            f"{self.first if index == '@0,0' else self.last}.0"
        )
        pane.output.dlineinfo.side_effect = lambda index: (
            0,
            20 * (int(index.split(".")[0]) - self.first) + self.offset,
            100,
            20,
            14,
        )

    def test_unchanged_viewport_skips_canvas_work_but_updates_scrollbar(self):
        pane = self.pane
        for _ in range(50):
            pane.draw_numbers("0", "0.8")
        pane.gutter.delete.assert_called_once_with("all")
        self.assertEqual(pane.gutter.create_text.call_count, 4)
        self.assertEqual(pane.ybar.set.call_count, 50)

    def test_gutter_invalidates_on_scroll_mapping_theme_and_peek(self):
        pane = self.pane
        pane.draw_numbers()
        self.offset = -2
        pane.draw_numbers()
        self.assertEqual(pane.gutter.create_text.call_args.args[1], 68)
        self.first = 2
        pane.draw_numbers()
        self.last = 5
        pane.draw_numbers()
        pane.row_map[2] = 123
        pane.draw_numbers()
        pane.window.t = tokens(THEMES[1])
        pane.draw_numbers()
        pane.gutter.create_oval.reset_mock()
        pane.peek = True
        pane.draw_numbers()
        pane.gutter.create_oval.assert_not_called()
        pane.viewing = False
        pane.draw_numbers()
        pane.output.winfo_width.return_value = 280
        pane.draw_numbers()
        self.assertEqual(pane.gutter.delete.call_count, 9)


class ReaderSoundTests(unittest.TestCase):
    def setUp(self):
        self.notify = self.enterContext(patch.object(sound, "notify_ready"))
        window = MagicMock()
        window.settings, window.editor.viewing = None, False
        window.service = ("https://example.invalid/v1/chat/completions", "model", "")
        window.model_name, window.effort = "model", "default"
        window.editor.text.return_value = "data = read()"
        self.reader = CodeReaderController(window)
        self.reader.run = MagicMock()
        with patch.object(controller, "quick_preview", return_value=None):
            self.reader.generate()
        self.reader.job = self.cancel = threading.Event()
        self.reader.started = time.monotonic()
        self.reader.mode, self.reader.progress_text = "model", None
        self.reader.previous = (None, False)
        self.result = dict(language="Python", summary="读取", comments={1: "读取数据"})

    def test_demo_and_ocr_without_generation_stay_silent(self):
        pane = MagicMock()
        pane.text.return_value = reader.SAMPLE
        CodeEditorPane.finish(pane, reader.DEMO, demo=True)
        self.reader.receive(self.cancel, "ocr", ("x = 1", None, False, None))
        self.notify.assert_not_called()

    def test_only_final_answer_and_explicit_cache_hit_notify_once_each(self):
        self.reader.preview(self.cancel, self.result)
        self.notify.assert_not_called()
        self.reader.receive(self.cancel, "model", self.result)
        self.reader.receive(self.cancel, "model", self.result)
        self.reader.preview(self.cancel, self.result)
        self.notify.assert_called_once_with()
        self.reader.generate()
        self.assertEqual(self.notify.call_count, 2)
        self.reader.run.assert_called_once()

    def test_cancellation_stale_result_and_error_fallback_stay_silent(self):
        self.reader.receive(threading.Event(), "model", self.result)
        self.cancel.set()
        self.reader.receive(self.cancel, "model", self.result)
        self.reader.job = retry = threading.Event()
        self.reader.quick_result = dict(self.result, local=True)
        self.reader.receive(retry, "error", "连接失败")
        self.notify.assert_not_called()
