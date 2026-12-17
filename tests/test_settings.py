"""Compatibility checks using only in-memory registry and credential fixtures."""

import ctypes as ct
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from crow_overlay_app.code_reader import profiles
from crow_overlay_app.config import language, providers, settings, view_modes
from crow_overlay_app.platform import shortcut, vault
from crow_overlay_app.translate import engine as translation
from crow_overlay_app.ui.core import theme
from crow_overlay_app.ui.reader.settings import ReaderSettings


class SettingsTests(TestCase):
    def setUp(self):
        self.registry = self.enterContext(patch.object(settings, "winreg"))
        self.vault = self.enterContext(patch.object(profiles, "vault"))

    def test_old_automatic_choice_uses_all_three_without_rewriting_preferences(self):
        self.registry.QueryValueEx.return_value = ("增强自动", self.registry.REG_SZ)
        self.assertEqual(translation.load_engine(), translation.AUTO)
        self.assertNotIn("增强自动", translation.ENGINES)
        self.registry.SetValueEx.assert_not_called()

    def test_original_path_and_names(self):
        for write, read, name, value in (
            (theme.save_theme, theme.theme_name, "Appearance", theme.THEMES[-1]),
            (view_modes.save, view_modes.preferred, "DisplayMode", view_modes.DUAL),
            (
                translation.save_engine,
                translation.load_engine,
                "TranslationEngine",
                translation.AUTO,
            ),
            (
                view_modes.save_capture,
                view_modes.capture_enabled,
                "IncludeTranslationInCapture",
                True,
            ),
            (shortcut.set_enabled, shortcut.enabled, "CodeHotkey", True),
        ):
            with self.subTest(name=name):
                write(value)
                reg = self.registry
                self.assertEqual(
                    reg.CreateKeyEx.call_args.args[:2],
                    (reg.HKEY_CURRENT_USER, r"Software\CrowOverlay"),
                )
                kind = reg.REG_DWORD if isinstance(value, bool) else reg.REG_SZ
                self.assertEqual(reg.SetValueEx.call_args.args[1:], (name, 0, kind, value))
                reg.QueryValueEx.return_value = (value, kind)
                self.assertEqual(read(), value)
                self.assertEqual(
                    reg.OpenKey.call_args.args[:2], (reg.HKEY_CURRENT_USER, r"Software\CrowOverlay")
                )
                self.assertEqual(reg.QueryValueEx.call_args.args[1], name)
        self.assertEqual(translation.OCR_ONLY, "仅识别文字")
        self.assertEqual(translation.OFFLINE_PACK, "仅本机翻译")
        for label in (translation.OCR_ONLY, translation.OFFLINE_PACK):
            self.registry.QueryValueEx.return_value = (label, self.registry.REG_SZ)
            self.assertEqual(translation.load_engine(), label)
            translation.save_engine(label)
            self.assertEqual(self.registry.SetValueEx.call_args.args[-1], label)
        self.assertEqual(settings.LOCK_SCROLL, "LockTranslationScroll")
        self.assertEqual(settings.IMMERSIVE, "ImmersiveReplace")
        profiles.set_hud(None, "model", True)
        self.assertEqual(self.registry.SetValueEx.call_args.args[1], "InlineCapture")
        profiles.save_speed(providers.CODEX, "gpt-6.2-sol", "low")
        self.assertEqual(self.registry.SetValueEx.call_args.args[1], "Reasoning.Codex")

    def test_legacy_theme_names_are_read_without_rewriting_the_registry(self):
        for old, current in zip(("冰蓝玻璃", "深色编辑器", "奶油暖色"), theme.THEMES, strict=True):
            self.registry.QueryValueEx.return_value = (old, self.registry.REG_SZ)
            self.assertEqual(theme.theme_name(), current)
            self.assertIs(theme.tokens(old), theme.tokens(current))
        self.registry.SetValueEx.assert_not_called()
        theme.save_theme("奶油暖色")
        self.assertEqual(self.registry.SetValueEx.call_args.args[-1], "暖调纸感")

    def test_welcome_only_writes_a_changed_appearance(self):
        reg = self.registry
        settings.save_welcome(language.PREFERENCE, None, None, lambda: None)
        reg.QueryValueEx.assert_not_called()
        reg.QueryValueEx.return_value = (theme.THEMES[0], reg.REG_SZ)
        settings.save_welcome(
            language.PREFERENCE, None, None, lambda: None, appearance=theme.THEMES[0]
        )
        reg.SetValueEx.assert_not_called()
        settings.save_welcome(
            language.PREFERENCE, None, None, lambda: None, appearance=theme.THEMES[1]
        )
        self.assertEqual(reg.SetValueEx.call_count, 1)
        self.assertEqual(
            reg.SetValueEx.call_args.args[1:], ("Appearance", 0, reg.REG_SZ, theme.THEMES[1])
        )

    def test_welcome_restores_original_appearance_if_startup_registration_fails(self):
        reg = self.registry

        def fail():
            raise OSError("startup conflict")

        for previous in ("奶油暖色", None):
            with self.subTest(previous=previous):
                reg.reset_mock()
                reg.QueryValueEx.return_value = (previous, reg.REG_SZ)
                reg.QueryValueEx.side_effect = FileNotFoundError if previous is None else None
                with self.assertRaisesRegex(OSError, "startup conflict"):
                    settings.save_welcome(
                        language.PREFERENCE, None, None, fail, appearance=theme.THEMES[1]
                    )
                self.assertEqual(
                    reg.SetValueEx.call_args_list[0].args[1:],
                    ("Appearance", 0, reg.REG_SZ, theme.THEMES[1]),
                )
                if previous is None:
                    self.assertEqual(reg.DeleteValue.call_args.args[1], "Appearance")
                else:
                    self.assertEqual(
                        reg.SetValueEx.call_args.args[1:], ("Appearance", 0, reg.REG_SZ, previous)
                    )
                    reg.DeleteValue.assert_not_called()

    def test_invalid_data_keeps_opt_ins_off_and_reads_never_create_keys(self):
        for malformed in ("[]", "{", "null", 1):
            self.registry.QueryValueEx.return_value = (malformed, self.registry.REG_SZ)
            self.assertIsNone(profiles.load_profile())
            self.assertFalse(profiles.fast_enabled("gpt-6.2-sol"))
            self.assertFalse(profiles.hud_enabled(None, "gpt-6.2-sol"))
            self.assertFalse(shortcut.enabled())
        self.registry.CreateKeyEx.assert_not_called()
        self.vault.read_key.assert_not_called()

    def test_remembered_endpoint_does_not_change_when_credential_is_unavailable(self):
        service = (providers.DEEP_URL, "deepseek-flash", "fake-token")
        profiles.store_profile(providers.DEEPSEEK, service, True, False)
        self.vault.save_key.assert_called_once_with(service[0], service[2])
        _, name, _, kind, blob = self.registry.SetValueEx.call_args.args
        self.assertEqual(name, "CodeProfile")
        self.assertEqual(json.loads(blob), {"provider": providers.DEEPSEEK, "model": service[1]})
        self.registry.QueryValueEx.return_value = (blob, kind)
        self.vault.read_key.side_effect = OSError()
        self.assertEqual(profiles.load_profile(), (*service[:2], ""))
        self.vault.read_key.assert_called_once_with(providers.DEEP_URL)
        profiles.store_profile(providers.DEEPSEEK, service, False, True)
        self.vault.delete_key.assert_called_once_with(providers.DEEP_URL)

    def test_custom_service_remains_session_only(self):
        service = profiles.selected_service(
            providers.CUSTOM, "https://example.org/v1", "custom", "dummy"
        )
        self.assertEqual(service[0], "https://example.org/v1/chat/completions")
        profiles.store_profile(providers.CUSTOM, service, True, True)
        self.assertEqual(self.registry.SetValueEx.call_args.args[-1], "{}")
        self.assertEqual(profiles.remembered_key(providers.CUSTOM), "")
        with self.assertRaises(ValueError):
            profiles.store_profile(providers.DEEPSEEK, service, True, False)
        self.assertFalse(self.vault.mock_calls)

    @patch("crow_overlay_app.ui.reader.settings.os.startfile")
    def test_key_links_only_open_the_selected_provider(self, start):
        for name, host in (
            (providers.DEEPSEEK, "platform.deepseek.com"),
            (providers.QWEN, "help.aliyun.com"),
        ):
            ReaderSettings.open_keys(SimpleNamespace(name=name))
            self.assertTrue(start.call_args.args[0].startswith(f"https://{host}/"))
        for name in (providers.CODEX, providers.LOCAL, providers.CUSTOM):
            ReaderSettings.open_keys(SimpleNamespace(name=name))
        self.assertEqual(start.call_count, 2)


