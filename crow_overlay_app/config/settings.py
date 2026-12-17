"""Windows preferences shared by the translator and code reader.

Keep the published HKCU names stable. Reads never create keys, and writes
propagate OSError so the UI can report a failed change. Secrets do not belong
here: API credentials live exclusively in platform.vault.
"""

import json
import winreg

REGISTRY_PATH = r"Software\CrowOverlay"
APPEARANCE = "Appearance"
DISPLAY_MODE = "DisplayMode"
TRANSLATION_ENGINE = "TranslationEngine"
INCLUDE_CAPTURE = "IncludeTranslationInCapture"
LOCK_SCROLL = "LockTranslationScroll"
IMMERSIVE = "ImmersiveReplace"
CODE_HOTKEY = "CodeHotkey"
READY_SOUND = "ReadySound"
AUTO_UPDATES = "CheckForUpdates"
LAST_UPDATE = "LastUpdateCheck"
AVAILABLE_UPDATE = "AvailableUpdate"
EARLY_MOZHI = "EarlyMozhi"
OFFLINE_FIRST = "OfflineTranslationFirst"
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
    if name in (CODE_HOTKEY, READY_SOUND, EARLY_MOZHI, OFFLINE_FIRST):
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


def read_object(name: str) -> dict:
    """Malformed or outdated JSON must not prevent startup."""
    try:
        data = json.loads(read_text(name))
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def write_object(name: str, fields: dict) -> None:
    write_text(name, json.dumps(fields))
