"""Play the local recording asynchronously. Synthesize fallback cues off Tk."""

import io
import math
import random
import threading
import wave
from array import array
from functools import lru_cache
from pathlib import Path

_RATE = 24000
_playing = threading.Lock()
_recording = False


def play_recording(path: Path) -> None:
    """Play the supplied WAV at its original level, restarting on a new pair."""
    global _recording
    try:
        import winsound

        winsound.PlaySound(
            str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
        )
        _recording = True
    except (ImportError, OSError, RuntimeError):
        _recording = False


def stop() -> None:
    """Cancel only this process's cue. Never change the system mixer."""
    global _recording
    if not _recording and not _playing.locked():
        return
    try:
        import winsound

        winsound.PlaySound(None, 0)
    except (ImportError, OSError, RuntimeError):
        pass
    _recording = False

# Onset, duration, pitch at the beginning, crest and release, relative emphasis.
_CALLS = {
    "crow": (
        (0.00, 0.282, 393, 540, 365, 0.96),
        (0.32, 0.330, 420, 517, 316, 0.88),
    ),
    "naiwa": (
        (0.00, 0.260, 321, 454, 292, 0.91),
        (0.28, 0.267, 332, 493, 325, 1.00),
        (0.58, 0.247, 305, 467, 310, 0.95),
        (0.86, 0.340, 312, 429, 237, 0.86),
    ),
}


def _resonate(source, output, start, low, high, bandwidth, weight, openness):
    """A damped resonator whose frequency follows the opening of the mouth."""
    decay = math.exp(-math.pi * bandwidth / _RATE)
    damp = decay * decay
    last = prev = older = 0.0
    for i, sample in enumerate(source):
        if i % 24 == 0:  # Update the resonance every millisecond.
            angle = math.tau * (low + (high - low) * openness[i]) / _RATE
            pole = 2 * decay * math.cos(angle)
            gain = 2 * (1 - decay) * math.cos(angle / 2) * weight
        value = pole * prev - damp * older + gain * (sample - 0.90 * last)
        last = sample
        output[start + i] += value
        older, prev = prev, value


def _syllable(output, call, bird, rng):
    onset, duration, initial, peak, end, emphasis = call
    start, count = round(onset * _RATE), round(duration * _RATE)
    source, openness = [], []
    phase = jitter = 0.0
    pulse = 1.0
    for i in range(count):
        t = i / _RATE
        u = i / (count - 1)
        # Start with air, then let the voice catch and trail off into another breath.
        mouth = math.sin(math.pi * u**(0.57 if bird else 0.75))
        openness.append(mouth)
        breath = math.sin(math.pi * u**0.64)
        voiced = min(1.0, max(0.0, (t - (0.009 if bird else 0.032)) * 32))
        voiced *= min(1.0, max(0.0, (0.9 - u) * 4))
        pitch = initial + (end - initial) * u + (peak - initial) * mouth
        if not bird:
            pitch *= 1 + 0.045 * math.sin(math.tau * (5.7 * t + onset))
        pitch *= 1 + jitter + 0.018 * math.sin(math.tau * 12 * t)
        phase += pitch / _RATE
        if phase >= 1:
            phase -= 1
            jitter = (rng.random() - 0.5) * (0.15 if bird else 0.042)
            pulse = 1 + (rng.random() - 0.5) * (0.92 if bird else 0.24)
        # Differentiated glottal pulse with a slow opening and quicker closure.
        if phase < 0.46:
            glottis = math.sin(math.pi * phase / 0.46)
        elif phase < 0.68:
            glottis = -2.09 * math.sin(math.pi * (phase - 0.46) / 0.44)
        else:
            glottis = 0.0
        if bird:
            glottis *= 1 + 0.37 * math.sin(math.tau * (69 + 31 * u) * t)
        air = (2 * rng.random() - 1) * ((0.40 if bird else 0.17) + 0.85 * (1 - voiced))
        source.append(breath * (air + glottis * voiced * pulse))

    # Parallel vocal-tract resonances. The last laugh relaxes into a lower vowel.
    formants = (
        ((690, 970, 310, 0.82), (1270, 1550, 365, 1.09), (2180, 2550, 460, 0.51))
        if bird
        else ((570, 980, 235, 1.0), (1890, 1590, 280, 0.88), (3090, 3250, 380, 0.35))
    )
    for band in formants:
        _resonate(source, output, start, *band, openness)
    for i in range(count):
        taper = min(1, i / 96, (count - i - 1) / 288)
        output[start + i] *= emphasis * taper


@lru_cache(maxsize=2)
def clip(skin: str) -> bytes:
    """Synthesize a deterministic, quiet mono WAV once for each mascot."""
    calls = _CALLS[skin]
    output = [0.0] * round(_RATE * sum(calls[-1][:2]))
    rng = random.Random(387 if skin == "crow" else 863)
    for call in calls:
        _syllable(output, call, skin == "crow", rng)
    gain = 3850 / max(map(abs, output))
    pcm = array("h", (round(value * gain) for value in output))
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, _RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm.tobytes())
    return stream.getvalue()


def short_wav(data: bytes) -> tuple[bytes, float]:
    """Limit local custom cues to short PCM samples and cap their peaks."""
    if len(data) > 1_000_000:
        raise ValueError("Too large")
    try:
        with wave.open(io.BytesIO(data), "rb") as sound:
            rate, channels = sound.getframerate(), sound.getnchannels()
            frames = sound.getnframes()
            if (
                channels not in (1, 2) or sound.getsampwidth() != 2
                or not 8000 <= rate <= 48000 or not 0 < frames <= rate * 5
            ):
                raise ValueError("Unsupported PCM format")
            pcm = array("h", sound.readframes(frames))
    except (wave.Error, EOFError) as exc:
        raise ValueError("Invalid WAV") from exc
    if len(pcm) != frames * channels:
        raise ValueError("Truncated WAV")
    peak = max(map(abs, pcm))
    if peak > 4800:
        pcm = array("h", (round(x * 4800 / peak) for x in pcm))
    output = io.BytesIO()
    with wave.open(output, "wb") as sound:
        sound.setparams((channels, 2, rate, frames, "NONE", ""))
        sound.writeframes(pcm.tobytes())
    return output.getvalue(), frames / rate


def _play(skin: str, custom: bytes | None = None) -> None:
    try:
        import winsound

        winsound.PlaySound(
            custom or clip(skin), winsound.SND_MEMORY | winsound.SND_NODEFAULT | winsound.SND_NOSTOP
        )
    except (ImportError, OSError, RuntimeError):
        pass
    finally:
        _playing.release()


def play(skin: str, custom: bytes | None = None) -> None:
    """Ignore repeat gestures while a mascot is talking. The caller owns consent."""
    if skin not in _CALLS or not _playing.acquire(blocking=False):
        return
    try:
        threading.Thread(target=_play, args=(skin, custom), name="inkwing-orb", daemon=True).start()
    except RuntimeError:
        _playing.release()
