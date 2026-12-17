"""Persisted translation modes shared by drawing and layout code."""

from crow_overlay_app.config import settings

REPLACE = "原位替换"
DUAL = "双语对照"
CARD = "悬浮卡片"
MODES = (REPLACE, DUAL, CARD)


def preferred() -> str:
    """Load the preferred projection mode."""
    return settings.read_choice(settings.DISPLAY_MODE, MODES)


def save(name: str) -> None:
    """Persist the selected projection mode."""
    settings.write_choice(settings.DISPLAY_MODE, name, MODES)


def capture_enabled() -> bool:
    """Return whether overlays may appear in screenshots."""
    return settings.read_flag(settings.INCLUDE_CAPTURE)


def save_capture(enabled: bool) -> None:
    """Persist the opt-in screenshot setting."""
    settings.write_flag(settings.INCLUDE_CAPTURE, enabled)
