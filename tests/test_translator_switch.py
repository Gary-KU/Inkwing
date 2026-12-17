"""Exercise destination changes without a desktop, Windows credentials or network."""

import unittest
from threading import Event
from unittest.mock import Mock, call, patch

from crow_overlay_app.translate import custom, saved
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui.overlay import OverlayController, OverlayPolicy
from crow_overlay_app.ui.selection import SelectionController
from crow_overlay_app.ui.translator import TranslatorSettings
from PIL import Image

PROFILE = custom.service(custom.OLLAMA, "", custom.GEMMA_MODELS[0])


class SelectionTests(unittest.TestCase):
    def setUp(self):
        app = self.app = OverlayController.__new__(OverlayController)
        source = Image.new("L", (80, 16), 0)
        app.session = TranslationSession(
            tr.OCR_ONLY,
            pr.CARD,
            phase="run",
            live=True,
            region=(0, 0, 80, 16),
            capture_ticket=12,
            cached=(source, (((0, 0, 80, 16), "old"),)),
            original="old",
            last=source,
        )
        app.captures = Mock()
        app.captures.current.return_value = 12
        app.workers = Mock()
        app.buttons = [Mock() for _ in range(4)]
        app.adjusting = None
        app.paint = Mock()
        app.wait_view = Mock()
        app.card = Mock()
        app.translator_settings = Mock()

    def test_switch_while_ocr_pending_cannot_send_old_frame_to_new_service(self):
        app = self.app
        changed = Image.new("L", (80, 16), 255)
        app.grab_source = Mock(return_value=changed)
        app.scan(0)
        app.workers.submit.assert_called_once_with(0, changed, None, 0, tr.OCR_ONLY)
        app.activate_engine(tr.CUSTOM)
        app.workers.cancel.assert_called_once()
        app.workers.submit.assert_called_with(1, changed, None, 0, tr.CUSTOM)
        self.assertFalse(app.session.original)
        self.assertIsNone(app.session.cached)

    def test_switch_reuses_valid_cache_but_never_a_superseded_ticket(self):
        app = self.app
        app.activate_engine(tr.CUSTOM)
        app.workers.submit.assert_called_once_with(1, *app.session.cached, 0, tr.CUSTOM)
        app.captures.current.return_value = 13
        app.stop = Mock()
        app.activate_engine(tr.GOOGLE)
        app.stop.assert_called_once()
        self.assertEqual(app.workers.submit.call_count, 1)

    def test_only_current_capture_request_can_dismiss_settings(self):
        app = self.app
        app.start_picker = Mock()
        with patch.object(SelectionController, "stop"):
            app.begin(False, 10)
            app.translator_settings.close.assert_not_called()
            app.begin(True, 12)
            app.translator_settings.close.assert_called_once()

    def test_code_reader_capture_closes_settings(self):
        with (
            patch.object(SelectionController, "stop"),
            patch("crow_overlay_app.ui.actions.launcher.capture_code") as capture,
        ):
            self.app.open_code(True, 12)
        capture.assert_called_once_with(12)
        self.app.translator_settings.close.assert_called_once()


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.write = self.enterContext(patch.object(tr, "save_engine"))
        self.remember = self.enterContext(patch.object(saved, "remember"))
        dialog = self.dialog = TranslatorSettings.__new__(TranslatorSettings)
        dialog.app = Mock(policy=OverlayPolicy())
        dialog.app.session.engine = tr.OFFLINE_PACK
        dialog.closed = False
        dialog.close = Mock()
        dialog.profile = Mock(return_value=PROFILE)
        dialog.remembered = None
        dialog.remember = Mock()
        dialog.remember.get.return_value = True
        dialog.message = Mock()
        dialog.theme = Mock()

    def test_failed_registry_change_leaves_previous_destination_intact(self):
        self.write.side_effect = OSError
        self.dialog.accept()
        self.remember.assert_not_called()
        self.dialog.app.activate_engine.assert_not_called()
        self.dialog.close.assert_not_called()

    def test_failed_credential_update_restores_previous_engine(self):
        for error in (OSError, ValueError):
            with self.subTest(error=error):
                self.write.reset_mock()
                self.remember.side_effect = error
                self.dialog.accept()
                self.assertEqual(
                    self.write.call_args_list, [call(tr.CUSTOM), call(tr.OFFLINE_PACK)]
                )
                self.dialog.app.activate_engine.assert_not_called()
                self.dialog.close.assert_not_called()

    def test_temporary_profile_always_forgets_former_credential(self):
        self.dialog.remember.get.return_value = False
        self.dialog.accept()
        self.remember.assert_called_once_with(None)
        self.assertEqual(self.dialog.app.workers.service, PROFILE)
        self.dialog.app.activate_engine.assert_called_once_with(tr.CUSTOM)

    def test_nonpersistent_ui_writes_neither_engine_nor_credentials(self):
        self.dialog.app.policy = OverlayPolicy(persist=False)
        self.dialog.accept()
        self.write.assert_not_called()
        self.remember.assert_not_called()
        self.dialog.app.activate_engine.assert_called_once_with(tr.CUSTOM)

    def test_capture_during_download_confirmation_prevents_late_callback(self):
        def dismiss(*args, **kwargs):
            self.dialog.closed = True
            return True

        self.dialog.cancel = None
        self.dialog.win = Mock()
        with patch("crow_overlay_app.ui.translator.messagebox.askokcancel", dismiss):
            self.dialog.start("download")
        self.assertIsNone(self.dialog.cancel)
        self.dialog.accept()
        self.write.assert_not_called()


class TransportTests(unittest.TestCase):
    def test_cancelled_model_requests_cannot_starve_builtin_translation(self):
        translator = tr.Translator()
        translator.cached = Mock(return_value="完成")
        blocked = Event()
        release = Event()

        def pending(*args):
            blocked.set()
            release.wait(10)
            raise InterruptedError

        try:
            with patch.object(custom, "translate", pending):
                for _ in range(4):
                    blocked.clear()
                    with self.assertRaises(InterruptedError):
                        translator.translate(
                            "Ready",
                            "en",
                            "zh-CN",
                            tr.CUSTOM,
                            active=lambda: not blocked.is_set(),
                            service=PROFILE,
                        )
                self.assertEqual(
                    translator.translate("Ready", "en", "zh-CN", tr.GOOGLE), ("完成", tr.GOOGLE)
                )
        finally:
            release.set()
