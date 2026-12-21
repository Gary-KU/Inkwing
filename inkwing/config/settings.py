"""Windows preferences shared by the translator and code reader.

Keep the published HKCU names stable. Reads never create keys, and writes
propagate OSError so the UI can report a failed change. Secrets do not belong
here: API credentials live exclusively in platform.vault.
"""

import json
import winreg
from collections.abc import Callable

from inkwing.config.characters import CHARACTERS, OFF

REGISTRY_PATH = r"Software\CrowOverlay"
APPEARANCE = "Appearance"
COMPANION = "DesktopCompanion"
COMPANIONS = (OFF, *CHARACTERS)
COMPANION_OPTIONS = "DesktopCompanionOptions"
DISPLAY_MODE = "DisplayMode"
TRANSLATION_ENGINE = "TranslationEngine"
INCLUDE_CAPTURE = "IncludeTranslationInCapture"
LOCK_SCROLL = "LockTranslationScroll"
SCROLL_MODE = "TranslationScrollMode"
WAIT_SCROLL_MODE = "TranslationWaitScrollMode"
SCROLL_DISMISS = "dismiss"
SCROLL_LOCK = "lock"
SCROLL_ALLOW = "allow"
SCROLL_MODES = (SCROLL_DISMISS, SCROLL_LOCK, SCROLL_ALLOW)
IMMERSIVE = "ImmersiveReplace"
CODE_HOTKEY = "CodeHotkey"
READY_SOUND = "ReadySound"
AUTO_UPDATES = "CheckForUpdates"
LAST_UPDATE = "LastUpdateCheck"
AVAILABLE_UPDATE = "AvailableUpdate"
EARLY_MOZHI = "EarlyMozhi"
OFFLINE_FIRST = "OfflineTranslationFirst"
TECH_ONLINE = "TechnicalTextOnlineFirst"
TECH_CUSTOM_FIRST = "TechCustomFirst"
AUTO_REFINE = "AutoLocalLongRefinement"
CODE_PROFILE = "CodeProfile"
INLINE_CAPTURE = "InlineCapture"
REASONING_PREFIX = "Reasoning."


def _read(name: str) -> tuple[object, int] | None:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, REGISTRY_PATH, 0, winreg.KEY_QUERY_VALUE
        ) as key:
            return winreg.QueryValueEx(key, name)
    except OSError:
        return None


def _write(name: str, kind: int, value: str | int) -> None:
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, REGISTRY_PATH, 0, winreg.KEY_SET_VALUE
    ) as key:
        winreg.SetValueEx(key, name, 0, kind, value)


def read_flag(name: str) -> bool:
    """Preserve the original defaults and per-setting DWORD checks."""
    item = _read(name)
    if name in (LOCK_SCROLL, IMMERSIVE, AUTO_UPDATES):
        return item is None or item[1] != winreg.REG_DWORD or item[0] != 0
    if name == INCLUDE_CAPTURE:
        return item is not None and item[0] == 1
    if name in (CODE_HOTKEY, READY_SOUND, EARLY_MOZHI, OFFLINE_FIRST, TECH_ONLINE, TECH_CUSTOM_FIRST, AUTO_REFINE):
        return item is not None and item[1] == winreg.REG_DWORD and item[0] == 1
    raise ValueError(name)


def write_flag(name: str, enabled: bool) -> None:
    if name not in (
        LOCK_SCROLL,
        IMMERSIVE,
        INCLUDE_CAPTURE,
        CODE_HOTKEY,
        READY_SOUND,
        AUTO_UPDATES,
        EARLY_MOZHI,
        OFFLINE_FIRST,
        TECH_ONLINE,
        TECH_CUSTOM_FIRST,
        AUTO_REFINE,
    ):
        raise ValueError(name)
    _write(name, winreg.REG_DWORD, int(bool(enabled)))


def read_text(name: str) -> str:
    item = _read(name)
    return item[0] if item and isinstance(item[0], str) else ""


def write_text(name: str, value: str) -> None:
    _write(name, winreg.REG_SZ, value)


def read_choice(name: str, choices: tuple[str, ...]) -> str:
    """The first choice is the default for absent or unrecognized values."""
    value = read_text(name)
    return value if value in choices else choices[0]


def write_choice(name: str, value: str, choices: tuple[str, ...]) -> None:
    if value not in choices:
        raise ValueError(value)
    write_text(name, value)


def scroll_mode(*, waiting: bool = False) -> str:
    """Read the waiting rule separately and keep existing choices for visible results."""
    if waiting:
        return read_choice(WAIT_SCROLL_MODE, SCROLL_MODES)
    current = _read(SCROLL_MODE)
    if current and current[1] == winreg.REG_SZ:
        mode = current[0]
        if isinstance(mode, str) and mode in SCROLL_MODES:
            return mode
    legacy = _read(LOCK_SCROLL)
    if legacy == (1, winreg.REG_DWORD):
        return SCROLL_LOCK
    if legacy == (0, winreg.REG_DWORD):
        return SCROLL_ALLOW
    return SCROLL_DISMISS


def read_object(name: str) -> dict:
    """Malformed or outdated JSON must not prevent startup."""
    try:
        data = json.loads(read_text(name))
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def write_object(name: str, fields: dict) -> None:
    write_text(name, json.dumps(fields))


def has_preferences() -> bool:
    """A pre-welcome installation can have preferences but no onboarding marker."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, REGISTRY_PATH, 0, winreg.KEY_QUERY_VALUE
        ) as key:
            return winreg.QueryInfoKey(key)[1] > 0
    except OSError:
        return False


def save_welcome(
    language_key: str,
    choice: str | None,
    daily: bool | None,
    finish: Callable[[], None],
    *,
    appearance: str | None = None,
    companion: str | None = None,
) -> None:
    """Write only edited preferences. Undo those writes if sign-in registration fails."""
    changes = {}
    if choice is not None:
        changes[language_key] = (winreg.REG_SZ, choice)
    if daily is not None:
        changes[AUTO_UPDATES] = (winreg.REG_DWORD, int(daily))
    if appearance is not None:
        changes[APPEARANCE] = (winreg.REG_SZ, appearance)
    if companion is not None:
        if companion not in COMPANIONS:
            raise ValueError(companion)
        changes[COMPANION] = (winreg.REG_SZ, companion)
    before = {}
    try:
        for name, (kind, value) in changes.items():
            old = _read(name)
            if old == (value, kind):
                continue
            _write(name, kind, value)
            before[name] = old
        finish()
    except OSError:
        for name, old in before.items():
            if old is None:
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER, REGISTRY_PATH, 0, winreg.KEY_SET_VALUE
                ) as key:
                    winreg.DeleteValue(key, name)
            else:
                _write(name, old[1], old[0])
        raise
