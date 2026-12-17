"""Translation backends with bounded failover and in-memory reuse."""

import functools
import html
import re
import threading
import time
from collections import Counter, OrderedDict
from collections.abc import Callable, Iterator

import requests

from crow_overlay_app.config import settings
from crow_overlay_app.translate import custom
from crow_overlay_app.translate.interface_terms import (
    offline_greeting,
    translate_labels,
)
from crow_overlay_app.translate.offline import OfflineClient, language_pair
from crow_overlay_app.translate.quality import translate_english
from crow_overlay_app.translate.transport import (
    LIMITS,
    QUOTA,
    RATE_LIMIT,
    Reply,
    Route,
    Transport,
    Unavailable,
)

AUTO = "自动切换"
CUSTOM = "自定义翻译器"
GOOGLE = "Google"
MOZHI = "Mozhi · Google"
MEMORY = "MyMemory"
OCR_ONLY = "仅识别文字"
OFFLINE_PACK = "仅本机翻译"
ENGINES = (AUTO, OFFLINE_PACK, GOOGLE, MOZHI, MEMORY, CUSTOM, OCR_ONLY)
_ROUTES = {
    GOOGLE: (
        "https://translate.google.com/translate_a/single",
        "https://translate.googleapis.com/translate_a/single",
    ),
    MOZHI: ("https://mozhi.ducks.party/api/translate",),
    MEMORY: ("https://api.mymemory.translated.net/get",),
}


def load_engine() -> str:
    choice = settings.read_choice(settings.TRANSLATION_ENGINE, (*ENGINES, "增强自动"))
    return AUTO if choice == "增强自动" else choice


def save_engine(name: str) -> None:
    settings.write_choice(settings.TRANSLATION_ENGINE, name, ENGINES)


def early_fallback_enabled() -> bool:
    """Parallel text sharing is opt-in, even in automatic mode."""
    return settings.read_flag(settings.EARLY_MOZHI)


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


_MOZHI_LIMIT = re.compile(
    r"""\b(?:status(?:[_ -]?code)?|code)["']?\s*[:=]\s*["']?429\b"""
    r"|\b429\s+too many requests\b|\bHTTP(?:/\d(?:\.\d)?)?\s+429\b",
    re.IGNORECASE,
)


def _memory_status(data: dict, http_status: int) -> None:
    """A confirmed daily quota is more specific than a generic 429."""
    status = str(data.get("responseStatus", ""))
    details = str(data.get("responseDetails", "")).casefold()
    if str(data.get("quotaFinished", "")).casefold() in ("true", "1") or (
        status != "200" and "used all available free translations" in details
    ):
        raise Unavailable(QUOTA)
    if http_status == 429 or status == "429":
        raise Unavailable(RATE_LIMIT)
    if status != "200":
        raise Unavailable("服务暂不可用")


