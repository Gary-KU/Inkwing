"""Exercise the isolated JSON worker without the optional libraries or model files."""

import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.translate import offline_worker as worker


class OfflineWorkerTests(TestCase):
    def setUp(self):
        self.models = Path("fake-models")
        self.client = worker.OfflineTranslator(self.models)
        self.ct = Mock()
        self.sp = Mock()
        self.enterContext(
            patch.dict(sys.modules, {"ctranslate2": self.ct, "sentencepiece": self.sp})
        )
        self.read = self.enterContext(
            patch.object(
                Path,
                "read_text",
                side_effect=[
                    '{"from_code":"en","to_code":"zh"}',
                    '{"from_code":"zh","to_code":"en"}',
                ],
            )
        )
        self.encoder = self.sp.SentencePieceProcessor.return_value.encode
        self.encoder.side_effect = lambda text, out_type: text.split()
        self.infer = self.ct.Translator.return_value.translate_batch
        self.infer.side_effect = lambda batch, **_: [
            SimpleNamespace(hypotheses=[["▁已", "就绪."]]) for _ in batch
        ]

    def test_direction_validation_and_lazy_loading(self):
        self.ct.Translator.assert_not_called()
        for invalid in ("en_fr", "../en_zh", "zh_en/.."):
            with self.assertRaises(ValueError):
                self.client.translate(invalid, "sensitive")
        self.read.assert_not_called()
        self.assertEqual(self.client.translate("en_zh", "Ready"), "已就绪。")
        self.assertEqual(self.client.translate("en_zh", "Ready"), "已就绪。")
        self.ct.Translator.assert_called_once_with(
            str(self.models / "en_zh" / "model"),
            device="cpu",
            compute_type="int8",
            inter_threads=1,
            intra_threads=3,
        )
        self.infer.side_effect = None
        self.infer.return_value = [SimpleNamespace(hypotheses=[["▁All", "▁ready."]])]
        self.assertEqual(self.client.translate("zh_en", "已就绪"), "All ready.")
        self.assertEqual(self.read.call_count, 2)
        self.assertEqual(self.ct.Translator.call_count, 2)

    def test_wrong_model_metadata_rejected_before_loading_native_code(self):
        with self.assertRaises(ValueError):
            self.client.translate("zh_en", "测试")
        self.ct.Translator.assert_not_called()
        self.sp.SentencePieceProcessor.assert_not_called()

    def test_preserve_indentation_newlines_paths_and_hex_literals(self):
        source = (
            "  Ready  \r\n\n\tActive /usr/lib/liba.so 0x0000000000\n"
            "C:\\build\\data.txt\r\nREADME.md\nhttps://example.org/dir\n"
        )
        expected = source.replace("Ready", "已就绪。").replace("Active", "已就绪。")
        self.assertEqual(self.client.translate("en_zh", source), expected)
        self.assertEqual(self.infer.call_args.args[0], [["Ready"], ["Active"]])
        self.assertIn(self.infer.call_args.kwargs["beam_size"], (1, 2))

    def test_long_input_is_batched_without_dropping_tokens(self):
        tokens = ["▁sample"] * 80 + ["."] + ["▁token"] * 230
        self.encoder.side_effect = None
        self.encoder.return_value = tokens

        def translate(batch, **kwargs):
            self.assertEqual(batch[0][-1], ".")
            self.assertEqual([token for chunk in batch for token in chunk], tokens)
            self.assertTrue(all(0 < len(chunk) <= kwargs["max_input_length"] for chunk in batch))
            return [
                SimpleNamespace(hypotheses=[["▁这是", "测试", str(i)]]) for i in range(len(batch))
            ]

        self.infer.side_effect = translate
        self.assertEqual(
            self.client.translate("en_zh", "paragraph"), "这是测试0这是测试1这是测试2这是测试3"
        )
        self.infer.assert_called_once()

    def test_repeated_corrupt_or_truncated_output_is_never_accepted(self):
        for tokens in ([], ["<unk>"], ["坏\ue000"], ["同一词" * 8], ["▁ok"] * worker._OUTPUT):
            with self.subTest(tokens=tokens[:1]), self.assertRaises(ValueError):
                worker._decode(tokens, ["source"], "en_zh")
        with self.assertRaises(ValueError):
            worker._decode(["省略"], ["word"] * 70, "en_zh")
        with self.assertRaises(ValueError):
            worker._decode(["folder failed: %s: %s"], ["文件已保存"], "zh_en")
        self.assertEqual(worker._decode(["file %s"], ["文件 %s"], "zh_en"), "file %s")
        self.assertEqual(worker._decode(["▁取消", "( E)"], ["Cancel"], "en_zh"), "取消")

    def test_invalid_requests_and_backend_exceptions_never_echo_input(self):
        self.infer.side_effect = [RuntimeError("sensitive"), [SimpleNamespace(hypotheses=[["好"]])]]
        valid = b'{"pair":"en_zh","text":"sensitive"}\n'
        source = io.BytesIO(b"\xff\n{}\n" + valid + valid)
        output = io.BytesIO()
        worker.serve(self.models, source, output)
        self.assertNotIn(b"sensitive", output.getvalue())
        lines = output.getvalue().decode("utf-8").splitlines()
        self.assertEqual(
            [json.loads(s) for s in lines], [{"error": "failed"}] * 3 + [{"text": "好"}]
        )

    def test_frozen_executable_does_not_accept_alternative_models_path(self):
        executable = self.models / "program" / "worker.exe"
        self.enterContext(patch.object(sys, "argv", ["worker.exe", "alternate"]))
        self.enterContext(patch.object(sys, "executable", str(executable)))
        self.enterContext(patch.object(sys, "frozen", True, create=True))
        self.enterContext(patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO())))
        self.enterContext(patch.object(sys, "stdout", SimpleNamespace(buffer=io.BytesIO())))
        serve = self.enterContext(patch.object(worker, "serve"))
        worker.main()
        self.assertEqual(serve.call_args.args[0], executable.parent / "models")
        sys.frozen = False
        worker.main()
        self.assertEqual(serve.call_args.args[0], Path("alternate"))
