"""Choose a welcome greeting from local language settings, independent of app language."""

from locale import windows_locale

from crow_overlay_app.platform import win32

_WORDS = {
    "ar": "مرحبًا",
    "bn": "নমস্কার",
    "cs": "Dobrý den",
    "da": "Hej",
    "de": "Hallo",
    "el": "Γεια σας",
    "en": "Hello",
    "es": "Hola",
    "fi": "Hei",
    "fr": "Bonjour",
    "he": "שלום",
    "hi": "नमस्ते",
    "hu": "Szia",
    "id": "Halo",
    "it": "Ciao",
    "ja": "こんにちは",
    "ko": "안녕하세요",
    "mr": "नमस्कार",
    "ms": "Hai",
    "nb": "Hei",
    "nl": "Hallo",
    "pl": "Dzień dobry",
    "pt": "Olá",
    "ro": "Bună",
    "ru": "Здравствуйте",
    "sv": "Hej",
    "ta": "வணக்கம்",
    "te": "నమస్కారం",
    "th": "สวัสดี",
    "tr": "Merhaba",
    "uk": "Вітаю",
    "vi": "Xin chào",
    "yue": "您好",
}


def _lookup(name: str) -> str | None:
    language, *tags = name.strip().lower().replace("_", "-").split("-")
    # An explicit script takes precedence over a country with several languages.
    if language == "zh":
        if tags and tags[0] in ("hant", "cht", "tw", "hk", "mo"):
            return "您好"
        return "你好"
    if language == "pt" and tags[:1] == ["br"]:
        return "Oi"
    return _WORDS.get(language)


def greeting(locale: str, ui_language: int = 0) -> str:
    """Prefer the region format, then the UI language ID and finally English."""
    return _lookup(locale) or _lookup(windows_locale.get(ui_language, "")) or "Hello"


def local_greeting() -> str:
    """Read only Windows locale settings. Missing APIs must not block startup."""
    try:
        name = win32.user_locale_name()
    except (AttributeError, OSError):
        name = ""
    if word := _lookup(name):
        return word
    try:
        return greeting("", win32.user_ui_language())
    except (AttributeError, OSError):
        return "Hello"
