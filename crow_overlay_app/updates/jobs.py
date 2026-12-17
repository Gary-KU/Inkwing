"""Background release jobs. Workers hold only plain state and never reference Tk."""

import hashlib
import os
import tempfile
from pathlib import Path
from threading import Event, Lock, Thread
from time import time

from crow_overlay_app import __version__
from crow_overlay_app.config import settings
from crow_overlay_app.platform import win32
from crow_overlay_app.translate import engine
from crow_overlay_app.updates import release

DAY = 86400
_CHECKING = r"Local\InkwingDailyCheck"


def enabled() -> bool:
    return settings.read_flag(settings.AUTO_UPDATES)


def online() -> bool:
    return engine.load_engine() not in (engine.OFFLINE_PACK, engine.OCR_ONLY, engine.CUSTOM)


def available() -> str:
    """A persisted badge is a hint only, never a source of URLs or digests."""
    version = settings.read_text(settings.AVAILABLE_UPDATE)
    try:
        return (
            version if release.version_key(version) > release.version_key(__version__) else ""
        )
    except release.UpdateError:
        return ""


def reserve_check() -> int:
    """Return seconds until due or zero to check. Share the daily slot across both apps."""
    handle, existing = win32.create_event(_CHECKING)
    if not handle:
        return DAY
    try:
        if existing:
            return 60
        if not enabled() or not online():
            return DAY
        now = int(time())
        try:
            last = int(settings.read_text(settings.LAST_UPDATE))
        except ValueError:
            last = 0
        if 0 <= now - last < DAY:
            return DAY - (now - last)
        settings.write_text(settings.LAST_UPDATE, str(now))
        return 0
    except OSError:
        return DAY
    finally:
        win32.close_handle(handle)


class Job:
    """One cancellable operation. Only the owner can hand off an installer to Windows."""

    def __init__(self, item: release.Release | None = None):
        self.item = item
        self.stop = Event()
        self._guard = Lock()
        self.done = Event()
        self.progress = 0
        self.error = "invalid"
        self.path = None
        self._file = None
        self._directory = None

    def start(self) -> None:
        Thread(target=self.run, daemon=True, name="inkwing-update").start()

    def run(self) -> None:
        try:
            if self.item is None:
                self.item = release.check(__version__, self.stop)
            else:
                self._stage(self.item)
            self.error = ""
        except release.UpdateError as exc:
            self.error = exc.code
        except OSError:
            self.error = "disk"
        except (ValueError, TypeError, RuntimeError):
            self.error = "invalid"
        finally:
            with self._guard:
                if self.stop.is_set() or self.error:
                    self._discard()
                self.done.set()

    def _progress(self, value: int) -> None:
        self.progress = value

    def _stage(self, item: release.Release) -> None:
        self._directory = tempfile.TemporaryDirectory(
            prefix="Inkwing-", ignore_cleanup_errors=True, delete=False
        )
        folder = Path(self._directory.name)
        path = release.download(item, folder, self.stop, self._progress)
        # Keep Windows' Internet zone warning, including when launched outside a browser.
        with open(f"{path}:Zone.Identifier", "w", encoding="ascii") as mark:
            mark.write(f"[ZoneTransfer]\nZoneId=3\nHostUrl={item.url}\n")
        self._file = win32.lock_installer(str(path))
        if hashlib.file_digest(self._file, "sha256").hexdigest() != item.sha256:
            raise release.UpdateError("integrity")
        self.path = path

    def launch(self) -> None:
        """Called only from the explicit install button after the download completed."""
        if not self.done.is_set() or self.stop.is_set() or self.error or self.path is None:
            raise release.UpdateError("invalid")
        os.startfile(str(self.path))
        self._file.close()
        self._file = None
        self.path = None
        # The interactive installer owns its temporary executable from here on.
        self._directory = None

    def cancel(self) -> None:
        self.stop.set()
        with self._guard:
            if self.done.is_set():
                self._discard()

    def _discard(self) -> None:
        if self._file:
            self._file.close()
            self._file = None
        if self._directory:
            self._directory.cleanup()
            self._directory = None
        self.path = None
