"""Entry dispatch, peer handoff and capture markers without opening any visible UI."""

import runpy
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from crow_overlay_app import bootstrap, paths
from crow_overlay_app.platform import hotkeys, launcher, orb_host, shortcut, win32
from tests.overlay_fixture import build_overlay


class EntryTests(unittest.TestCase):
    def test_source_wrappers_are_inert_on_import_and_share_dispatch(self):
        for entry, options in ((paths.OVERLAY_ENTRY, {}), (paths.CODE_ENTRY, {"reader": True})):
            with self.subTest(entry=entry), patch.object(bootstrap, "launch", return_value=0) as run:
                runpy.run_path(str(entry))
                run.assert_not_called()
                with self.assertRaises(SystemExit):
                    runpy.run_path(str(entry), run_name="__main__")
                run.assert_called_once_with(**options)

    def test_welcome_precedes_language_and_dispatch_without_consuming_options(self):
        for args, reader, entry in (
            (["--startup"], False, "crow_overlay_app.ui.overlay.runtime"),
            (["--code", "--capture", "--ticket=13"], True, "crow_overlay_app.ui.reader.window"),
            (["--verify", "--offline", "--single"], False, "tests.smoke"),
            (["--test", "--offline"], False, "tests.smoke"),
        ):
            steps = Mock()
            steps.before.return_value = True
            steps.run.return_value = 9
            with (
                self.subTest(args=args),
                patch.object(sys, "argv", ["Inkwing", *args]),
                patch("crow_overlay_app.ui.dialogs.welcome.before_launch", steps.before),
                patch("crow_overlay_app.config.language.initialize", steps.language),
                patch(entry + ".main", steps.run),
            ):
                self.assertEqual(bootstrap.launch(), 9)
                self.assertEqual(sys.argv[1:], args)
                self.assertEqual(
                    steps.mock_calls,
                    [call.before(args, reader=reader), call.language(args), call.run()],
                )

    def test_cancelled_welcome_does_not_launch_a_reader(self):
        with (
            patch("crow_overlay_app.ui.dialogs.welcome.before_launch", return_value=False),
            patch("crow_overlay_app.config.language.initialize") as initialize,
            patch("crow_overlay_app.ui.reader.window.main") as reader,
        ):
            self.assertEqual(bootstrap.launch(reader=True), 0)
            initialize.assert_not_called()
            reader.assert_not_called()


class PeerTests(unittest.TestCase):
    def setUp(self):
        self.notify = self.enterContext(patch.object(win32, "notify", return_value=False))
        self.start = self.enterContext(patch.object(subprocess, "Popen"))

    def test_existing_peer_gets_only_the_requested_event(self):
        self.notify.return_value = True
        launcher.show_app()
        launcher.show_app(code=True)
        launcher.capture_code(13)
        self.assertEqual(self.notify.call_args_list, [
            call(hotkeys.SHOW_EVENT),
            call(shortcut.READER_SHOW_EVENT),
            call(shortcut.READER_CAPTURE_EVENT),
        ])
        self.start.assert_not_called()

    def test_source_peers_use_local_windowed_python_without_registry_lookup(self):
        python = Path(sys.executable)
        gui = python.with_name("pythonw.exe")
        with (
            patch.object(sys, "frozen", False, create=True),
            patch.object(Path, "is_file", return_value=True),
            patch("winreg.OpenKey", side_effect=AssertionError("unexpected install lookup")),
        ):
            launcher.show_app()
            launcher.show_app(code=True)
            launcher.capture_code(17)
        options = {"cwd": paths.ROOT, "creationflags": subprocess.CREATE_NO_WINDOW}
        base = [str(gui), "-B"]
        self.assertEqual(self.start.call_args_list, [
            call([*base, str(paths.OVERLAY_ENTRY)], **options),
            call([*base, str(paths.CODE_ENTRY)], **options),
            call([*base, str(paths.CODE_ENTRY), "--capture", "--ticket=17"], **options),
        ])

    def test_source_fallback_and_missing_script(self):
        with (
            patch.object(sys, "frozen", False, create=True),
            patch.object(Path, "is_file", side_effect=[True, False, False]),
        ):
            launcher.show_app()
            with self.assertRaises(FileNotFoundError):
                launcher.show_app(code=True)
        self.start.assert_called_once_with(
            [sys.executable, "-B", str(paths.OVERLAY_ENTRY)],
            cwd=paths.ROOT, creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def test_frozen_capture_reuses_the_executable_and_original_ticket(self):
        exe = Path(r"D:\目录 with spaces\CrowOverlay.exe")
        with patch.object(sys, "frozen", True, create=True), patch.object(sys, "executable", str(exe)):
            launcher.capture_code(0xFFFFFFFF)
        self.start.assert_called_once_with(
            [str(exe), "--code", "--capture", "--ticket=4294967295"],
            cwd=exe.parent, creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def test_stale_ticket_cannot_interrupt_translation_or_wake_the_reader(self):
        app = build_overlay()
        app.stop = Mock()
        app.captures.current.return_value = 10
        app.captures.request.return_value = None
        app.open_code(True, 9)
        app.open_code(True)
        app.stop.assert_not_called()
        self.notify.assert_not_called()
        self.start.assert_not_called()


class PickerTests(unittest.TestCase):
    def test_only_the_explicit_picker_marker_counts_for_other_windows(self):
        handle = win32.layered_window(0, 0, 1, 1)
        self.assertTrue(handle)
        self.addCleanup(win32.destroy_window, handle)
        with (
            patch.object(win32, "place"),
            patch.object(win32, "foreground"),
            patch.object(orb_host, "_snipper", return_value=False),
        ):
            self.assertFalse(orb_host.capture_active(handle))
            win32.activate_picker(handle, 0, 0, 1, 1)
            self.assertTrue(orb_host.capture_active(handle))
            win32.clear_picker(handle)
            self.assertFalse(orb_host.capture_active(handle))
