"""A fresh interpreter must be able to inspect the app without launching it."""

import importlib
import pkgutil
import subprocess
import sys
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch


def check_imports() -> None:
    import ctypes
    import tkinter as tk
    import winreg

    import crow_overlay_app as package
    import requests
    from PIL import ImageFont, ImageTk

    # Standard library and dependency bootstrap is outside the app contract.
    del ImageTk, ImageFont
    with ExitStack() as stack:
        for owner, method in (
            (tk, "Tk"),
            (tk, "Toplevel"),
            (ctypes, "WinDLL"),
            (ctypes, "CDLL"),
            (threading.Thread, "start"),
            (subprocess, "Popen"),
            (winreg, "OpenKey"),
            (winreg, "CreateKey"),
            (requests.Session, "request"),
        ):
            stack.enter_context(patch.object(owner, method, side_effect=AssertionError(method)))
        modules = list(pkgutil.walk_packages(package.__path__, package.__name__ + "."))
        for module in modules:
            importlib.import_module(module.name)
        importlib.import_module("tests.smoke")
        importlib.import_module("install")
        assert tk._default_root is None
        print(f"{len(modules)} modules + installer and smoke entry imported safely")


class StartupTests(unittest.TestCase):
    def test_import_is_inert(self) -> None:
        process = subprocess.run(
            [sys.executable, "-B", "-m", "tests.test_startup"],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(process.returncode, 0, process.stderr.decode(errors="replace"))


if __name__ == "__main__":
    check_imports()
