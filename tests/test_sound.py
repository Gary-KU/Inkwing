"""The audio option must never play on import, in tests, or on a live refresh."""

import io
import unittest
import wave
from array import array
from unittest.mock import Mock, patch

from crow_overlay_app.config import settings
from crow_overlay_app.platform import sound
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui.overlay import OverlayController
from crow_overlay_app.ui.sound_option import sound_row


class SoundTests(unittest.TestCase):
    def test_supplied_cue_is_short_and_tapered(self):
        with wave.open(io.BytesIO(sound._tone())) as cue:
            self.assertEqual((cue.getnchannels(), cue.getsampwidth()), (1, 2))
            self.assertLess(cue.getnframes() / cue.getframerate(), 0.25)
            samples = array("h", cue.readframes(cue.getnframes()))
        self.assertEqual((samples[0], samples[-1]), (0, 0))
        self.assertTrue(1000 < max(map(abs, samples)) < 3100)

    def test_off_by_default_and_no_idle_thread(self):
        with (
            patch.object(settings, "_read", return_value=None),
            patch.object(sound.threading, "Thread") as spawn,
        ):
            self.assertFalse(sound_row(Mock())["selected"])
            sound.notify_ready()
            spawn.assert_not_called()

    @patch.object(sound, "notify_ready")
    def test_toggle_previews_only_on_enable(self, notify):
        with (
            patch.object(settings, "read_flag", side_effect=[False, True]),
            patch.object(settings, "write_flag") as write,
        ):
            for enabled in (True, False):
                row = sound_row(Mock())
                self.assertEqual(row["selected"], not enabled)
                row["command"]()
                write.assert_called_with(settings.READY_SOUND, enabled)
        notify.assert_called_once_with()

    @patch.object(sound, "notify_ready")
    def test_live_only_first_success_and_no_error(self, notify):
        app = OverlayController.__new__(OverlayController)
        app.session = TranslationSession("auto", "inline", live=True)
        app.on_result("", "未识别")
        notify.assert_not_called()
        app.on_result("你好", "")
        app.on_result("世界", "")
        notify.assert_called_once_with()
        app.session.live = False
        app.on_result("单次翻译", "")
        self.assertEqual(notify.call_count, 2)

    def test_missing_device_recovers_and_does_not_overlap(self):
        with (
            patch.object(settings, "read_flag", return_value=True),
            patch("winsound.PlaySound", side_effect=RuntimeError) as play,
        ):
            self.assertTrue(sound._playing.acquire(blocking=False))
            with patch.object(sound.threading, "Thread") as spawn:
                sound.notify_ready()
                spawn.assert_not_called()
            sound._play()
            play.assert_called_once()
            self.assertFalse(sound._playing.locked())
