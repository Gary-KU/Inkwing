"""Fetch Inkwing releases on a worker. Only a verified installer leaves staging."""

import hashlib
import json
import re
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from time import monotonic
from urllib.parse import urlsplit

import requests

_REPO = "Gary-KU/Inkwing"
_API = f"https://api.github.com/repos/{_REPO}/releases/latest"
_RELEASES = f"https://github.com/{_REPO}/releases"
LATEST_PAGE = f"{_RELEASES}/latest"
MANIFEST_NAME = "Inkwing-update.json"
_MANIFEST = f"{LATEST_PAGE}/download/{MANIFEST_NAME}"
_REDIRECTS = {301, 302, 303, 307, 308}
_CDN = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
_MAX_METADATA = 1024 * 1024
_MAX_INSTALLER = 256 * 1024 * 1024
_NUMBER = r"(?:0|[1-9][0-9]{0,5})"
_VERSION = re.compile(rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}")


class UpdateError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def version_key(value: str) -> tuple[int, ...]:
    if not isinstance(value, str) or not _VERSION.fullmatch(value):
        raise UpdateError("invalid")
    return tuple(map(int, value.split(".")))


def _filename(version: str) -> str:
    return f"Inkwing-Setup-{version}-x64.exe"


@dataclass(frozen=True)
class Release:
    version: str
    notes: str
    size: int
    sha256: str

    def __post_init__(self) -> None:
        version_key(self.version)
        if type(self.size) is not int or not 0 < self.size <= _MAX_INSTALLER:
            raise UpdateError("invalid")
        if not isinstance(self.sha256, str) or not re.fullmatch("[0-9a-f]{64}", self.sha256):
            raise UpdateError("invalid")

    @property
    def filename(self) -> str:
        return _filename(self.version)

    @property
    def url(self) -> str:
        return f"{_RELEASES}/download/v{self.version}/{self.filename}"

    @property
    def page(self) -> str:
        return f"{_RELEASES}/tag/v{self.version}"


def _parse(data: bytes, current: str, expected: str | None = None) -> Release | None:
    try:
        obj = json.loads(data.decode("utf-8"))
        if obj["draft"] is not False or obj["prerelease"] is not False:
            raise UpdateError("invalid")
        tag = obj["tag_name"]
        if not isinstance(tag, str) or not tag.startswith("v"):
            raise UpdateError("invalid")
        version = tag[1:]
        if expected is not None and version != expected:
            raise UpdateError("invalid")
        newer = version_key(version) > version_key(current)
        if not newer and expected is None:
            return None
        notes = obj.get("body")
        if notes is not None:
            if not isinstance(notes, str):
                raise UpdateError("invalid")
            notes.encode("utf-8")  # Reject lone surrogates before text reaches Tk.
        if not isinstance(obj["assets"], list):
            raise UpdateError("invalid")
        (asset,) = (a for a in obj["assets"] if a["name"] == _filename(version))
        digest = asset["digest"]
        if not isinstance(digest, str) or not digest.startswith("sha256:"):
            raise UpdateError("invalid")
        release = Release(version, (notes or "").strip(), asset["size"], digest[7:])
        if (
            asset["state"] != "uploaded"
            or asset["browser_download_url"] != release.url
            or obj["html_url"] != release.page
        ):
            raise UpdateError("invalid")
        return release if newer else None
    except (KeyError, TypeError, ValueError, RecursionError):
        raise UpdateError("invalid") from None


def _proxy(url: str) -> dict[str, str]:
    proxy = requests.utils.select_proxy(url, requests.utils.get_environ_proxies(url))
    if not proxy:
        return {}
    parsed = urlsplit(proxy)
    if (
        parsed.scheme not in ("https", "http")
        or parsed.username is not None
        or not parsed.hostname
    ):
        raise UpdateError("network")
    return {"https": proxy}


def _cdn_redirect(location: str) -> str:
    parsed = urlsplit(location)
    if (
        parsed.scheme != "https"
        or parsed.netloc not in _CDN
        or parsed.fragment
        or "\\" in location
        or re.search(r"[\x00-\x20\x7f]", location)
    ):
        raise UpdateError("invalid")
    return location


def _guard(cancel: Event, deadline: float) -> float:
    if cancel.is_set():
        raise UpdateError("cancelled")
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise UpdateError("timeout")
    return remaining


def _manifest_version(location: str) -> str:
    prefix = f"{_RELEASES}/download/v"
    suffix = f"/{MANIFEST_NAME}"
    if not location.startswith(prefix) or not location.endswith(suffix):
        raise UpdateError("invalid")
    version = location[len(prefix) : -len(suffix)]
    version_key(version)
    return version


