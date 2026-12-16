"""Build the optional CPU worker, independently of CrowOverlay and its installer.

Run with a Windows x64 Python 3.12 environment containing the pinned worker
wheels and PyInstaller. Supply en_zh.argosmodel and zh_en.argosmodel locally.
Example: python -B packaging/build_offline.py --models D:/models --output D:/new-build
Only <output>/offline is needed at runtime. No network or installation steps.
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import sysconfig
from importlib import metadata
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "crow_overlay_app/translate/offline_worker.py"
REQUIREMENTS = ROOT / "packaging/requirements-offline.txt"
MODELS = {
    "en_zh": "433e7c4f034d87fbe2353161e05f18646d7999452f801a4e1f0378522b9850ab",
    "zh_en": "62e7af5a3a48b530e47b7b3e5c78c2de79073ecd815750d2bf3ab35b4a67da2d",
}
MEMBERS = (
    "README.md",
    "metadata.json",
    "sentencepiece.model",
    "model/model.bin",
    "model/config.json",
    "model/shared_vocabulary.json",
)


def prepare_models(directory: Path, target: Path) -> None:
    """Read only pinned files. Never use archive-controlled extraction paths."""
    for pair, digest in MODELS.items():
        package = directory / f"{pair}.argosmodel"
        with package.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"SHA-256 mismatch: {package}")
            stream.seek(0)
            with ZipFile(stream) as archive:
                for name in MEMBERS:
                    dest = target / pair / name
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    with (
                        archive.open(f"translate-{pair}-1_9/{name}") as source,
                        dest.open("xb") as out,
                    ):
                        shutil.copyfileobj(source, out)


def prepare_notices(target: Path) -> None:
    target.mkdir()
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", target / "Python.txt")
    shutil.copyfile(REQUIREMENTS, target / REQUIREMENTS.name)
    for name in ("numpy", "PyYAML", "PyInstaller", "packaging"):
        dist = metadata.distribution(name)
        # Keep nested third-party notices too, e.g. NumPy's bundled libraries.
        for entry in dist.files or ():
            if (
                len(entry.parts) > 2
                and entry.parts[0].endswith(".dist-info")
                and entry.parts[1] == "licenses"
            ):
                filename = f"{name}-{dist.version}-" + "-".join(entry.parts[2:])
                shutil.copyfile(entry.locate(), target / filename)

    # These two Windows wheels include license identifiers but omit the texts.
    # Use the identical standard MIT terms from PyYAML and Apache 2.0 from packaging.
    mit = next(target.glob("PyYAML-*-LICENSE")).read_text(encoding="utf-8")
    terms = mit[mit.index("Permission is hereby granted") :]
    (target / "CTranslate2-LICENSE.txt").write_text(
        "MIT License\n\nCopyright (c) 2018-     SYSTRAN.\n"
        "Copyright (c) 2019-     The OpenNMT Authors.\n\n" + terms,
        encoding="utf-8",
    )
    shutil.copyfile(
        next(target.glob("packaging-*-LICENSE.APACHE")), target / "SentencePiece-LICENSE.txt"
    )
    (target / "SOURCES.txt").write_text(
        "OPUS-MT, Jörg Tiedemann and Santhosh Thottingal (2020).\n"
        "English to Chinese and Chinese to English, Argos Translate 1.9 packages.\n"
        "CC BY 4.0 https://creativecommons.org/licenses/by/4.0/\n"
        "https://github.com/Helsinki-NLP/OPUS-MT-train\n"
        "https://community.libretranslate.com/t/model-licenses-for-argos-translate/2442\n"
        "The model files are unchanged. Unused Stanza components are omitted.\n"
        "Original notices are in models/<pair>/README.md.\n"
        + "".join(
            f"https://argos-net.com/v1/translate-{pair}-1_9.argosmodel  SHA256 {digest}\n"
            for pair, digest in MODELS.items()
        )
        + "\nCTranslate2 https://github.com/OpenNMT/CTranslate2/blob/v4.9.3/LICENSE\n"
        "SentencePiece https://github.com/google/sentencepiece/blob/v0.2.3/LICENSE\n"
        "Intel OpenMP runtime (libiomp5md.dll) from the CTranslate2 Windows wheel.\n"
        "Microsoft Visual C++ and OpenMP runtime DLLs from the Python and extension builds.\n",
        encoding="utf-8",
    )


def freeze(work: Path) -> Path:
    """Explicitly carry DLLs loaded at runtime by the Windows wheels."""
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "PyInstaller",
        "--onedir",
        "--console",
        "--noupx",
        "--name",
        "CrowOffline",
        "--log-level",
        "WARN",
        "--icon",
        str(ROOT / "packaging/crow.ico"),
        "--specpath",
        str(work),
        "--workpath",
        str(work / "analysis"),
        "--distpath",
        str(work / "dist"),
    ]
    for skip in (
        "tkinter",
        "_tkinter",
        "PIL",
        "torch",
        "tensorflow",
        "transformers",
        "ctranslate2.converters",
        "ctranslate2.specs",
    ):
        cmd.extend(("--exclude-module", skip))
    ct = metadata.distribution("ctranslate2").locate_file("ctranslate2")
    sp = metadata.distribution("sentencepiece").locate_file("sentencepiece.libs")
    for filename in ("ctranslate2.dll", "libiomp5md.dll"):
        cmd.extend(("--add-binary", f"{ct / filename};ctranslate2"))
    cmd.extend(("--add-binary", f"{sp / '*.dll'};sentencepiece.libs"))
    env = dict(
        os.environ,
        TEMP=str(work),
        TMP=str(work),
        TMPDIR=str(work),
        PYINSTALLER_CONFIG_DIR=str(work / "cache"),
        PYTHONDONTWRITEBYTECODE="1",
    )
    subprocess.run([*cmd, str(SOURCE)], env=env, cwd=work, check=True)
    bundle = work / "dist/CrowOffline"
    if not (bundle / "CrowOffline.exe").is_file() or not (bundle / "_internal").is_dir():
        raise RuntimeError("Incomplete worker bundle")
    return bundle


def deduplicate(runtime: Path) -> None:
    """Keep both loader paths without storing identical native libraries twice."""
    for folder in ("ctranslate2", "numpy.libs", "sentencepiece.libs"):
        for other in (runtime / folder).glob("*.dll"):
            first = runtime / other.name
            if not first.is_file() or first.stat().st_size != other.stat().st_size:
                continue
            with first.open("rb") as a, other.open("rb") as b:
                if (
                    hashlib.file_digest(a, "sha256").digest()
                    != hashlib.file_digest(b, "sha256").digest()
                ):
                    continue
            temporary = other.with_suffix(".link")
            try:
                temporary.hardlink_to(first)
            except OSError:
                continue
            temporary.replace(other)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or sysconfig.get_platform() != "win-amd64":
        parser.error("Use Python 3.12 for Windows x64")
    if not args.models.is_dir() or args.output.exists() or args.output.is_symlink():
        parser.error("Supply an existing model directory and a new output directory")
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            name, version = line.split()[0].split("==")
            if metadata.version(name) != version:
                parser.error(f"Expected {name}=={version}")

    output = args.output.resolve()
    output.mkdir(parents=True)
    work = output / "build"
    work.mkdir()
    prepare_models(args.models, work / "models")
    prepare_notices(work / "notices")
    bundle = freeze(work)
    dest = output / "offline"
    for origin, final in (
        (work / "models", bundle / "models"),
        (work / "notices", bundle / "notices"),
        (bundle, dest),
    ):
        if not origin.resolve(strict=True).is_relative_to(
            output
        ) or not final.resolve().is_relative_to(output):
            raise ValueError("Unexpected output path")
        origin.rename(final)
    deduplicate(dest / "_internal")
    print(dest / "CrowOffline.exe")


if __name__ == "__main__":
    main()
