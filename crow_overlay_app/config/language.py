"""Process-wide presentation language, selected once before loading the UI."""

from collections.abc import Sequence

from crow_overlay_app.config import providers, settings
from crow_overlay_app.config.english import MESSAGES

PREFERENCE = "InterfaceLanguage"
CHOICES = ("system", "zh", "en")
_current = "zh"


def system_language() -> str:
    from crow_overlay_app.platform.win32 import user_ui_language

    return "zh" if user_ui_language() & 0x3FF == 0x04 else "en"


def preference() -> str:
    return settings.read_choice(PREFERENCE, CHOICES)


def initialize(args: Sequence[str]) -> None:
    """A command-line override is temporary and does not rewrite preferences."""
    global _current
    selected = next((arg[7:] for arg in args if arg in ("--lang=en", "--lang=zh")), None)
    selected = selected or preference()
    _current = system_language() if selected == "system" else selected


def english() -> bool:
    return _current == "en"


def ui(label: str, *values: object) -> str:
    """Translate a known UI key, then interpolate. Never translate arbitrary input."""
    return localized(english(), label, *values)


def localized(in_english: bool, label: str, *values: object) -> str:
    """Preview a language without mutating an already running window's locale."""
    pattern = MESSAGES.get(label, label) if in_english else label
    return pattern.format(*values) if values else pattern


def status_label(status: str) -> str:
    """Translate combined service errors without changing retry or quota decisions."""
    if not english():
        return status
    return " · ".join(ui(part) for part in status.split(" · "))


def model_title(value: str) -> str:
    """The CLI sentinel has a localized caption. Model identifiers stay opaque."""
    return ui(value) if value == providers.CLI_DEFAULT else value


def effort_title(level: str) -> str:
    if level == "none" and english():
        return ui("关闭推理")
    return ui(providers.LEVELS[level])
