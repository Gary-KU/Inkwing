"""One display language per process. Stored engine IDs and user text are never translated."""

from collections.abc import Sequence
from functools import cache

from crow_overlay_app.config import providers, settings
from crow_overlay_app.config.english import MESSAGES

PREFERENCE = "InterfaceLanguage"
NAMES = {
    "zh": "简体中文",
    "en": "English",
    "zh-Hant": "繁體中文",
    "ja": "日本語",
    "ko": "한국어",
}
CHOICES = ("system", *NAMES)
_current = "zh"


def system_language() -> str:
    from crow_overlay_app.platform.win32 import user_ui_language

    code = user_ui_language()
    primary = code & 0x3FF
    if primary == 0x04:
        return "zh-Hant" if code in (0x0404, 0x0C04, 0x1404, 0x7C04) else "zh"
    return {0x11: "ja", 0x12: "ko"}.get(primary, "en")


def preference() -> str:
    return settings.read_choice(PREFERENCE, CHOICES)


def initialize(args: Sequence[str]) -> None:
    """A command-line override is temporary and does not rewrite preferences."""
    global _current
    selected = next(
        (arg[7:] for arg in args if arg.startswith("--lang=") and arg[7:] in NAMES), None
    )
    selected = selected or preference()
    _current = system_language() if selected == "system" else selected


def current() -> str:
    return _current


def english() -> bool:
    return _current == "en"


@cache
def catalog(locale: str) -> dict[str, str]:
    """Only load extra catalogs when selected or previewed."""
    if locale == "zh-Hant":
        from crow_overlay_app.config import traditional

        return traditional.MESSAGES
    if locale == "ja":
        from crow_overlay_app.config import japanese

        return japanese.MESSAGES
    if locale == "ko":
        from crow_overlay_app.config import korean

        return korean.MESSAGES
    return MESSAGES if locale == "en" else {}


def ui(label: str, *values: object) -> str:
    """Translate a known UI key, then interpolate. Never translate arbitrary input."""
    return localized(_current, label, *values)


def localized(locale: str, label: str, *values: object) -> str:
    """Preview a language without mutating an already running window's locale."""
    pattern = catalog(locale).get(label, label)
    return pattern.format(*values) if values else pattern


def status_label(status: str) -> str:
    """Translate combined service errors without changing retry or quota decisions."""
    if _current == "zh":
        return status
    return " · ".join(ui(part) for part in status.split(" · "))


def model_title(value: str) -> str:
    """The CLI sentinel stays opaque to provider selection."""
    return ui(value) if value == providers.CLI_DEFAULT else value


def effort_title(level: str) -> str:
    if level == "none" and _current != "zh":
        return ui("关闭推理")
    return ui(providers.LEVELS[level])
