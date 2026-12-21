"""Install one optional, verified HY-MT pack from its publishers."""

import os
import shutil
import threading
import zipfile
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit
from urllib.request import getproxies

import requests

from inkwing.translate.transport import Unavailable

_MODEL_REV = "265b2e615a7dc9b06c435dc878829ad99a512ba2"
_MODEL_REPO = "https://huggingface.co/tencent/HY-MT1.5-1.8B-GGUF"
LICENSE_URL = f"{_MODEL_REPO}/blob/{_MODEL_REV}/License.txt"
MODEL_SIZE = 1_133_080_512
MODEL_SHA = "4383ac0c3c8e476de98ff979c2a3f069f8c4fb385e7860cf2d28da896cc477c7"
_RUNTIME_SHA = "965ac174332a7edc60d9f9d1c6e5cc8243cb623c3c94d95e833a85172628ba06"
_LICENSE_SHA = "d7d9db858500ac9073f4b5decef8e208454357226f535f65079ce4376047569f"
_RUNTIME_URL = "https://github.com/ggml-org/llama.cpp/releases/download/b9058/llama-b9058-bin-win-cpu-x64.zip"
_MODEL_URL = f"{_MODEL_REPO}/resolve/{_MODEL_REV}/HY-MT1.5-1.8B-Q4_K_M.gguf"
_LICENSE_DOWNLOAD = f"{_MODEL_REPO}/resolve/{_MODEL_REV}/License.txt"
_LOCK = threading.Lock()
_MARKER = MODEL_SHA + "\n" + _RUNTIME_SHA + "\n"


def folder() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    if not base.is_absolute():
        raise OSError("Missing local application directory")
    return base / "Inkwing" / "models" / "hy-mt-1.8b-b9058"


def installed(root: Path | None = None) -> bool:
    try:
        root = root if root is not None else folder()
        return (
            (root / "llama-server.exe").is_file()
            and (root / "model.gguf").stat().st_size == MODEL_SIZE
            and (root / "License.txt").is_file()
            and (root / "verified.txt").read_text(encoding="ascii") == _MARKER
        )
    except (OSError, ValueError):
        return False


def _download(
    url: str, path: Path, digest: str, limit: int, client: requests.Session,
    active: Callable[[], bool], report: Callable[[int], None], *, exact: bool = False,
) -> None:
    for _ in range(6):
        if not active():
            raise InterruptedError
        if urlsplit(url).scheme != "https":
            raise Unavailable("本机模型下载地址无效")
        with client.get(
            url, allow_redirects=False, stream=True, timeout=(8, 15), proxies=getproxies()
        ) as reply:
            if 300 <= reply.status_code < 400 and reply.headers.get("Location"):
                url = urljoin(url, reply.headers["Location"])
                continue
            reply.raise_for_status()
            seen = 0
            checksum = sha256()
            with path.open("xb") as output:
                for data in reply.iter_content(1024 * 1024):
                    if not active():
                        raise InterruptedError
                    seen += len(data)
                    if seen > limit:
                        raise Unavailable("本机精译模型校验失败")
                    checksum.update(data)
                    output.write(data)
                    report(seen)
            if (exact and seen != limit) or checksum.hexdigest() != digest:
                raise Unavailable("本机精译模型校验失败")
            return
    raise Unavailable("本机模型下载地址无效")


def _extract(archive: Path, target: Path) -> None:
    """Place only the server, its DLLs and runtime notices in the verified directory."""
    with zipfile.ZipFile(archive) as bundle:
        total = 0
        for item in bundle.infolist():
            name = Path(item.filename).name
            if item.is_dir() or item.filename != name:
                continue
            lower = name.lower()
            if lower not in ("llama-server.exe", "license") and not lower.endswith((".dll", ".txt", ".license")):
                continue
            if lower in ("license.txt", "verified.txt"):
                name = "llama-runtime-" + name
            total += item.file_size
            if total > 100 * 1024 * 1024:
                raise Unavailable("本机精译模型校验失败")
            with bundle.open(item) as src, (target / name).open("xb") as dst:
                shutil.copyfileobj(src, dst)
    if not (target / "llama-server.exe").is_file():
        raise Unavailable("本机精译模型校验失败")


def install(
    progress: Callable[[str, int], None], active: Callable[[], bool], root: Path | None = None
) -> None:
    """Download by explicit user action. Publish the directory only after verification."""
    target = root if root is not None else folder()
    if installed(target):
        return
    if not _LOCK.acquire(blocking=False):
        raise Unavailable("本机精译模型正在下载")
    try:
        if not active():
            raise InterruptedError
        if installed(target):
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            # A previously damaged directory remains available for manual inspection.
            raise Unavailable("本机精译目录不完整，请移除后重新下载")
        with TemporaryDirectory(prefix="hy-install-", dir=target.parent) as name:
            stage = Path(name)
            progress("正在准备本机运行环境…", 0)
            with requests.Session() as session:
                session.trust_env = False
                _download(_RUNTIME_URL, stage / "runtime.zip", _RUNTIME_SHA,
                          32 * 1024 * 1024, session, active, lambda _: None)
                _download(_LICENSE_DOWNLOAD, stage / "License.txt", _LICENSE_SHA,
                          128 * 1024, session, active, lambda _: None)
                last = -1

                def show(size: int) -> None:
                    nonlocal last
                    percent = min(99, size * 100 // MODEL_SIZE)
                    if percent != last:
                        last = percent
                        progress("正在下载本机精译模型…", percent)

                _download(_MODEL_URL, stage / "model.gguf", MODEL_SHA, MODEL_SIZE,
                          session, active, show, exact=True)
            progress("正在校验本机精译模型…", 99)
            _extract(stage / "runtime.zip", stage)
            (stage / "runtime.zip").unlink()
            if not active():
                raise InterruptedError
            (stage / "verified.txt").write_text(_MARKER, encoding="ascii", newline="\n")
            stage.rename(target)
            progress("本机精译已就绪", 100)
    except (OSError, requests.RequestException, zipfile.BadZipFile):
        raise Unavailable("无法下载本机模型，请检查网络和磁盘空间") from None
    finally:
        _LOCK.release()
