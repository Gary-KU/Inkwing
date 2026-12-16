"""Translation backends with thread-local HTTP connections."""

import functools
import html
import re
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator

import requests

from crow_overlay_app.config import settings

AUTO = "自动切换"
ENHANCED = "增强自动"
GOOGLE = "Google"
MOZHI = "Mozhi · Google"
MEMORY = "MyMemory"
LOCAL = "仅识别文字"
ENGINES = (AUTO, ENHANCED, GOOGLE, MOZHI, MEMORY, LOCAL)
_ROUTES = {
    GOOGLE: (
        "https://translate.google.com/translate_a/single",
        "https://translate.googleapis.com/translate_a/single",
    ),
    MOZHI: ("https://mozhi.ducks.party/api/translate",),
    MEMORY: ("https://api.mymemory.translated.net/get",),
}


def load_engine() -> str:
    return settings.read_choice(settings.TRANSLATION_ENGINE, ENGINES)


def save_engine(name: str) -> None:
    settings.write_choice(settings.TRANSLATION_ENGINE, name, ENGINES)


class Unavailable(Exception):
    pass


def chunks(text: str, limit: int) -> Iterator[str]:
    # Keep UTF-8 boundaries intact, preferring spaces or punctuation.
    """Yield UTF-8 bounded segments, breaking at punctuation where possible."""
    while len(text.encode()) > limit:
        cut = len(text.encode()[:limit].decode("utf8", "ignore"))
        for i in range(cut, cut // 2, -1):
            if text[i - 1] in " \n。！？；，.?!;,":
                cut = i
                break
        yield text[:cut]
        text = text[cut:]
    if text:
        yield text


class Translator:
    def __init__(self):
        self.clients = threading.local()
        self.cooldown = {}
        self.limited = {}
        self.last = {}
        self.cached = functools.lru_cache(256)(self._request)

    @property
    def client(self) -> requests.Session:
        if not hasattr(self.clients, "session"):
            self.clients.session = requests.Session()
        return self.clients.session

    def _request(self, name: str, url: str, text: str, source: str, target: str) -> str:
        if name == MEMORY:
            if source == "auto":
                source = "en" if target == "zh-CN" else "zh-CN"
            params = {"q": text, "langpair": source + "|" + target}
        elif name == MOZHI:
            params = {"engine": "google", "from": source, "to": target, "text": text}
        else:
            params = {"client": "gtx", "sl": source, "tl": target, "dt": "t", "q": text}
        with self.client.get(url, params=params, timeout=(4, 6), allow_redirects=False) as response:
            if response.status_code == 429 or (
                name == MOZHI
                and response.status_code == 500
                and "status code: 429" in response.text[:256]
            ):
                raise Unavailable("服务限流")
            if response.status_code != 200:
                raise Unavailable("服务暂不可用")
            data = response.json()
            if name == MEMORY:
                if str(data.get("responseStatus")) != "200" or data.get("quotaFinished"):
                    raise Unavailable("额度不足或服务受限")
                value = html.unescape(data["responseData"]["translatedText"])
                exact = Counter(
                    html.unescape(m["translation"]).strip()
                    for m in data.get("matches") or []
                    if isinstance(m, dict)
                    and str(m.get("segment", "")).strip().rstrip(".。").casefold()
                    == text.strip().rstrip(".。").casefold()
                    and isinstance(m.get("translation"), str)
                    and m["translation"].strip()
                )
                if exact:
                    candidate, votes = exact.most_common(1)[0]
                    if votes >= 2 and votes * 2 > sum(exact.values()):
                        value = candidate
            elif name == MOZHI:
                value = data["translated-text"]
            else:
                value = "".join(v[0] for v in data[0] if v and v[0])
            if not isinstance(value, str) or not value.strip():
                raise Unavailable("未返回译文")
            return value.strip()

    def translate(
        self,
        text: str,
        source: str,
        target: str,
        engine: str,
        active: Callable[[], bool] = lambda: True,
    ) -> tuple[str, str]:
        """Try only the selected providers, checking cancellation before each segment."""
        if engine == LOCAL:
            return text, LOCAL
        if engine not in ENGINES:
            raise ValueError("未知引擎")
        if not target:
            target = (
                "en"
                if len(re.findall("[一-鿿]", text)) > len(re.findall("[A-Za-z]", text))
                else "zh-CN"
            )
        providers = {AUTO: (GOOGLE, MOZHI), ENHANCED: (GOOGLE, MOZHI, MEMORY)}.get(
            engine, (engine,)
        )
        routes = [(provider, endpoint) for provider in providers for endpoint in _ROUTES[provider]]
        now = time.monotonic()
        routes.sort(
            key=lambda r: (
                self.cooldown.get(r, 0) > now,
                r[0] == MEMORY,
                self.last.get(engine) != r,
            )
        )
        reason = "连接失败"
        for route in routes:
            name, url = route
            if self.limited.get(route, 0) > time.monotonic():
                reason = "服务限流，请稍后重试"
                continue
            if not active():
                raise InterruptedError()
            try:
                segments = []
                for part in chunks(text, 480 if name == MEMORY else 1500):
                    if not active():
                        raise InterruptedError()
                    segments.append(self.cached(name, url, part, source, target))
                if not active():
                    raise InterruptedError()
                self.last[engine] = route
                self.cooldown.pop(route, None)
                return (" " if target == "en" else "").join(segments), name
            except Unavailable as exc:
                reason = str(exc)
                if reason in ("服务限流", "额度不足或服务受限"):
                    self.limited[route] = time.monotonic() + 60
            except requests.Timeout:
                reason = "连接超时"
            except requests.RequestException:
                reason = "连接失败"
            except (KeyError, ValueError, TypeError, AttributeError, IndexError):
                reason = "服务返回异常"
            self.cooldown[route] = time.monotonic() + 60
        raise Unavailable(reason)
