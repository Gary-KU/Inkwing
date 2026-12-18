"""Model catalog and reasoning controls shared by the reader and its backends."""

from dataclasses import dataclass

CODEX = "Codex"
DEEPSEEK = "DeepSeek"
QWEN = "通义千问"
LOCAL = "Ollama"
CUSTOM = "自定义"

CLI_DEFAULT = "CLI 默认"
_SOL = "gpt-6.2-sol"
_ASTRA = "gpt-6.3-astra"
CODEX_MODELS = (_SOL, "gpt-6-luna", _ASTRA, CLI_DEFAULT)
FAST_MODELS = (_SOL, _ASTRA)
QWEN_MODELS = ("qwen-flash", "qwen-plus", "qwen4-max")

DEEP_URL = "https://api.deepseek.com/chat/completions"
QWEN_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
LOCAL_URL = "http://localhost:11434/v1/chat/completions"


@dataclass(frozen=True, slots=True)
class Provider:
    """Only built-in endpoints can offer a key page or persist credentials."""

    url: str
    models: tuple[str, ...] = ()
    key_page: str | None = None


PRESETS = {
    CODEX: Provider("", CODEX_MODELS),
    DEEPSEEK: Provider(
        DEEP_URL,
        ("deepseek-flash", "deepseek-v4-pro"),
        key_page="https://platform.deepseek.com/api_keys",
    ),
    QWEN: Provider(
        QWEN_URL,
        QWEN_MODELS,
        key_page="https://help.aliyun.com/zh/model-studio/get-api-key",
    ),
    LOCAL: Provider(LOCAL_URL),
    CUSTOM: Provider("https://api.openai.com/v1/chat/completions"),
}
KEY_PROVIDERS = (DEEPSEEK, QWEN)
REMEMBERABLE = (*KEY_PROVIDERS, LOCAL)

LEVELS = {
    "none": "关闭",
    "low": "低",
    "medium": "中",
    "high": "高",
    "xhigh": "很高",
    "max": "最高",
    "on": "开启",
    "default": "跟随服务",
}


def levels(url: str, model: str) -> tuple[str, ...]:
    """Prefer the lowest effort and omit optional fields on unknown gateways."""
    if not url:
        return ("low", "medium", "high", "xhigh")
    if url == DEEP_URL:
        return ("none", "low", "high", "max")
    if url == QWEN_URL and model.startswith(QWEN_MODELS):
        return ("none", "on")
    if url == LOCAL_URL:
        return ("none", "low", "medium", "high", "default")
    return ("default", "none", "low", "medium", "high")