@contextmanager
def _open(
    url: str, cancel: Event, deadline: float
) -> Iterator[tuple[requests.Response, str | None]]:
    # Never inherit session credentials, cookies, CA overrides or implicit redirects.
    api, manifest = url == _API, url == _MANIFEST
    headers = {
        "User-Agent": "Inkwing-Updater",
        "Accept-Encoding": "identity",
        "Accept": "application/vnd.github+json" if api else "application/octet-stream",
    }
    expected = None
    try:
        with closing(requests.adapters.HTTPAdapter()) as adapter:
            for hop in range(3):
                remaining = _guard(cancel, deadline)
                request = requests.Request("GET", url, headers=headers).prepare()
                timeout = (min(4, remaining / 2), min(8, remaining / 2))
                with adapter.send(
                    request, stream=True, verify=True, timeout=timeout, proxies=_proxy(url)
                ) as response:
                    _guard(cancel, deadline)
                    status = response.status_code
                    if status == 429 or (
                        status == 403
                        and (
                            response.headers.get("X-RateLimit-Remaining") == "0"
                            or "Retry-After" in response.headers
                        )
                    ):
                        raise UpdateError("rate")
                    if status in _REDIRECTS:
                        location = response.headers.get("Location", "")
                        if manifest and hop == 0:
                            expected = _manifest_version(location)
                            url = location
                        elif (manifest and hop == 1) or (not manifest and not api and hop == 0):
                            url = _cdn_redirect(location)
                        else:
                            raise UpdateError("invalid")
                        continue
                    if status != 200:
                        raise UpdateError(
                            "network" if status >= 500 or status == 403 else "invalid"
                        )
                    # latest/download -> versioned asset -> official CDN is mandatory for the fallback.
                    if manifest and hop != 2:
                        raise UpdateError("invalid")
                    yield response, expected
                    return
    except (requests.RequestException, OSError) as exc:
        _guard(cancel, deadline)
        code = "timeout" if isinstance(exc, (requests.Timeout, TimeoutError)) else "network"
        raise UpdateError(code) from None
    except ValueError:
        raise UpdateError("invalid") from None


def _chunks(
    response: requests.Response,
    limit: int,
    cancel: Event,
    deadline: float,
    *,
    metadata: bool = False,
) -> Iterator[bytes]:
    mismatch = "invalid" if metadata else "integrity"
    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
        raise UpdateError(mismatch)
    length = response.headers.get("Content-Length")
    if length is not None:
        if not re.fullmatch(r"[0-9]{1,10}", length):
            raise UpdateError(mismatch)
        if int(length) > limit or (not metadata and int(length) != limit):
            raise UpdateError(mismatch)
    received = 0
    for chunk in response.iter_content(64 * 1024):
        _guard(cancel, deadline)
        received += len(chunk)
        if received > limit:
            raise UpdateError(mismatch)
        yield chunk
    _guard(cancel, deadline)


def _latest(url: str, current: str, cancel: Event, deadline: float) -> Release | None:
    with _open(url, cancel, deadline) as (response, expected):
        data = b"".join(_chunks(response, _MAX_METADATA, cancel, deadline, metadata=True))
    return _parse(data, current, expected)


def check(current: str, cancel: Event) -> Release | None:
    """Use the official release asset only when the GitHub API is unavailable."""
    start = monotonic()
    try:
        return _latest(_API, current, cancel, start + 10)
    except UpdateError as primary:
        if primary.code not in {"rate", "timeout", "network"}:
            raise
        try:
            return _latest(_MANIFEST, current, cancel, start + 20)
        except UpdateError as fallback:
            if fallback.code == "cancelled":
                raise
        raise  # Preserve the API error if the optional manifest is unavailable.


def download(
    release: Release, directory: Path, cancel: Event, progress: Callable[[int], None]
) -> Path:
    """Use a fresh private directory. Report cumulative bytes, never launch the file."""
    target = directory / release.filename
    part = target.with_suffix(".part")
    deadline = monotonic() + 300
    _guard(cancel, deadline)
    digest = hashlib.sha256()
    total = 0
    created = False
    try:
        if target.exists():
            raise UpdateError("disk")
        with part.open("xb") as file:
            created = True
            with _open(release.url, cancel, deadline) as (response, _):
                for chunk in _chunks(response, release.size, cancel, deadline):
                    try:
                        file.write(chunk)
                    except OSError:
                        raise UpdateError("disk") from None
                    digest.update(chunk)
                    total += len(chunk)
                    progress(total)
                    _guard(cancel, deadline)
        if total != release.size or digest.hexdigest() != release.sha256:
            raise UpdateError("integrity")
        _guard(cancel, deadline)
        part.rename(target)
        created = False
        return target
    except OSError:
        raise UpdateError("disk") from None
    finally:
        if created:
            try:
                part.unlink(missing_ok=True)
            except OSError:
                raise UpdateError("disk") from None
