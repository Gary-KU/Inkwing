"""Install the overlay for the current Windows user. Run with Python 3.12 x64."""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import tkinter
import urllib.request
from pathlib import Path

from inkwing.paths import TEMP_SUBDIR

src = Path(__file__).resolve().parent
local = Path(os.environ["LOCALAPPDATA"])
base = local / "Programs" / "Crow Translate"
bin_dir = base / "bin"
env = base / "overlay-env" / "Scripts"
models = {
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "chi_sim": "a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730",
}
archive = "stable/crow-translate/4.1.0/crow-translate-4.1.0-windows-cl-msvc2022-x86_64.7z"
checksum = "2e169e9918db67873a794d80563721e21d2c531ce0f90a6cff3a8c784ed1a571"


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(urls, file, expected):
    for url in urls:
        print("Downloading", url, flush=True)
        try:
            with urllib.request.urlopen(url, timeout=45) as response, file.open("wb") as out:
                shutil.copyfileobj(response, out)
            if digest(file) == expected:
                return file
            print("Checksum mismatch")
        except OSError as exc:
            print(exc)
    raise RuntimeError("All downloads failed: " + file.name)


def run(*args):
    subprocess.run(args, check=True, cwd=src)


def install(tmp):
    os.environ["TEMP"] = os.environ["TMP"] = str(tmp)
    if not (bin_dir / "tesseract54.dll").exists():
        if base.exists():
            raise RuntimeError("Existing Crow folder is incomplete: " + str(base))
        package = download(
            [
                host + archive
                for host in (
                    "https://download.kde.org/",
                    "https://mirrors.ustc.edu.cn/kde/",
                    "https://mirrors.xtom.jp/kde/",
                )
            ],
            tmp / "crow.7z",
            checksum,
        )
        stage = tmp / "Crow"
        stage.mkdir()
        run(Path(os.environ["SystemRoot"]) / "System32" / "tar.exe", "-xf", package, "-C", stage)
        if not (stage / "bin" / "tesseract54.dll").is_file():
            raise RuntimeError("Unexpected archive layout")
        base.parent.mkdir(exist_ok=True)
        stage.rename(base)
    data = bin_dir / "tessdata"
    data.mkdir(exist_ok=True)
    for lang, sha in models.items():
        name = lang + ".traineddata"
        if not (data / name).exists():
            download(
                [
                    host + name
                    for host in (
                        "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/",
                        "https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main/",
                    )
                ],
                tmp / name,
                sha,
            ).rename(data / name)
    if not (env / "python.exe").exists():
        run(sys.executable, "-B", "-m", "venv", env.parent)
    run(
        env / "python.exe",
        "-B",
        "-m",
        "pip",
        "install",
        "--no-cache-dir",
        "--only-binary=:all:",
        "-r",
        src / "requirements.txt",
    )
    shutil.copytree(
        src / "inkwing",
        bin_dir / "inkwing",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    (bin_dir / "tests").mkdir(exist_ok=True)
    for name in ("__init__.py", "smoke.py"):
        shutil.copyfile(src / "tests" / name, bin_dir / "tests" / name)
    (bin_dir / "packaging").mkdir(exist_ok=True)
    shutil.copytree(
        src / "packaging" / "glossaries",
        bin_dir / "packaging" / "glossaries",
        dirs_exist_ok=True,
    )
    shutil.copyfile(src / "packaging" / "crow.ico", bin_dir / "packaging" / "crow.ico")
    shutil.copytree(
        src / "packaging" / "companions",
        bin_dir / "packaging" / "companions",
        dirs_exist_ok=True,
    )
    for name in ("crow_code.pyw", "crow_overlay.pyw"):
        shutil.copyfile(src / name, bin_dir / name)
    launcher = (
        Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Crow Overlay.cmd"
    )
    launcher.write_text(
        '@echo off\nstart "" "%LOCALAPPDATA%\\Programs\\Crow Translate\\overlay-env\\Scripts\\pythonw.exe" -B "%LOCALAPPDATA%\\Programs\\Crow Translate\\bin\\crow_overlay.pyw"\n',
        encoding="ascii",
    )
    os.startfile(launcher)
    print("Ready. Press Alt+X or Alt+Shift+X.")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32 or not hasattr(tkinter, "Tk"):
        sys.exit("Python 3.12 x64 with Tk is required.")
    if "--check" in sys.argv:
        for lang, sha in models.items():
            if digest(bin_dir / "tessdata" / (lang + ".traineddata")) != sha:
                sys.exit("Check the model for " + lang)
        python = env / "python.exe"
        run(
            python if python.exists() else sys.executable,
            "-B",
            src / "crow_overlay.pyw",
            "--verify",
            "--offline",
        )
    else:
        work = local / TEMP_SUBDIR
        work.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=work, prefix="crow-install-") as tmp:
            install(Path(tmp))
