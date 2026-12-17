"""Check opt-out, threading, cancellation and installer handoff entirely offline."""

import gc
import hashlib
import threading
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from crow_overlay_app import __version__
from crow_overlay_app.config import settings
from crow_overlay_app.platform import win32
from crow_overlay_app.translate import engine
from crow_overlay_app.ui.dialogs import updater
from crow_overlay_app.ui.host import AppHost
from crow_overlay_app.updates import jobs, release

_CONTENT = b"Not an executable"
_NEW = release.Release(
    "88.0.1", "A test release", len(_CONTENT), hashlib.sha256(_CONTENT).hexdigest()
)


def _stage(item, folder, stop, callback):
    target = folder / item.filename
    target.write_bytes(_CONTENT)
    callback(len(_CONTENT))
    return target


class UpdatePolicyTests(unittest.TestCase):
    def setUp(self):
        self.values = {}
        self.enterContext(patch.object(settings, "_read", side_effect=self.values.get))
        self.enterContext(
            patch.object(
                settings, "_write", side_effect=lambda k, t, v: self.values.update({k: (v, t)})
            )
        )
        self.enterContext(patch.object(win32, "create_event", return_value=(4, False)))
        self.closed = self.enterContext(patch.object(win32, "close_handle"))
        self.clock = self.enterContext(patch.object(jobs, "time", return_value=2_000_000))

    def test_reader_and_translator_share_the_daily_deadline(self):
        self.assertTrue(jobs.enabled())
        self.assertEqual(jobs.reserve_check(), 0)
        self.clock.return_value += 2
        self.assertEqual(jobs.reserve_check(), jobs.DAY - 2)
        self.clock.return_value += jobs.DAY
        self.assertEqual(jobs.reserve_check(), 0)
        self.assertEqual(self.closed.call_count, 3)
        with patch.object(win32, "create_event", return_value=(6, True)):
            self.assertGreater(jobs.reserve_check(), 0)
        self.closed.assert_called_with(6)

    def test_offline_and_opt_out_do_not_reserve_a_check(self):
        for name in (engine.OCR_ONLY, engine.CUSTOM, engine.OFFLINE_PACK):
            engine.save_engine(name)
            self.assertGreater(jobs.reserve_check(), 0)
        settings.write_flag(settings.AUTO_UPDATES, False)
        engine.save_engine(engine.AUTO)
        self.assertGreater(jobs.reserve_check(), 0)
        self.assertNotIn(settings.LAST_UPDATE, self.values)

    def test_menu_never_trusts_an_arbitrary_release_from_settings(self):
        for bad in (__version__, "0.0.0", "https://example.invalid/", "12.1.2/../../../"):
            settings.write_text(settings.AVAILABLE_UPDATE, bad)
            self.assertEqual(jobs.available(), "")
        settings.write_text(settings.AVAILABLE_UPDATE, _NEW.version)
        self.assertEqual(jobs.available(), _NEW.version)

    def test_version_is_the_installed_version(self):
        base = Path(__file__).resolve().parents[1] / "packaging"
        self.assertIn(
            f'#define AppVersion "{__version__}"',
            (base / "installer.iss").read_text(encoding="utf-8"),
        )
        self.assertIn(
            f"'ProductVersion', '{__version__}'",
            (base / "version.txt").read_text(encoding="utf-8"),
        )


class UpdateDialogTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        gc.collect()

    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.quit = Mock()
        self.host = AppHost(self.root, self.quit)
        self.manager = self.host.updates
        self.addCleanup(self.host.close)
        self.check = self.enterContext(patch.object(release, "check", return_value=_NEW))
        self.download = self.enterContext(patch.object(release, "download", side_effect=_stage))
        self.launch = self.enterContext(patch.object(jobs.os, "startfile"))
        self.enterContext(patch.object(settings, "read_text", return_value=""))
        self.write = self.enterContext(patch.object(settings, "write_text"))
        self.enabled = self.enterContext(patch.object(jobs, "enabled", return_value=True))
        self.online = self.enterContext(patch.object(jobs, "online", return_value=True))
        self.enterContext(patch.object(jobs, "reserve_check", return_value=0))
        self.notify = self.enterContext(patch.object(self.manager, "_notify"))
        self.enterContext(patch.object(tk.Toplevel, "deiconify"))
        self.enterContext(patch.object(tk.Toplevel, "focus_force"))
        self.prompts = self.enterContext(patch.object(updater, "messagebox"))
        self.peer = self.enterContext(patch.object(win32, "event_exists", return_value=False))

    def finish(self):
        self.assertTrue(self.manager.job.done.wait(3))
        self.root.after_cancel(self.manager.timer)
        self.manager._poll()
        self.root.update_idletasks()

    def test_detected_version_is_only_a_badge_and_no_automatic_download(self):
        self.manager._daily()
        self.finish()
        self.assertIsNone(self.manager.dialog)
        self.write.assert_called_once_with(settings.AVAILABLE_UPDATE, _NEW.version)
        self.notify.assert_called_once_with(_NEW)
        self.download.assert_not_called()
        self.launch.assert_not_called()
        self.assertIsNone(self.manager.timer)

    def test_notice_is_capturable_and_dismisses_without_checking_or_downloading(self):
        with (
            patch.object(win32, "set_capture") as affinity,
            patch.object(win32, "place"),
            patch.object(win32, "make_tool_window"),
            patch.object(win32, "round_region"),
        ):
            updater.Updates._notify(self.manager, _NEW)
            self.assertIsNotNone(self.manager.notice_timer)
            self.assertTrue(self.manager.notice.bind("<Button-1>"))
            self.assertTrue(self.manager.notice.bind("<Button-3>"))
            self.manager.dismiss_notice()
            self.assertIsNone(self.manager.notice)
            self.assertIsNone(self.manager.notice_timer)
            affinity.assert_not_called()
        self.check.assert_not_called()
        self.download.assert_not_called()

    def test_progress_stays_bounded_and_disappears_on_failure(self):
        self.manager.open(_NEW)
        dialog = self.manager.dialog
        dialog.downloading(_NEW)
        self.assertTrue(dialog.progress.winfo_manager())
        self.assertEqual(dialog.action.winfo_manager(), "")
        for received, expected in ((0, "0%"), (15, "75%"), (23, "100%")):
            dialog.show_progress(received, 20)
            self.assertEqual(dialog.percent["text"], expected)
        dialog.failed("integrity")
        self.assertEqual(dialog.progress.winfo_manager(), "")
        self.assertTrue(dialog.action.winfo_manager())
        self.assertIn("SHA-256", dialog.detail.get("1.0", "end"))
        self.check.assert_not_called()
        self.download.assert_not_called()

    def test_update_commands_align_in_full_and_compact_menus(self):
        for compact in (False, True):
            rows = updater.support_row(self.host, compact=compact)["children"]()
            self.assertEqual([row["icon"] for row in rows[:2]], ["refresh", "clock"])
            self.assertEqual(rows[1]["kind"], "check")
            self.assertTrue(rows[1]["selected"])
        self.check.assert_not_called()

    def test_download_track_repaints_only_for_a_visible_change(self):
        self.manager.open(_NEW)
        dialog = self.manager.dialog
        dialog.downloading(_NEW)
        with patch.object(dialog.track, "winfo_width", return_value=200):
            dialog.show_progress(500, 1000)
            first = dialog.track.image
            dialog.show_progress(500, 1000)
            dialog.show_progress(501, 1000)
            self.assertIs(dialog.track.image, first)
            dialog.show_progress(750, 1000)
            self.assertIsNot(dialog.track.image, first)
            dialog._paint_progress(300)
            resized = dialog.track.image
            self.assertEqual(resized.width(), 300)
            dialog._paint_progress(300)
            self.assertIs(dialog.track.image, resized)

    def test_disable_while_in_flight_suppresses_stale_callbacks(self):
        self.manager._daily()
        job = self.manager.job
        with patch.object(settings, "write_flag") as save:
            self.manager.toggle()
        save.assert_called_once_with(settings.AUTO_UPDATES, False)
        self.assertTrue(job.stop.is_set())
        self.assertTrue(job.done.wait(2))
        self.assertIsNone(self.manager.timer)
        self.notify.assert_not_called()
        self.write.assert_not_called()

    def test_background_failure_silent_manual_failure_retryable(self):
        self.check.side_effect = release.UpdateError("rate")
        self.manager._daily()
        self.finish()
        self.notify.assert_not_called()
        self.manager.open()
        self.finish()
        dialog = self.manager.dialog
        self.assertIn("GitHub", dialog.detail.get("1.0", "end"))
        self.check.side_effect = None
        self.check.return_value = None
        dialog.action.invoke()
        self.finish()
        self.assertEqual(dialog.action.winfo_manager(), "")
        self.download.assert_not_called()

    def test_each_step_needs_consent_even_after_a_verified_download(self):
        self.enabled.return_value = False
        self.online.return_value = False
        row = updater.support_row(self.host)["children"]()[0]
        self.check.assert_not_called()
        row["command"]()
        self.finish()
        self.download.assert_not_called()
        dialog = self.manager.dialog
        dialog.action.invoke()
        self.finish()
        path = self.manager.job.path
        self.assertEqual(path.read_bytes(), _CONTENT)
        with open(f"{path}:Zone.Identifier", encoding="ascii") as mark:
            self.assertIn("ZoneId=3", mark.read())
        with self.assertRaises(PermissionError):
            path.write_bytes(b"tampered")
        self.peer.return_value = True
        dialog.action.invoke()
        self.prompts.showinfo.assert_called_once()
        self.launch.assert_not_called()
        self.peer.return_value = False
        self.launch.side_effect = OSError
        dialog.action.invoke()
        self.quit.assert_not_called()
        self.launch.side_effect = None
        try:
            dialog.action.invoke()
            self.launch.assert_called_with(str(path))
            self.quit.assert_called_once()
            self.assertIsNone(self.manager.dialog)
        finally:
            path.unlink(missing_ok=True)
            path.parent.rmdir()

    def test_changed_file_never_reaches_shell(self):
        def corrupt(*args):
            path = _stage(*args)
            path.write_bytes(b"changed")
            return path

        self.download.side_effect = corrupt
        self.manager.open()
        self.finish()
        self.manager.dialog.action.invoke()
        self.finish()
        self.assertIn("SHA-256", self.manager.dialog.detail.get("1.0", "end"))
        self.launch.assert_not_called()
        self.quit.assert_not_called()

    def test_cancel_after_download_removes_executable(self):
        self.manager.open()
        self.finish()
        self.manager.dialog.action.invoke()
        self.finish()
        path = self.manager.job.path
        self.manager.dialog.cancel.invoke()
        self.assertFalse(path.parent.exists())
        self.launch.assert_not_called()
        self.quit.assert_not_called()

    def test_close_during_download_never_resurrects_a_stale_dialog(self):
        entered, resume = threading.Event(), threading.Event()

        def slow(*args):
            self.assertNotEqual(threading.get_ident(), threading.main_thread().ident)
            path = _stage(*args)
            entered.set()
            resume.wait(2)
            return path

        self.download.side_effect = slow
        self.manager.open()
        self.finish()
        self.manager.dialog.action.invoke()
        job = self.manager.job
        self.assertTrue(entered.wait(2))
        folder = self.download.call_args.args[1]
        self.manager.dismiss()
        self.assertTrue(job.stop.is_set())
        resume.set()
        self.assertTrue(job.done.wait(3))
        self.assertIsNone(self.manager.dialog)
        self.assertFalse(folder.exists())
        self.launch.assert_not_called()

    def test_install_preserves_unfinished_feedback(self):
        self.host.feedback = Mock()
        self.manager.dialog = Mock()
        self.manager.job = Mock()
        self.manager.install()
        self.manager.job.launch.assert_not_called()
        self.prompts.showinfo.assert_called_once()
        self.quit.assert_not_called()
        self.launch.assert_not_called()
