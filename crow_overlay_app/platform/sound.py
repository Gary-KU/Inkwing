"""Quiet, opt-in feedback for completed tasks. No audio files or polling."""

import io
import math
import threading
import wave
from array import array
from functools import lru_cache

from crow_overlay_app.config import settings

_SAMPLE_RATE = 24000
_DURATION = 0.21
_playing = threading.Lock()


@lru_cache(maxsize=1)
def _tone() -> bytes:
    """A low-level, softly struck wooden note with a short, tapered tail."""
    samples = array("h")
    for index in range(round(_SAMPLE_RATE * _DURATION)):
        time = index / _SAMPLE_RATE
        attack = 1 - math.exp(-time / 0.004)
        envelope = attack * math.exp(-time / 0.049) * min(1.0, (_DURATION - time) / 0.036)
        phase = math.tau * 587.33 * time
        tone = math.sin(phase) + 0.16 * math.sin(phase * 2.01) * math.exp(-time / 0.022)
        samples.append(round(2650 * tone * envelope))
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setparams((1, 2, _SAMPLE_RATE, 0, "NONE", "not compressed"))
        output.writeframes(samples.tobytes())
    return stream.getvalue()


def _play() -> None:
    try:
        import winsound

        # Windows requires synchronous playback for an in-memory WAV.
        # This short-lived worker owns the bytes and never touches Tk.
        winsound.PlaySound(
            _tone(), winsound.SND_MEMORY | winsound.SND_NODEFAULT | winsound.SND_NOSTOP
        )
    except (ImportError, OSError, RuntimeError):
        # No device, unavailable sound driver or an already playing sound.
        pass
    finally:
        _playing.release()


def notify_ready() -> None:
    """Play once if enabled. Skip overlapping cues and never change system volume."""
    if not settings.read_flag(settings.READY_SOUND) or not _playing.acquire(blocking=False):
        return
    try:
        threading.Thread(target=_play, name="crow-ready", daemon=True).start()
    except RuntimeError:
        _playing.release()
