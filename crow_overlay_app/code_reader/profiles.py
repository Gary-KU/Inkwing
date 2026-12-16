"""Code reader profiles, input validation, and explicit model-list requests."""

import hashlib
import json
import re
from urllib.parse import urlsplit

from crow_overlay_app.config import settings
from crow_overlay_app.config.providers import (
    CODEX,
    CODEX_MODELS,
    CUSTOM,
    FAST_MODELS,
    KEY_PROVIDERS,
    LOCAL,
    PRESETS,
    REMEMBERABLE,
    levels,
)
from crow_overlay_app.config.providers import DEEPSEEK as DEEPSEEK
from crow_overlay_app.config.providers import QWEN as QWEN
from crow_overlay_app.platform import vault

type Service = tuple[str, str, str]  # URL, model, in-memory credential


def hud_id(service: Service | None, model: str) -> str:
    """Scope automatic submission to the approved endpoint and model."""
    endpoint_id = service[0] if service else CODEX
    return hashlib.sha256((endpoint_id + "\n" + model).encode()).hexdigest()


def hud_enabled(service: Service | None, model: str) -> bool:
    return settings.read_text(settings.INLINE_CAPTURE) == hud_id(service, model)


def set_hud(service: Service | None, model: str, enabled: bool) -> None:
    """Store only the opt-in fingerprint, without any credential or URL."""
    settings.write_text(settings.INLINE_CAPTURE, hud_id(service, model) if enabled else "")


def identify(service: Service | None) -> str:
    """Resolve only exact preset URLs. Custom endpoints stay session-only."""
    if not service:
        return CODEX
    return next((name for name, preset in PRESETS.items() if preset.url == service[0]), CUSTOM)


def endpoint(value: str) -> str:
    """Normalize an editable API base before full service validation."""
    url = value.strip().rstrip("/")
    return url if not url or url.endswith("/chat/completions") else url + "/chat/completions"


def speed(name: str, service: Service | None = None) -> tuple[str, str]:
    """Read model and effort independently of provider credentials."""
    preset = PRESETS[name]
    model = service[1] if service else next(iter(preset.models), "")
    data = settings.read_object(settings.REASONING_PREFIX + name) if name != CUSTOM else {}
    if name == CODEX and data.get("model") in CODEX_MODELS:
        model = data["model"]
    effort = data.get("effort")
    choices = levels(preset.url, model)
    return model, effort if effort in choices else choices[0]


def fast_enabled(model: str) -> bool:
    """Opt-in to higher usage never transfers to a different model."""
    if model not in FAST_MODELS:
        return False
    data = settings.read_object(settings.REASONING_PREFIX + CODEX)
    return data.get("model") == model and data.get("fast") is True


def save_speed(name: str, model: str, effort: str, fast: bool = False) -> None:
    """Remember provider-specific effort and the selected Codex model."""
    if name == CUSTOM:
        return
    value: dict[str, str | bool] = {"effort": effort}
    if name == CODEX:
        value["model"] = model
        value["fast"] = model in FAST_MODELS and fast is True
    settings.write_object(settings.REASONING_PREFIX + name, value)


def remembered_key(name: str) -> str:
    """Never look up credentials using an address supplied by the UI."""
    return vault.read_key(PRESETS[name].url) if name in KEY_PROVIDERS else ""


def load_profile() -> Service | None:
    """Restore a previously chosen fixed endpoint, even if its key went missing."""
    data = settings.read_object(settings.CODE_PROFILE)
    provider = data.get("provider")
    if provider not in REMEMBERABLE or not isinstance(data.get("model"), str):
        return None
    try:
        key = remembered_key(provider)
    except OSError:
        key = ""
    try:
        return validate_service((PRESETS[provider].url, data["model"], key))
    except ValueError:
        return None


def store_profile(name: str, service: Service | None, remember: bool, forget: bool) -> None:
    """Persist only provider and model metadata. Store keys in the Windows vault."""
    active = {}
    if name in REMEMBERABLE:
        if not service or service[0] != PRESETS[name].url:
            raise ValueError("请核对服务地址。")
        if remember:
            if name in KEY_PROVIDERS:
                vault.save_key(service[0], service[2])
            active = {"provider": name, "model": service[1]}
        elif name in KEY_PROVIDERS and forget:
            vault.delete_key(service[0])
    settings.write_object(settings.CODE_PROFILE, active)


def selected_service(name: str, address: str, model: str, key: str) -> Service:
    """Accept editable endpoints only from the explicit custom profile."""
    url = endpoint(address) if name == CUSTOM else PRESETS[name].url
    if name in KEY_PROVIDERS and not key.strip():
        raise ValueError("请先填写该服务的 API Key。")
    return validate_service((url, model, "" if name == LOCAL else key))


def validate_service(service: Service) -> Service:
    """校验完整接口地址和凭据。允许本机服务不使用密钥。"""
    try:
        url, model, key = (part.strip() for part in service)
        target = urlsplit(url)
        if (
            not target.hostname
            or target.port == 0
            or target.username is not None
            or any(c in url for c in "?#\\")
            or not url.isprintable()
            or any(c.isspace() for c in url)
            or not target.path.rstrip("/").endswith("/chat/completions")
        ):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValueError("请填写完整的 /chat/completions 网址，勿附加账号或查询参数。") from None
    local = target.hostname in ("localhost", "127.0.0.1", "::1")
    if target.scheme != "https" and not (target.scheme == "http" and local):
        raise ValueError("请使用 HTTPS，仅允许本机服务使用 HTTP。")
    if not model or not model.isprintable():
        raise ValueError("请填写模型名称。")
    if key and not re.fullmatch(r"[!-~]+", key):
        raise ValueError("请检查 API Key 中的空格和特殊字符。")
    return url, model, key


def list_models(url: str, key: str) -> list[str]:
    """Fetch model IDs only, never user code, and do not follow redirects."""
    import requests

    url, _, key = validate_service((url, "catalog", key))
    headers = {"Authorization": "Bearer " + key} if key else {}
    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.get(
                url[: -len("chat/completions")] + "models",
                headers=headers,
                allow_redirects=False,
                timeout=(8, 12),
                stream=True,
            ) as response:
                if response.status_code in (401, 403):
                    raise RuntimeError("密钥无效或没有权限，请核对服务与密钥。")
                if response.status_code == 402:
                    raise RuntimeError("账户余额不足，请检查服务商账户。")
                if response.status_code != 200:
                    raise RuntimeError(
                        f"无法读取模型列表（HTTP {response.status_code}），也可以手填模型名。"
                    )
                raw = bytearray()
                for chunk in response.iter_content(16384):
                    raw.extend(chunk)
                    if len(raw) > 2_000_000:
                        raise ValueError
                items = json.loads(raw)["data"]
                ids = [
                    item["id"]
                    for item in items
                    if isinstance(item, dict)
                    and isinstance(item.get("id"), str)
                    and item["id"].isprintable()
                    and 0 < len(item["id"]) <= 160
                ]
                if not ids:
                    raise ValueError
                return list(dict.fromkeys(ids))[:800]
    except requests.RequestException:
        raise RuntimeError("无法连接，请检查网络或本地服务是否正在运行。") from None
    except (KeyError, TypeError, ValueError, RecursionError):
        raise RuntimeError("未获取到模型列表，请手动填写模型名。") from None
