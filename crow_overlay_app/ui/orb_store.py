"""Persistence for one badge. Its owner decides how a character change is applied."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Protocol

from crow_overlay_app.config import settings
from crow_overlay_app.config.characters import CHARACTERS, NAIWA


class CompanionStore(Protocol):
    """Choose includes the off action. Saving position must never select a skin."""

    exit_label: ClassVar[str]

    @property
    def choose(self) -> Callable[[str], None]: ...

    def load(self) -> dict: ...

    def save(self, skin: str, *, x: int, y: int, sound: bool) -> None: ...


@dataclass(frozen=True, slots=True)
class RegistryStore:
    """A peer may have just changed the character. Write only the options value."""

    choose: Callable[[str], None]
    exit_label: ClassVar[str] = "隐藏悬浮球"

    def load(self) -> dict:
        return settings.read_object(settings.COMPANION_OPTIONS)

    def save(self, skin: str, *, x: int, y: int, sound: bool) -> None:
        settings.write_object(settings.COMPANION_OPTIONS, dict(x=x, y=y, sound=sound))


class PreviewStore:
    """Keep the standalone preview's original JSON format and best-effort saves."""

    exit_label: ClassVar[str] = "退出悬浮球预览"

    def __init__(self, folder: Path, choose: Callable[[str], None]) -> None:
        self.path = folder / "preview.json"
        self.choose = choose
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            data = {}
        self._state = data if isinstance(data, dict) else {}

    @property
    def skin(self) -> str:
        value = self._state.get("skin")
        return value if isinstance(value, str) and value in CHARACTERS else NAIWA

    def load(self) -> dict:
        return self._state.copy()

    def save(self, skin: str, *, x: int, y: int, sound: bool) -> None:
        self._state = dict(skin=skin, x=x, y=y, sound=sound)
        try:
            self.path.write_text(json.dumps(self._state), encoding="utf-8")
        except OSError:
            # Read-only preview folders still allow trying the current session.
            pass
