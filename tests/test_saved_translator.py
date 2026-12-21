"""In-memory tests only. No Windows credentials or network connections are used."""

import ctypes as ct
from unittest import TestCase
from unittest.mock import patch

from inkwing.platform import vault
from inkwing.translate import custom, saved

_TARGET = "CrowOverlay/Translation/v1"


class SavedTranslationTests(TestCase):
    def setUp(self):
        self.api = self.enterContext(patch.object(vault, "_api")).return_value
        self.error = self.enterContext(patch.object(vault.ct, "get_last_error", return_value=1168))
        self.network = self.enterContext(patch.object(custom, "_fetch", side_effect=AssertionError))
        self.records = {}
        self.api.CredWriteW.side_effect = self.write
        self.api.CredReadW.side_effect = self.read
        self.api.CredDeleteW.side_effect = self.delete
        self.first = custom.service(custom.OPENAI, "https://example.test", "模型", "SECRET")
        self.second = custom.service(custom.OLLAMA, "", custom.GEMMA_MODELS[0])

    def tearDown(self):
        self.network.assert_not_called()

    def write(self, pointer, flags):
        entry = ct.cast(pointer, vault._PCredential).contents
        self.assertEqual((entry.Type, entry.Persist, flags), (1, 2, 0))
        self.assertEqual(entry.UserName, "Crow Overlay")
        self.assertIsNone(entry.Comment)
        self.records[entry.TargetName] = ct.string_at(
            entry.CredentialBlob, entry.CredentialBlobSize
        )
        return True

    def read(self, target, kind, flags, result):
        self.assertEqual((kind, flags), (1, 0))
        if target not in self.records:
            return False
        content = self.records[target]
        self.buffer = ct.create_string_buffer(content)
        self.item = vault._Credential(
            CredentialBlob=ct.addressof(self.buffer), CredentialBlobSize=len(content)
        )
        ct.cast(result, ct.POINTER(vault._PCredential))[0] = ct.pointer(self.item)
        return True

    def delete(self, target, kind, flags):
        self.assertEqual((kind, flags), (1, 0))
        return self.records.pop(target, None) is not None

    def test_round_trip_and_replace_in_one_slot(self):
        for profile in (
            self.first,
            self.second,
            custom.service(custom.LIBRE, "https://fr.test", ""),
        ):
            with self.subTest(kind=profile.kind):
                saved.remember(profile)
                self.assertEqual(list(self.records), [_TARGET])
                self.assertEqual(saved.load(), profile)
                self.assertEqual(self.buffer.raw, bytes(len(self.buffer.raw)))
        self.assertEqual(self.api.CredWriteW.call_count, 3)
        self.assertEqual(self.api.CredFree.call_count, 3)
        self.api.CredDeleteW.assert_not_called()

    def test_remember_and_forget_leave_code_key_for_same_endpoint_untouched(self):
        vault.save_key(self.first.url, "reader-key")
        self.assertIsNone(saved.load())
        saved.remember(self.first)
        self.assertEqual(vault.read_key(self.first.url), "reader-key")
        saved.remember(None)
        saved.remember(None)
        self.assertIsNone(saved.load())
        self.assertEqual(vault.read_key(self.first.url), "reader-key")
        self.assertEqual(list(self.records), [vault._target(self.first.url)])

    def test_invalid_and_oversized_settings_do_not_overwrite_good_record(self):
        saved.remember(self.second)
        for bad in (
            custom.Service(custom.OPENAI, "http://example.test", "model", "SECRET"),
            custom.Service(custom.OLLAMA, custom.OLLAMA_URL, "model:cloud"),
            custom.Service(custom.OPENAI, "https://example.test", "model", "SECRET" * 300),
        ):
            with self.subTest(kind=bad.kind), self.assertRaises(ValueError) as error:
                saved.remember(bad)
            self.assertNotIn("SECRET", str(error.exception))
            self.assertNotIn("example.test", str(error.exception))
        self.api.CredWriteW.assert_called_once()
        self.assertEqual(saved.load(), self.second)

    def test_restore_rechecks_policy_and_rejects_corrupt_record(self):
        saved.remember(self.first)
        valid = self.records[_TARGET]
        unsafe = custom.Service(custom.OPENAI, "http://example.test/v1/chat/completions", "m", "s")
        for blob in (
            b"",
            b"x",
            b"not a record",
            valid[:-2],
            valid.replace("example.test".encode("utf-16-le"), "examplf.test".encode("utf-16-le")),
            saved._record(unsafe).encode("utf-16-le"),
        ):
            self.records[_TARGET] = blob
            self.assertIsNone(saved.load())
        self.api.CredWriteW.assert_called_once()
        self.api.CredDeleteW.assert_not_called()

    def test_llm_presets_use_the_same_credential_slot_and_legacy_records_still_load(self):
        configured = custom.service(custom.OPENAI, "https://example.test", "模型", "SECRET", preset="software")
        saved.remember(self.first)
        previous = self.records[_TARGET]
        saved.remember(configured)
        self.assertEqual(saved.load(), configured)
        self.assertEqual(list(self.records), [_TARGET])
        self.records[_TARGET] = previous
        self.assertEqual(saved.load(), self.first)

    def test_read_failures_are_silent_and_storage_errors_never_echo_credentials(self):
        self.api.CredReadW.side_effect = OSError("SECRET")
        self.assertIsNone(saved.load())
        self.api.CredWriteW.side_effect = OSError("SECRET")
        self.api.CredDeleteW.side_effect = OSError("SECRET")
        for profile in (self.first, None):
            with self.assertRaises(OSError) as error:
                saved.remember(profile)
            self.assertNotIn("SECRET", str(error.exception))
            self.assertNotIn("example.test", str(error.exception))

    def test_signed_profiles_are_remembered_separately_from_active_selection(self):
        baidu = custom.service(custom.BAIDU, "", "", "baidu-secret", "1234")
        youdao = custom.service(custom.YOUDAO, "", "", "youdao-secret", "a-profile")
        saved.select(baidu, keep=True)
        saved.select(youdao, keep=True)
        self.assertEqual(saved.load(), youdao)
        self.assertEqual(saved.load(custom.BAIDU), baidu)
        self.assertEqual(saved.load(custom.YOUDAO), youdao)
        saved.select(baidu, keep=False)
        self.assertIsNone(saved.load())
        self.assertIsNone(saved.load(custom.BAIDU))
        self.assertEqual(saved.load(custom.YOUDAO), youdao)

    def test_failed_replacement_keeps_prior_record(self):
        saved.remember(self.second)
        self.api.CredWriteW.side_effect = None
        self.api.CredWriteW.return_value = False
        self.error.return_value = 5
        with self.assertRaises(OSError):
            saved.remember(self.first)
        self.api.CredDeleteW.assert_not_called()
        self.assertEqual(saved.load(), self.second)
