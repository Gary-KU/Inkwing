"""Regression tests for cross-process, last-hotkey-wins screen selection."""
from pathlib import Path
import runpy
import threading
import unittest
from unittest.mock import MagicMock, patch
import uuid

import crow_shortcut as shortcut

Reader = runpy.run_path(str(Path(__file__).with_name("crow_code.pyw")))["Reader"]


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.name = "Local\\CrowTest" + uuid.uuid4().hex
        self.switch = shortcut.CaptureSwitch(self.name)
        self.addCleanup(self.switch.close)

    def test_older_listener_cannot_win_after_delayed_delivery(self):
        now = shortcut._ticks()
        ticket = self.switch.request(False, now)
        self.assertIsNone(self.switch.request(True, (now-42) & 0xffffffff))
        self.assertEqual(self.switch.current(),ticket)
        self.assertFalse(self.switch.acquire(None))

    def test_time_wrap(self):
        with patch.object(shortcut, "_ticks", return_value=12):
            first = self.switch.request(True,0xfffffffe)
            latest = self.switch.request(False,7)
            self.assertFalse(self.switch.acquire(first))
            self.assertIsNone(self.switch.request(True,0xffffffff))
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
        self.assertEqual(observed,[False])
        self.assertFalse(self.switch.acquire(reader))
        self.switch.release()
        self.assertTrue(self.switch.acquire(self.switch.current()))

    def test_reader_cancel_stops_ocr_and_hud(self):
        with patch.object(shortcut,'captures',self.switch):
            for mode in ("ocr","model"):
                r = Reader.__new__(Reader)
                r.selection = None
                r.capture_ticket = self.switch.request(True)
                self.assertTrue(self.switch.acquire(r.capture_ticket))
                r.job = cancel = threading.Event()
                r.mode = mode
                r.inline, r.companion = MagicMock(), MagicMock()
                r.busy, r.status, r.root = MagicMock(), MagicMock(), MagicMock()
                r.hud_pending = True
                r.capture_timer = "after#1"
                self.switch.request(False)
                r.check_capture()
                self.assertTrue(cancel.is_set())
                self.assertIsNone(r.job)
                self.assertFalse(self.switch.held)
                r.root.after_cancel.assert_called_once_with("after#1")
                r.inline.hide.assert_called_once()
                r.companion.hide.assert_called_once()
                r.receive(cancel,mode,None)
                r.preview(cancel,None)
                self.assertFalse(r.hud_pending)

    def test_cold_start_stale_and_duplicate_requests_are_ignored(self):
        with patch.object(shortcut,'captures',self.switch):
            r = Reader.__new__(Reader)
            r.capture_ticket = r.last_request = r.selection = r.capture_timer = None
            r.inline, r.companion = MagicMock(), MagicMock()
            r.inline.window = r.companion.win = r.job = r.settings = None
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
            r.capture.assert_called_once_with(auto=True,ticket=latest)
