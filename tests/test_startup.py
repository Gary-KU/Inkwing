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
            check=False,
            timeout=15,
        )
        self.assertEqual(process.returncode, 0, process.stderr.decode(errors="replace"))


class SignInTests(unittest.TestCase):
    """Exercise only an in-memory winreg mock, never the user's actual startup list."""

    def setUp(self):
        from crow_overlay_app.platform import startup

        self.startup = startup
        self.reg = self.enterContext(patch.object(startup, "winreg"))
        self.reg.KEY_QUERY_VALUE, self.reg.KEY_SET_VALUE = 1, 2
        self.reg.REG_SZ = 1
        self.reg.QueryValueEx.side_effect = FileNotFoundError
        self.enterContext(patch.object(sys, "frozen", True, create=True))
        self.enterContext(patch.object(sys, "executable", r"C:\工具 应用\CrowOverlay.exe"))
        self.enterContext(
            patch.object(sys, "argv", ["app", "--code", "--capture", "--lang=en"])
        )
        self.files = self.enterContext(patch.object(Path, "is_file", return_value=True))
        self.command = r'"C:\工具 应用\CrowOverlay.exe" --startup'

    def existing(self, command, kind=1):
        self.reg.QueryValueEx.side_effect = None
        self.reg.QueryValueEx.return_value = command, kind

    def test_absent_key_is_off_and_disabling_does_not_create_it(self):
        self.reg.OpenKey.side_effect = FileNotFoundError
        self.assertFalse(self.startup.enabled())
        self.reg.OpenKey.assert_called_once_with(
            self.reg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, 1
        )
        self.startup.set_enabled(False)
        self.reg.CreateKeyEx.assert_not_called()
        self.reg.SetValueEx.assert_not_called()
        self.reg.DeleteValue.assert_not_called()

    def test_packaged_command_and_repeat_opt_in(self):
        self.startup.set_enabled(True)
        self.reg.CreateKeyEx.assert_called_once_with(
            self.reg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, 3
        )
        key = self.reg.CreateKeyEx.return_value.__enter__.return_value
        self.reg.SetValueEx.assert_called_once_with(key, "Inkwing", 0, 1, self.command)
        self.existing(self.command)
        self.assertTrue(self.startup.enabled())
        self.startup.set_enabled(True)
        self.assertEqual(self.reg.SetValueEx.call_count, 1)
        self.files.return_value = False
        self.startup.set_enabled(False)
        key = self.reg.OpenKey.return_value.__enter__.return_value
        self.reg.DeleteValue.assert_called_once_with(key, "Inkwing")

    def test_source_uses_windowed_python_and_translation_entry_only(self):
        with (
            patch.object(sys, "frozen", False),
            patch.object(sys, "executable", r"C:\Python 3.12\python.exe"),
            patch.object(self.startup, "ROOT", Path(r"C:\墨翎 工作目录")),
        ):
            self.startup.set_enabled(True)
            self.assertEqual(
                self.reg.SetValueEx.call_args.args[-1],
                r'"C:\Python 3.12\pythonw.exe" "C:\墨翎 工作目录\crow_overlay.pyw" --startup',
            )
            self.files.return_value = False
            with self.assertRaises(FileNotFoundError):
                self.startup.set_enabled(True)
            self.assertEqual(self.reg.SetValueEx.call_count, 1)

    def test_externally_changed_command_or_type_is_never_overwritten_or_removed(self):
        for command, kind in (
            (self.command + " --code", 1),
            (self.command, 2),
            (r'"D:\old\CrowOverlay.exe" --startup', 1),
        ):
            self.existing(command, kind)
            self.assertFalse(self.startup.enabled())
            self.startup.set_enabled(False)
            with self.assertRaises(FileExistsError):
                self.startup.set_enabled(True)
        self.reg.DeleteValue.assert_not_called()
        self.reg.SetValueEx.assert_not_called()

    def test_access_denied_does_not_authorize_a_write(self):
        self.reg.QueryValueEx.side_effect = PermissionError
        self.assertFalse(self.startup.enabled())
        for choice in (False, True):
            with self.assertRaises(PermissionError):
                self.startup.set_enabled(choice)
        self.reg.SetValueEx.assert_not_called()
        self.reg.DeleteValue.assert_not_called()

    def test_run_limit_counts_utf16_units(self):
        path = "C:\\" + "🦉" * 118 + r"\CrowOverlay.exe"
        with patch.object(sys, "executable", path), self.assertRaises(OSError):
            self.startup.set_enabled(True)
        self.reg.CreateKeyEx.assert_not_called()
        self.reg.SetValueEx.assert_not_called()


if __name__ == "__main__":
    check_imports()
