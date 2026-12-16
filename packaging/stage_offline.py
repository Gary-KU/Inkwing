"""Stage an audited worker before compiling offline.iss with Inno Setup 6.7.

Start with the offline directory produced by build_offline.py. Pass --notices
pointing to the main app's notices directory and --intel pointing to
https://api.nuget.org/v3-flatcontainer/intelopenmp.redist.win/2025.3.0.640/intelopenmp.redist.win.2025.3.0.640.nupkg
This step only reads local files. Run in the same CPython 3.12 / PyInstaller
environment used to build the worker. Use a fresh --stage directory.
"""

import argparse
import hashlib
import marshal
import shutil
from pathlib import Path
from zipfile import ZipFile

from build_offline import MEMBERS, SOURCE
from PyInstaller.archive.readers import CArchiveReader

# Individual files from the Argos archives pinned by build_offline.py.
WEIGHTS = {
    "en_zh": "1a039114d9456b6528fabb65b455b6f156319634a0f984b1f6018f7737d67598",
    "zh_en": "edd8c8a6863d36959613ff291074627a1635fab2f51b872ef437e924d238921a",
}
INTEL = "a4212c4aec3e528864d56d8b0c87103cd5c21a888d1985124909a1f85624a449"


def digest(file: Path) -> str:
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def copy(file: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with file.open("rb") as source, dest.open("xb") as target:
        shutil.copyfileobj(source, target)


def stage(source: Path, target: Path, notices: Path, intel: Path) -> None:
    """Omit wheel installer records, including local paths in direct_url.json."""
    source = source.resolve(strict=True)
    if target.resolve().is_relative_to(source):
        raise ValueError("The staging directory must be outside the worker")
    target.mkdir(parents=True)
    for path in source.rglob("*"):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"Unexpected link: {path}")
        if not path.is_file():
            continue
        rel = path.relative_to(source)
        if rel.parts[0] == "_internal":
            if path.suffix.lower() in (".dll", ".pyd") or path.name == "base_library.zip":
                copy(path, target / rel)
            elif rel.parts[1:] == ("numpy-2.4.6.dist-info", "METADATA"):
                copy(path, target / rel)
        elif rel.parts[0] == "notices" and len(rel.parts) == 2:
            if (
                "LICENSE" in path.name
                or "COPYING" in path.name
                or path.name in {"Python.txt", "SOURCES.txt", "requirements-offline.txt"}
            ):
                copy(path, target / rel)

    worker = source / "CrowOffline.exe"
    code = marshal.loads(CArchiveReader(str(worker)).extract("offline_worker"))
    if code != compile(SOURCE.read_bytes(), code.co_filename, "exec"):
        raise ValueError("Rebuild CrowOffline.exe from the current offline_worker.py")
    copy(worker, target / worker.name)

    for pair, expected in WEIGHTS.items():
        for name in MEMBERS:
            rel = Path("models") / pair / name
            copy(source / rel, target / rel)
        if digest(target / "models" / pair / "model/model.bin") != expected:
            raise ValueError(f"Unexpected {pair} model weights")

    docs = target / "notices"
    copy(notices / "ocr/OpenSSL.txt", docs / "OpenSSL.txt")
    copy(
        notices / "python/charset_normalizer-3.5.3-LICENSE.txt",
        docs / "charset_normalizer-3.5.3-LICENSE.txt",
    )
    if digest(intel) != INTEL:
        raise ValueError("Unexpected Intel OpenMP archive")
    with ZipFile(intel) as package:
        native = package.read("runtimes/win-x64/native/libiomp5md.dll")
        for folder in (target / "_internal", target / "_internal/ctranslate2"):
            if (folder / "libiomp5md.dll").read_bytes() != native:
                raise ValueError("Intel OpenMP notices do not match this runtime")
        (docs / "Intel-OpenMP-LICENSE.txt").write_bytes(package.read("license.txt"))
        (docs / "Intel-OpenMP-third-party-programs.txt").write_bytes(
            package.read("share/doc/compiler/licensing/openmp/third-party-programs.txt")
        )

    for name in (
        "Python.txt",
        "SOURCES.txt",
        "CTranslate2-LICENSE.txt",
        "SentencePiece-LICENSE.txt",
    ):
        if not (docs / name).is_file():
            raise ValueError(f"Missing notice: {name}")
    files = sorted(p for p in target.rglob("*") if p.is_file())
    manifest = "".join(f"{digest(p)}  {p.relative_to(target).as_posix()}\n" for p in files)
    (docs / "SHA256SUMS.txt").write_text(manifest, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("offline", "stage", "notices", "intel"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    stage(args.offline, args.stage, args.notices, args.intel)
