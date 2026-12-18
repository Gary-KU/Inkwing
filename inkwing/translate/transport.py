"""Bounded provider attempts. Wait only while a translation is in flight."""

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from queue import Empty, Queue
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic

import requests

type Route = tuple[str, str]
type Reply = tuple[str, Route]
type Attempt = Callable[[str, Callable[[], bool], Callable[[], None]], Reply]

HEDGE_SECONDS = 0.55
BATCH_SECONDS = 6.5
CANCEL_CHECK_SECONDS = 0.06
RATE_LIMIT = "服务限流"
QUOTA = "额度已用完"
LIMITS = (RATE_LIMIT, QUOTA)


class Unavailable(Exception):
    """An error safe to show, without request URLs, page contents or server bodies."""

    def __init__(self, reason: str = "", *, retry_after: float | None = None):
        super().__init__(reason)
        self.retry_after = retry_after
        self.reasons = (reason,) if reason else ()

    @classmethod
    def combined(cls, reasons: Sequence[str], *, retry_after: float | None = None) -> "Unavailable":
        """Summarize known causes without trading a rate limit for a generic outage."""
        causes = tuple(dict.fromkeys(reason for reason in reasons if reason))
        labels = []
        if RATE_LIMIT in causes:
            labels.append("部分服务限流" if len(causes) > 1 else RATE_LIMIT)
        if QUOTA in causes:
            labels.append(QUOTA)
        # Keep the HUD short. A confirmed timeout is more specific than an HTTP error.
        other = [reason for reason in causes if reason not in LIMITS]
        if other:
            labels.append("连接超时" if "连接超时" in other else other[-1])
        error = cls(" · ".join(labels) or "服务暂不可用", retry_after=retry_after)
        error.reasons = causes
        return error


class Transport:
    """Reuse warm HTTPS connections while keeping each Session exclusive to one call."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._idle: dict[str, list[requests.Session]] = {}
        self._slots = BoundedSemaphore(4)

    @contextmanager
    def session(self, url: str) -> Iterator[requests.Session]:
        """Prefer the most recently used socket, independent of the worker thread."""
        with self._lock:
            pool = self._idle.setdefault(url, [])
            client = pool.pop() if pool else requests.Session()
        try:
            yield client
        finally:
            with self._lock:
                pool.append(client)

    def first_success(
        self,
        providers: Sequence[str],
        attempt: Attempt,
        active: Callable[[], bool],
        *,
        overlap: bool,
        budget: float = BATCH_SECONDS,
    ) -> Reply:
        """Optionally overlap the first two providers. Any later fallback waits for both."""
        complete: Queue[Reply | Exception | None] = Queue()
        end = Event()
        start = monotonic()
        deadline = start + budget
        pending = 0
        index = 0
        failures = []

        def current() -> bool:
            return not end.is_set() and active() and monotonic() < deadline

        def progress() -> None:
            # Allow another request window only after a valid, non-final chunk.
            complete.put(None)

        def perform(name: str) -> None:
            try:
                if not current():
                    raise InterruptedError
                result = attempt(name, current, progress)
            except Exception as exc:
                result = exc
            finally:
                self._slots.release()
            complete.put(result)

        try:
            while index < len(providers) or pending:
                if not active():
                    raise InterruptedError
                now = monotonic()
                remaining = deadline - now
                if remaining <= 0:
                    raise Unavailable.combined((*failures, "连接超时"))
                # A queued reply must win over a timer expiring on this tick.
                can_overlap = overlap and index == 1 and index < len(providers)
                until_backup = start + HEDGE_SECONDS - now
                if (not pending or (can_overlap and until_backup <= 0)) and complete.empty():
                    if not self._slots.acquire(blocking=False):
                        # Cancelled HTTPS requests can still be unwinding. Never queue
                        # another request behind them without checking its ticket again.
                        if not pending:
                            end.wait(min(remaining, CANCEL_CHECK_SECONDS))
                            continue
                    else:
                        try:
                            Thread(
                                target=perform,
                                args=(providers[index],),
                                daemon=True,
                                name="crow-translate-http",
                            ).start()
                        except RuntimeError:
                            self._slots.release()
                            raise Unavailable.combined((*failures, "翻译服务繁忙")) from None
                        index += 1
                        pending += 1
                        continue
                delay = min(remaining, CANCEL_CHECK_SECONDS)
                if can_overlap and until_backup > 0:
                    delay = min(delay, until_backup)
                try:
                    result = complete.get(timeout=delay)
                except Empty:
                    continue
                if not active():
                    raise InterruptedError
                if isinstance(result, Unavailable):
                    failures.extend(result.reasons)
                if monotonic() >= deadline:
                    raise Unavailable.combined((*failures, "连接超时"))
                if result is None:
                    deadline = monotonic() + budget
                    continue
                pending -= 1
                if isinstance(result, Unavailable):
                    continue
                if isinstance(result, InterruptedError):
                    raise Unavailable.combined((*failures, "连接超时"))
                elif isinstance(result, Exception):
                    raise result
                else:
                    return result
        finally:
            end.set()
        raise Unavailable.combined(failures)
