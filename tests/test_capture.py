"""Regression tests for cross-process, last-hotkey-wins screen selection."""

import threading
import unittest
import uuid
from unittest.mock import MagicMock, patch

from crow_overlay_app.code_reader.controller import CodeReaderController
from crow_overlay_app.platform import hotkeys, launcher, shortcut
from tests.overlay_fixture import build_overlay


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.name = "Local\\CrowTest" + uuid.uuid4().hex
        self.switch = shortcut.CaptureSwitch(self.name)
        self.addCleanup(self.switch.close)

    def test_only_latest_shortcut_can_open_a_picker_or_launch_code(self):
        app = build_overlay(captures=self.switch)
        with patch.object(launcher, "capture_code") as launch:
            code = self.switch.request(True)
            single = self.switch.request(False)
            app.keys.put((hotkeys.SINGLE, single))
            app.keys.put((hotkeys.CODE, code))
            app.dispatch_keys()
            self.assertEqual(app.session.phase, "pick")
            self.assertFalse(app.session.live)
            app.picker.show.assert_called_once_with()
            self.assertTrue(self.switch.held)
            launch.assert_not_called()

            live = self.switch.request(False)
            app.keys.put((hotkeys.LIVE, live))
            app.keys.put((hotkeys.SINGLE, single))
            app.dispatch_keys()
            self.assertTrue(app.session.live)
            self.assertEqual(app.session.capture_ticket, live)
            self.assertEqual(app.picker.show.call_count, 2)
            self.assertTrue(self.switch.held)

            newest = self.switch.request(True)
            app.keys.put((hotkeys.LIVE, live))
            app.keys.put((hotkeys.CODE, newest))
            app.dispatch_keys()
            launch.assert_called_once_with(newest)
            self.assertEqual(app.session.phase, "idle")
            self.assertFalse(self.switch.held)
            self.assertEqual(app.picker.show.call_count, 2)

    def test_late_retry_cannot_reopen_a_superseded_selection(self):
        app = build_overlay()
        app.captures.current.return_value = 10
        app.captures.acquire.side_effect = [False, True]
        app.begin(False, 10)
        self.assertEqual(app.session.phase, "waiting")
        first = app.session.epoch
        app.root.after.assert_called_with(10, app.start_picker, first)
        app.captures.current.return_value = 12
        app.begin(True, 12)
        app.start_picker(first)
        app.picker.show.assert_called_once_with()
        self.assertTrue(app.session.live)
        self.assertEqual(app.session.capture_ticket, 12)
        self.assertEqual(app.captures.acquire.call_count, 2)

    def test_older_listener_cannot_win_after_delayed_delivery(self):
        now = shortcut._ticks()
        ticket = self.switch.request(False, now)
        self.assertIsNone(self.switch.request(True, (now - 42) & 0xFFFFFFFF))
        self.assertEqual(self.switch.current(), ticket)
        self.assertFalse(self.switch.acquire(None))

    def test_time_wrap(self):
        with patch.object(shortcut, "_ticks", return_value=12):
            first = self.switch.request(True, 0xFFFFFFFE)
            latest = self.switch.request(False, 7)
            self.assertFalse(self.switch.acquire(first))
            self.assertIsNone(self.switch.request(True, 0xFFFFFFFF))
            self.assertTrue(self.switch.acquire(latest))

    def test_wait_for_previous_owner(self):
        reader = self.switch.request(True)
        self.assertTrue(self.switch.acquire(reader))
        observed = []

        def translate():
            other = shortcut.CaptureSwitch(self.name)
            try:
                ticket = other.request(False)
                observed.append(other.acquire(ticket))
            finally:
                other.close()

        worker = threading.Thread(target=translate)
        worker.start()
        worker.join(2)
        self.assertEqual(observed, [False])
        self.assertFalse(self.switch.acquire(reader))
        self.switch.release()
        self.assertTrue(self.switch.acquire(self.switch.current()))

    def test_reader_cancel_stops_ocr_and_hud(self):
        with patch.object(shortcut, "captures", self.switch):
            for mode in ("ocr", "model"):
                r = CodeReaderController(MagicMock())
                r.selection = None
                r.capture_ticket = self.switch.request(True)
                self.assertTrue(self.switch.acquire(r.capture_ticket))
                r.job = cancel = threading.Event()
                r.mode = mode
                r.inline, r.hud = MagicMock(), MagicMock()
                r.root = MagicMock()
                r.hud_pending = True
                r.capture_timer = "after#1"
                self.switch.request(False)
                r.check_capture()
                self.assertTrue(cancel.is_set())
                self.assertIsNone(r.job)
                self.assertFalse(self.switch.held)
                r.root.after_cancel.assert_called_once_with("after#1")
                r.inline.hide.assert_called_once()
                r.hud.hide.assert_called_once()
                r.receive(cancel, mode, None)
                r.preview(cancel, None)
                self.assertFalse(r.hud_pending)

    def test_cold_start_stale_and_duplicate_requests_are_ignored(self):
        with patch.object(shortcut, "captures", self.switch):
            r = CodeReaderController(MagicMock())
            r.capture_ticket = r.last_request = r.selection = r.capture_timer = None
            r.inline, r.hud = MagicMock(), MagicMock()
            r.inline.window = r.hud.win = r.job = r.window.settings = None
            r.hud_pending, r.hud_enabled = False, True
            r.capture = MagicMock()
            stale = self.switch.request(True)
            x = self.switch.request(False)
            r.request_capture(stale)
            r.request_capture(x)
            r.capture.assert_not_called()
            latest = self.switch.request(True)
            r.request_capture(latest)
            r.request_capture(latest)
            r.capture.assert_called_once_with(auto=True, ticket=latest)