class Translator:
    def __init__(self, *, offline: OfflineClient | None = None):
        self._offline = offline
        self._transport = Transport()
        # Cancelled model requests may still occupy their sockets during a long
        # cold start. They must never exhaust the built-in providers' slots.
        self._custom_transport = Transport()
        self._lock = threading.Lock()
        self.cooldown: dict[Route, float] = {}
        self._reasons: dict[Route, str] = {}
        self.last: dict[str, Route] = {}
        self._accepted: OrderedDict[tuple[str, ...], tuple[str, str]] = OrderedDict()
        self.cached = functools.lru_cache(256)(self._request)

    def _request(self, name: str, url: str, text: str, source: str, target: str) -> str:
        if name == MEMORY:
            if source == "auto":
                source = "en" if target == "zh-CN" else "zh-CN"
            params = {"q": text, "langpair": source + "|" + target}
        elif name == MOZHI:
            params = {"engine": "google", "from": source, "to": target, "text": text}
        else:
            params = {"client": "gtx", "sl": source, "tl": target, "dt": "t", "q": text}
        timeout = (2.0, 3.2) if name == GOOGLE else (2.6, 3.6)
        with (
            self._transport.session(url) as client,
            client.get(url, params=params, timeout=timeout, allow_redirects=False) as response,
        ):
            if response.status_code == 429:
                if name == MEMORY:
                    try:
                        body = response.json()
                    except ValueError:
                        body = None
                    if isinstance(body, dict):
                        _memory_status(body, response.status_code)
                raise Unavailable(RATE_LIMIT)
            if response.status_code != 200:
                if name == MOZHI and _MOZHI_LIMIT.search(response.text[:768]):
                    raise Unavailable(RATE_LIMIT)
                raise Unavailable("服务暂不可用")
            data = response.json()
            if name == MEMORY:
                _memory_status(data, response.status_code)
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
                value = data.get("translated-text")
                if not value and (
                    any(str(data.get(key)) == "429" for key in ("code", "status", "statusCode"))
                    or _MOZHI_LIMIT.search(str(data.get("error", ""))[:768])
                ):
                    raise Unavailable(RATE_LIMIT)
            else:
                if not isinstance(data, list) or not data or not isinstance(data[0], list):
                    raise Unavailable("服务返回异常")
                parts = []
                for row in data[0]:
                    if not isinstance(row, list) or not row or not isinstance(row[0], str):
                        raise Unavailable("服务返回异常")
                    parts.append(row[0])
                value = "".join(parts)
            if not isinstance(value, str) or not value.strip():
                raise Unavailable("未返回译文")
            return value.strip()

    def _plan(self, engine: str, failure: Unavailable | None = None) -> dict[str, list[Route]]:
        providers = (GOOGLE, MOZHI, MEMORY) if engine == AUTO else (engine,)
        now = time.monotonic()
        plan: dict[str, list[Route]] = {}
        blocked = []
        with self._lock:
            last = self.last.get(engine)
            for name in providers:
                for url in _ROUTES[name]:
                    route = name, url
                    until = self.cooldown.get(route, 0)
                    if until > now:
                        blocked.append((until, self._reasons[route]))
                    else:
                        plan.setdefault(name, []).append(route)
        if not plan or failure is not None:
            reasons = [reason for _, reason in blocked]
            delays = [until - now for until, _ in blocked]
            if failure is not None:
                reasons.extend(failure.reasons)
                if plan:
                    # The deadline may leave a stalled route without a cooldown.
                    # Don't wait for a different, throttled provider to recover first.
                    delays.append(failure.retry_after or 6.0)
            raise Unavailable.combined(reasons, retry_after=min(delays)) from None
        if last and last in plan.get(last[0], ()):
            plan[last[0]].sort(key=lambda r: r != last)
            if last[0] != MEMORY:
                plan = {last[0]: plan[last[0]], **plan}
        return plan

    def _pause(self, route: Route, reason: str, *, provider: bool = False) -> None:
        limited = reason in LIMITS
        until = time.monotonic() + (60 if limited else 6)
        name, url = route
        with self._lock:
            for endpoint in _ROUTES[name] if provider or limited else (url,):
                key = name, endpoint
                if until > self.cooldown.get(key, 0):
                    self.cooldown[key] = until
                    self._reasons[key] = reason

    def _attempt(
        self,
        routes: list[Route],
        text: str,
        source: str,
        target: str,
        current: Callable[[], bool],
        progress: Callable[[], None],
        automatic: bool,
    ) -> Reply:
        failures = []
        for route in routes:
            name, url = route
            started = time.monotonic()
            try:
                segments = []
                for part in chunks(text, 480 if name == MEMORY else 1500):
                    if not current():
                        raise InterruptedError
                    if segments:
                        progress()
                    value = self.cached(name, url, part, source, target)
                    if not isinstance(value, str) or not value.strip():
                        raise Unavailable("未返回译文")
                    segments.append(value)
                if not current():
                    raise InterruptedError
                return (" " if target == "en" else "").join(segments), route
            except Unavailable as exc:
                reason = str(exc) or "服务暂不可用"
            except requests.Timeout:
                reason = "连接超时"
            except (KeyError, ValueError, TypeError, AttributeError, IndexError):
                reason = "服务返回异常"
            except requests.RequestException:
                reason = "连接失败"
            # A long stall on one Google host should leave time for the other providers.
            slow = automatic and name == GOOGLE and time.monotonic() - started >= 1.5
            failures.append(reason)
            limited = reason in LIMITS
            if current() or limited:
                self._pause(route, reason, provider=slow)
            if slow or limited:
                break
        raise Unavailable.combined(failures)

    def translate(
        self,
        text: str,
        source: str,
        target: str,
        engine: str,
        active: Callable[[], bool] = lambda: True,
        *,
        service: custom.Service | None = None,
    ) -> tuple[str, str]:
        """Try only the selected providers, checking cancellation before each segment."""
        if engine == OCR_ONLY:
            return text, OCR_ONLY
        if engine not in ENGINES:
            raise ValueError("未知引擎")
        if not target:
            target = (
                "en"
                if len(re.findall("[一-鿿]", text)) > len(re.findall("[A-Za-z]", text))
                else "zh-CN"
            )
        if not active():
            raise InterruptedError
        if engine == CUSTOM:
            # A fixed user endpoint never joins the built-in failover chain.
            # Even identical text must not reuse a previous endpoint's reply.
            if service is None:
                raise Unavailable("请先配置自定义翻译器")

            def send(
                name: str, current: Callable[[], bool], _progress: Callable[[], None]
            ) -> Reply:
                value = custom.translate(service, text, source, target, current)
                return value, (name, service.url)

            value, _ = self._custom_transport.first_success(
                (service.kind,), send, active, overlap=False, budget=65.0
            )
            return value, service.kind
        automatic = engine == AUTO
        if automatic or engine == OFFLINE_PACK:
            local = translate_labels(text, source, target)
            if local is not None:
                return local, "本地词条"

        use_local = engine == OFFLINE_PACK or (
            automatic and self._offline is not None and settings.read_flag(settings.OFFLINE_FIRST)
        )
        key = text, source, target, engine, "local-first" if use_local else "online"
        with self._lock:
            if key in self._accepted:
                self._accepted.move_to_end(key)
                return self._accepted[key]
        if use_local:
            pair = language_pair(text, source, target)
            try:
                if self._offline is None:
                    raise Unavailable("请安装中英离线包")
                if pair is None:
                    raise Unavailable("本机仅支持中英互译")
                if pair == "en_zh" and (greeting := offline_greeting(text)):
                    return greeting, "本地词条"
                if pair == "en_zh":
                    value = translate_english(
                        text, lambda payload: self._offline.translate(payload, pair, active)
                    )
                else:
                    value = self._offline.translate(text, pair, active)
            except Unavailable:
                if engine == OFFLINE_PACK:
                    raise
            else:
                if not active():
                    raise InterruptedError
                return self._remember(key, (value, "本机翻译"))
        if not active():
            raise InterruptedError
        plan = self._plan(engine)
        overlap = automatic and GOOGLE in plan and MOZHI in plan and early_fallback_enabled()

        def attempt(name: str, current: Callable[[], bool], progress: Callable[[], None]) -> Reply:
            return self._attempt(plan[name], text, source, target, current, progress, automatic)

        try:
            value, route = self._transport.first_success(
                tuple(plan), attempt, active, overlap=overlap
            )
        except Unavailable as failure:
            # Include providers already cooling down as well as this request's errors.
            self._plan(engine, failure)
            raise
        if not active():
            raise InterruptedError
        with self._lock:
            self.last[engine] = route
        return self._remember(key, (value, route[0]))

    def _remember(self, key: tuple[str, ...], answer: tuple[str, str]) -> tuple[str, str]:
        with self._lock:
            if len(key[0]) <= 3000:
                self._accepted[key] = answer
                if len(self._accepted) > 128:
                    self._accepted.popitem(last=False)
        return answer
