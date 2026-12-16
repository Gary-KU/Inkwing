"""One opt-in translation profile, independent of code reader credentials."""

import json
from hashlib import sha256

from crow_overlay_app.platform import vault
from crow_overlay_app.translate import custom


def _record(profile: custom.Service) -> str:
    values = [profile.kind, profile.url, profile.model, profile.key]
    payload = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
    # Detect accidental corruption even if an altered URL is still syntactically valid.
    return sha256(payload.encode("utf-8")).hexdigest() + "\n" + payload


def load() -> custom.Service | None:
    """Restore only intact, canonical settings. Never probe a saved endpoint here."""
    try:
        raw = vault.read_translation()
        if not raw:
            return None
        values = json.loads(raw.partition("\n")[2])
        if not isinstance(values, list) or len(values) != 4:
            return None
        profile = custom.service(*values)
        return profile if _record(profile) == raw else None
    except (OSError, ValueError, TypeError, RecursionError):
        return None


def remember(profile: custom.Service | None) -> None:
    """Replace the whole record in one write, or forget only the translation slot."""
    try:
        if profile is None:
            vault.delete_translation()
            return
        if not isinstance(profile, custom.Service):
            raise ValueError("请检查翻译服务设置。")
        checked = custom.service(profile.kind, profile.url, profile.model, profile.key)
        vault.save_translation(_record(checked))
    except OSError:
        raise OSError("无法更新 Windows 凭据，请检查当前账户权限。") from None