class CredentialBufferTests(TestCase):
    @patch.object(vault, "_api")
    def test_read_clears_buffer_before_free(self, get_api):
        api = get_api.return_value
        fake = ct.create_unicode_buffer("dummy")
        size = ct.sizeof(fake) - ct.sizeof(ct.c_wchar)
        item = vault._Credential(CredentialBlob=ct.addressof(fake), CredentialBlobSize=size)

        def read(target, kind, flags, result):
            ct.cast(result, ct.POINTER(vault._PCredential))[0] = ct.pointer(item)
            return True

        api.CredReadW.side_effect = read
        api.CredFree.side_effect = lambda _: self.assertEqual(ct.string_at(fake, size), bytes(size))
        self.assertEqual(vault.read_key(providers.DEEP_URL), "dummy")
        api.CredFree.assert_called_once()

    @patch.object(vault, "_api")
    def test_write_clears_buffer_even_when_storage_fails(self, get_api):
        fake = ct.create_unicode_buffer("dummy")
        get_api.return_value.CredWriteW.side_effect = OSError()
        with patch.object(vault.ct, "create_unicode_buffer", return_value=fake):
            with self.assertRaises(OSError):
                vault.save_key(providers.DEEP_URL, "dummy")
        self.assertEqual(ct.string_at(fake, ct.sizeof(fake)), bytes(ct.sizeof(fake)))
