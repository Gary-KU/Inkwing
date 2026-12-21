"""Exercise local snapshots and pack exchange in an isolated user directory."""

import json
import os
import tempfile
from dataclasses import replace
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from inkwing.translate import glossary as g
from inkwing.translate.terms import TermIndex


class GlossaryStoreTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.root)))
        self.settings = self.root / "Inkwing" / "glossary.json"
        self.exchange = self.root / "share.json"
        self.default = g.load()

    def write(self, *rows, name="Examples"):
        self.exchange.write_text(
            json.dumps({"version": 1, "name": name, "terms": rows}), encoding="utf-8-sig"
        )

    def test_installed_catalog_is_complete_and_load_does_not_write(self):
        self.assertEqual(len(self.default.packs), 7)
        self.assertEqual(self.default.enabled, {"business", "names"})
        active = {t.source: t.target for t in self.default.active()}
        self.assertIsNone(active["Microsoft Copilot"])
        self.assertIsNone(active["InnoCentre KLT"])
        self.assertEqual(active["Register Here"], "立即报名")
        self.assertEqual(active["no-fluff"], "不讲空话的")
        for pack in self.default.packs:
            self.assertTrue(pack.builtin)
            self.assertTrue(pack.terms)
            self.assertTrue(all(t.domain == pack.key for t in pack.terms))
        self.assertFalse(self.settings.parent.exists())

    def test_missing_and_corrupt_builtin_preserve_domains_through_an_edit(self):
        self.write(dict(source="shared", target="共享"))
        state = g.import_pack(self.default, self.exchange)
        scoped = g.Term("Lab", "研究室", "names")
        state = replace(state, personal=(scoped, g.Term("brief", "简报", "business")))
        g.save(state)
        previous = self.settings.read_bytes()
        read = g._read

        def damaged(path, *args):
            if path.name == "names.json":
                raise FileNotFoundError
            if path.name == "business.json":
                raise ValueError
            return read(path, *args)

        with patch.object(g, "_read", side_effect=damaged):
            loaded = g.load()
            packs = tuple(replace(p, terms=()) if p.key in ("names", "business") else p
                          for p in state.packs)
            self.assertEqual(loaded, replace(state, packs=packs))
            self.assertIn(scoped, loaded.active())
            self.assertEqual(self.settings.read_bytes(), previous)
            enabled = loaded.enabled - {"business"}
            g.save(replace(loaded, enabled=enabled))
        self.assertEqual(g.load(), replace(state, enabled=enabled))

    def test_fallback_cannot_overwrite_an_unreadable_user_file(self):
        g.save(self.default)
        for data in (b"{", b'{"version":2}', b'{"version":1,"enabled":[],"personal":[{}],"imported":[]}'):
            self.settings.write_bytes(data)
            fallback = g.load()
            self.assertEqual(fallback, self.default)
            with self.assertRaises(ValueError):
                g.save(replace(fallback, personal=(g.Term("New"),)))
            self.assertEqual(self.settings.read_bytes(), data)

    def test_overrides_follow_enabled_domains_and_can_keep_the_original(self):
        personal = (
            g.Term("Science Park", "科技园", "business"),
            g.Term("Science Park", None),
            g.Term("Science Park", "科学园区", "research"),
        )
        state = replace(self.default, personal=personal)

        def current(s):
            return [t for t in s.active() if t.source == "Science Park"]

        self.assertEqual(current(state), [personal[0]])
        self.assertEqual(current(replace(state, enabled=frozenset())), [personal[1]])
        self.assertEqual(current(replace(state, enabled=state.enabled | {"research"})), [personal[2]])
        g.save(state)
        self.assertEqual(g.load(), state)
        self.assertNotIn("InnoCentre", self.settings.read_text("utf-8"))

    def test_pack_names_have_no_path_semantics_and_duplicates_ignore_order(self):
        a = dict(source="feature", target="特性")
        b = dict(source="A.*(B)", target=None)
        self.write(a, b, name="../ignore")
        edited = g.import_pack(self.default, self.exchange)
        self.assertFalse(self.settings.exists())
        pack = edited.packs[-1]
        self.assertFalse(pack.builtin)
        self.assertIn(pack.key, edited.enabled)
        self.assertNotIn("/", pack.key)
        self.assertEqual(pack.terms[1], g.Term("A.*(B)", None, pack.key))
        self.write(b, a, name="Renamed")
        with self.assertRaises(ValueError):
            g.import_pack(edited, self.exchange)
        self.exchange.unlink()
        g.save(edited)
        self.assertEqual(g.load(), edited)
        self.assertEqual(list(self.settings.parent.iterdir()), [self.settings])

    def test_csv_and_tsv_import_match_v1_and_leave_exchange_files_untouched(self):
        csv_path = self.exchange.with_suffix(".csv")
        body = 'target,notes,source\n"设备树, DTS",ignored,device tree\n,ignore me,Vulkan\n'
        csv_path.write_text(body, encoding="utf-8-sig")
        before = csv_path.read_bytes()
        loaded = g.import_pack(self.default, csv_path)
        pack = loaded.packs[-1]
        self.assertEqual(pack.name, "share")
        self.assertEqual(pack.terms, (
            g.Term("device tree", "设备树, DTS", pack.key),
            g.Term("Vulkan", None, pack.key),
        ))
        self.assertFalse(self.settings.exists())
        g.save(loaded)
        self.assertEqual(g.load(), loaded)
        self.assertEqual(csv_path.read_bytes(), before)
        tsv = csv_path.with_suffix(".tsv")
        tsv.write_text("Vulkan\t\ndevice tree\t设备树, DTS\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate pack"):
            g.import_pack(loaded, tsv)

    def test_invalid_tables_cannot_replace_snapshot(self):
        g.save(self.default)
        original = self.settings.read_bytes()
        tab = self.exchange.with_suffix(".csv")
        for payload in (
            "source,target\n", "source,target,source\nA,B,C\n", "one,two,three\n",
            "A,one\na,two\n", '"a\nb",c\n', '"a,b\n', "A,B\nC\n", "A\t,B\n",
        ):
            tab.write_text(payload, encoding="utf-8")
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                g.import_pack(self.default, tab)
        self.assertEqual(self.settings.read_bytes(), original)

    def test_ten_thousand_terms_round_trip_with_a_bounded_match_index(self):
        tab = self.exchange.with_suffix(".tsv")
        tab.write_text("".join(f"Device{i:05d}\t设备{i}\n" for i in range(10_000)), encoding="utf-8")
        state = g.import_pack(self.default, tab)
        g.save(state)
        self.assertEqual(g.load(), state)
        index = TermIndex(state.packs[-1].terms)
        self.assertEqual(index._lengths[(True, "d")], [11])
        self.assertEqual(index.matched_terms("Check Device00042 and Device10001.", "zh-CN"),
                         (("Device00042", "设备42"),))
        with tab.open("a", encoding="utf-8") as append:
            append.write("Device10000\t新设备\n")
        with self.assertRaises(ValueError):
            g.import_pack(self.default, tab)
        with patch.object(g, "_MAX_TOTAL_TERMS", 9_999), self.assertRaises(ValueError):
            g.save(state)
        self.assertEqual(g.load(), state)

    def test_scope_and_personal_data_stay_private_when_exporting_one_pack(self):
        state = replace(self.default, personal=(g.Term("Private Name", "私有", "business"),))
        g.export_terms(state, self.exchange, "business")
        text = self.exchange.read_text("utf-8")
        self.assertNotIn("Private Name", text)
        self.assertNotIn("domain", text)
        with self.assertRaises(ValueError):
            g.import_pack(state, self.exchange)
        g.export_terms(state, self.exchange)
        reloaded = g.import_pack(self.default, self.exchange)
        self.assertEqual(reloaded.active()[-1].target, "私有")
        self.assertFalse(self.settings.exists())

    def test_reject_conflicting_exports_and_overwriting_settings(self):
        state = replace(self.default, personal=(
            g.Term("venue", "地点", "names"), g.Term("venue", "会场", "business")
        ))
        g.save(state)
        for target in (self.exchange, self.settings):
            with self.assertRaises(ValueError):
                g.export_terms(state, target)
        with self.assertRaises(ValueError):
            g.export_terms(state, self.settings, "names")
        self.assertFalse(self.exchange.exists())
        self.assertEqual(g.load(), state)

    def test_invalid_user_state_and_interrupted_write_preserve_disk_snapshot(self):
        g.save(self.default)
        previous = self.settings.read_bytes()
        invalid = (
            replace(self.default, personal=(g.Term("word"), g.Term(" word "))),
            replace(self.default, personal=(g.Term("word", None, "missing"),)),
            replace(self.default, enabled=frozenset({"missing"})),
        )
        for state in invalid:
            with self.assertRaises(ValueError):
                g.save(state)
        with patch.object(g.os, "replace", side_effect=PermissionError):
            with self.assertRaises(OSError):
                g.save(replace(self.default, enabled=frozenset()))
        self.assertEqual(self.settings.read_bytes(), previous)
        self.assertEqual(list(self.settings.parent.iterdir()), [self.settings])
        self.settings.write_bytes(b'{"version":1,"personal":[]}')
        self.assertEqual(g.load(), self.default)
        self.assertEqual(self.settings.read_bytes(), b'{"version":1,"personal":[]}')

    def test_literal_validation_and_limits(self):
        self.assertEqual(g.validate_term(g.Term("  a    b  ", " 甲 ")), g.Term("a b", "甲"))
        for term in (
            g.Term(""), g.Term("x", ""), g.Term("a\nb"), g.Term("a", "b\t"), g.Term("x" * 101),
            g.Term("a", "y" * 161), g.Term("a", 123), g.Term("ab\u202ecd"),
        ):
            with self.subTest(term=term), self.assertRaises(ValueError):
                g.validate_term(term)

    def test_matcher_identity_preserves_offsets_and_rejects_shadowed_personal_entries(self):
        text = "AI‑Native Brand"
        self.assertEqual(g.key_for(text), "ai-native brand")
        self.assertEqual(len(g.key_for(text)), len(text))
        personal = (g.Term("NO‑FLUFF", "简洁"), g.Term("no-fluff", "直接"))
        with self.assertRaises(ValueError):
            g.save(replace(self.default, personal=personal))
        scoped = replace(personal[1], domain="business")
        state = replace(self.default, personal=(personal[0], scoped))
        g.save(state)
        self.assertEqual([t for t in g.load().active() if g.key_for(t.source) == "no-fluff"], [scoped])
        with self.assertRaises(ValueError):
            g.export_terms(state, self.exchange)

    def test_reject_malformed_oversize_or_executable_fields_without_side_effects(self):
        for data in (
            b"\xff", b"{", b'{"version":true,"name":"x","terms":[]}', b"[" * 2000,
            b'{"version":1,"version":1,"name":"x","terms":[{"source":"x","target":null}]}',
            b" " * (g._PACK_BYTES + 1),
        ):
            self.exchange.write_bytes(data)
            with self.assertRaises(ValueError):
                g.import_pack(self.default, self.exchange)
        for terms in (
            [], [{}], ["text"], [{"source": "a", "target": None, "command": "run"}],
            [{"source": "a", "target": None}, {"source": " a ", "target": "b"}],
            [{"source": str(i), "target": None} for i in range(g._MAX_TERMS + 1)],
        ):
            self.write(*terms)
            with self.assertRaises(ValueError):
                g.import_pack(self.default, self.exchange)
        self.assertFalse(self.settings.parent.exists())
