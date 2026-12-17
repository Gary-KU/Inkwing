"""Keep stale events out of the visible translation session."""

import unittest
from unittest.mock import Mock, patch

from crow_overlay_app.platform import hotkeys, win32
from crow_overlay_app.translate.session import TranslationSession
from tests.overlay_fixture import build_overlay


class SessionTests(unittest.TestCase):
    def test_advance_invalidates_old_jobs(self):
        session = TranslationSession("auto", "inline")
        controller = build_overlay(session)
        session.region = (8, 10, 420, 150)
        session.busy = True
        previous = session.epoch
        self.assertTrue(session.accepts(previous))
        controller.flow.invalidate()
        controller.workers.cancel.assert_called_once()
        self.assertFalse(session.accepts(previous))
        self.assertFalse(session.busy)
        session.region = None
        self.assertFalse(session.accepts(session.epoch))

    def test_private_bounded_history(self):
        session = TranslationSession("auto", "inline")
        for index in range(30):
            session.answer = str(index)
            session.remember()
        session.answer = "20"
        session.remember()
        self.assertEqual(len(session.history), 20)
        self.assertEqual(session.history[0], ("", "20"))
        self.assertEqual(TranslationSession("auto", "inline").history, [])

    def test_conflicting_live_key_releases_single_key(self):
        with (
            patch.object(win32, "register_hotkey", side_effect=[True, False]),
            patch.object(win32, "unregister_hotkey") as release,
        ):
            listener = hotkeys.HotkeyCoordinator(Mock(), Mock())
            self.assertFalse(listener.start())
            listener.close()
            release.assert_called_once_with(None, hotkeys.SINGLE)
