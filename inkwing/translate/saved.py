"""Opt-in provider profiles and the last active profile in Windows Credential Manager."""

import json
from hashlib import sha256

from inkwing.platform import vault
from inkwing.translate import custom


def _record(profile: custom.Service) -> str:
    values = [profile.kind, profile.url, profile.model, profile.key]
    if profile.preset:
        values.extend((profile.app_id, profile.preset))
    elif profile.app_id:
        values.append(profile.app_id)
    payload = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
    # Detect accidental corruption even if an altered URL is still syntactically valid.
    return sha256(payload.encode("utf-8")).hexdigest() + "\n" + payload


def load(kind: str = "") -> custom.Service | None:
    """Restore only intact, canonical settings. Never probe a saved endpoint here."""
    try:
        if kind and kind not in custom.KINDS:
            return None
        raw = vault.read_translation(kind) if kind else vault.read_translation()
        if not raw:
            return None
        values = json.loads(raw.partition("\n")[2])
        if not isinstance(values, list) or len(values) not in (4, 5, 6):
            return None
        profile = custom.service(*values)
        return profile if _record(profile) == raw and (not kind or kind == profile.kind) else None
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
        checked = custom.service(
            profile.kind, profile.url, profile.model, profile.key, profile.app_id, profile.preset
        )
        vault.save_translation(_record(checked))
    except OSError:
        raise OSError("无法更新 Windows 凭据，请检查当前账户权限。") from None


def select(profile: custom.Service, keep: bool) -> None:
    """Keep other providers' slots when changing or forgetting the chosen provider."""
    checked = custom.service(
        profile.kind, profile.url, profile.model, profile.key, profile.app_id, profile.preset
    )
    try:
        if keep:
            record = _record(checked)
            vault.save_translation(record, checked.kind)
            vault.save_translation(record)
        else:
            vault.delete_translation(checked.kind)
            vault.delete_translation()
    except OSError:
        raise OSError("无法更新 Windows 凭据，请检查当前账户权限。") from None
