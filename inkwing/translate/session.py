"""Main-thread state for one selection and all its translation attempts."""

from dataclasses import dataclass, field

from PIL import Image

from inkwing.translate.engine import AUTO, OCR_ONLY, display_name

Rect = tuple[int, int, int, int]


@dataclass(slots=True)
class TranslationSession:
    """Own request identity, presentation state and bounded in-memory history."""

    engine: str
    view_mode: str
    epoch: int = 0
    phase: str = "idle"
    direction: int = 0
    capture_ticket: int | None = None
    region: Rect | None = None
    cached: tuple | None = None
    last: Image.Image | None = None
    layers: tuple | None = None
    original: str = ""
    answer: str = ""
    live: bool = False
    first_result_seen: bool = False
    paused: bool = False
    show: bool = True
    busy: bool = False
    compact: bool = False
    peeking: bool = False
    ocr_card: bool = False
    refining: bool = False
    refined: bool = False
    source_moved: bool = False
    result_ready: bool = False
    locked: bool = False
    pinned: tuple[int, int] | None = None
    started: float = 0
    elapsed: float = 0
    history: list[tuple[str, str]] = field(default_factory=list)
    hint: str = ""
    providers: tuple[str, ...] = ()

    @property
    def showing_ocr(self) -> bool:
        return self.engine == OCR_ONLY and not self.refined

    @property
    def automatic_sources(self) -> tuple[str, ...]:
        """Identify the current automatic result, independently of the configured engine."""
        if self.phase != "run" or self.engine != AUTO or not self.answer:
            return ()
        return tuple(display_name(provider) for provider in self.providers)

    def remember(self) -> None:
        if not self.answer:
            return
        item = (self.original, self.answer)
        if item in self.history:
            self.history.remove(item)
        self.history.insert(0, item)
        del self.history[20:]

    def advance(self) -> int:
        self.epoch += 1
        self.busy = False
        return self.epoch

    def accepts(self, task_id: int) -> bool:
        return self.region is not None and self.epoch == task_id
