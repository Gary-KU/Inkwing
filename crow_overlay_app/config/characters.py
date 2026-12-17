"""Stable desktop companion IDs and media metadata, independent of UI and persistence."""

from dataclasses import dataclass

OFF = "off"
CROW = "crow"
NAIWA = "naiwa"


@dataclass(frozen=True, slots=True)
class Character:
    """Store untranslated keys. Timings describe the fallback without a recording."""

    label: str
    accent: str
    duration: float
    seed: int
    # Onset, duration, initial pitch, peak pitch, final pitch and relative emphasis.
    calls: tuple[tuple[float, float, int, int, int, float], ...]
    sprite: str = ""
    laugh: str = ""


CHARACTERS = {
    CROW: Character(
        label="墨翎小乌鸦",
        accent="#73f1ce",
        duration=0.69,
        seed=387,
        calls=(
            (0.00, 0.282, 393, 540, 365, 0.96),
            (0.32, 0.330, 420, 517, 316, 0.88),
        ),
    ),
    NAIWA: Character(
        label="奶蛙",
        accent="#ffd666",
        duration=1.56,
        seed=863,
        calls=(
            (0.00, 0.260, 321, 454, 292, 0.91),
            (0.28, 0.267, 332, 493, 325, 1.00),
            (0.58, 0.247, 305, 467, 310, 0.95),
            (0.86, 0.340, 312, 429, 237, 0.86),
        ),
        sprite="naiwa.png",
        laugh="naiwa-laugh",
    ),
}
