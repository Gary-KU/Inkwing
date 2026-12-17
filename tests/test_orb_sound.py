"""Verify mascot cues without opening an audio device or changing any preferences."""

import io
import unittest
import wave
from array import array
from pathlib import Path
from unittest.mock import patch

from crow_overlay_app.platform import orb_sound


class OrbSoundTests(unittest.TestCase):
    def test_original_is_played_directly_and_can_be_interrupted(self):
        import winsound
        with patch("winsound.PlaySound") as play:
            path = Path("naiwa-laugh.wav")
            orb_sound.play_recording(path)
            play.assert_called_once_with(
                str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
            )
            orb_sound.stop()
            play.assert_called_with(None, 0)

    def test_short_soft_calls_are_in_sync_with_the_gestures(self):
        for skin, length, starts in (
            ("crow", 0.65, (0.0, 0.32)),
            ("naiwa", 1.20, (0.0, 0.28, 0.58, 0.86)),
        ):
            with self.subTest(skin=skin):
                raw = orb_sound.clip(skin)
                self.assertIs(raw, orb_sound.clip(skin))
                with wave.open(io.BytesIO(raw)) as cue:
                    self.assertEqual((cue.getnchannels(), cue.getsampwidth()), (1, 2))
                    hz = cue.getframerate()
                    self.assertEqual(cue.getnframes(), round(hz * length))
                    pcm = array("h", cue.readframes(cue.getnframes()))
                self.assertEqual((pcm[0], pcm[-1]), (0, 0))
                self.assertLess(max(map(abs, pcm)), 4100)
                for start in starts:
                    offset = round(hz * start)
                    self.assertFalse(any(pcm[max(0, offset - hz // 100) : offset]))
                    self.assertGreater(max(map(abs, pcm[offset : offset + hz // 6])), 1400)

    def test_synthesis_stays_in_the_worker_and_calls_do_not_stack(self):
        with (
            patch.object(orb_sound.threading, "Thread") as thread,
            patch.object(orb_sound, "clip", return_value=b"audio") as render,
            patch("winsound.PlaySound", side_effect=RuntimeError) as device,
        ):
            orb_sound.play("crow")
            orb_sound.play("naiwa")
            self.assertTrue(orb_sound._playing.locked())
            thread.return_value.start.assert_called_once()
            render.assert_not_called()
            worker = thread.call_args.kwargs
            worker["target"](*worker["args"])
            render.assert_called_once_with("crow")
            device.assert_called_once()
            self.assertFalse(orb_sound._playing.locked())

    def test_unavailable_worker_does_not_block_the_next_call(self):
        with patch.object(orb_sound.threading, "Thread") as spawn:
            orb_sound.play("unknown")
            spawn.assert_not_called()
            spawn.return_value.start.side_effect = RuntimeError
            orb_sound.play("naiwa")
            self.assertFalse(orb_sound._playing.locked())
