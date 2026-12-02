# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Compatibility database and voluntary reports: schema, privacy, statuses, issue form, GUI wiring."""
import ast
import copy
import json
import pathlib
import types
import unittest

from osc import community as c

ROOT = pathlib.Path(__file__).resolve().parent.parent


def entry(**kw):
    e = {"id": "x", "source": "community", "status": "BOOTS", "family": "Platinum", "title_id": "CPUF",
         "converter_version": "2.1.0-rc.2", "date": "2026-12-02"}
    e.update(kw)
    return e


class Database(unittest.TestCase):
    def test_shipped_db_is_valid(self):
        d = c.load_db()
        self.assertEqual(d["schema_version"], c.SCHEMA_VERSION)
        self.assertTrue(d["internal"])
        self.assertEqual(d["community"], [])
        self.assertEqual(d["statuses"], list(c.STATUSES))

    def test_lookup_internal_first(self):
        d = c.load_db()
        self.assertEqual(c.lookup(d, "CPUF")[0]["id"], "pt-fr")
        self.assertEqual([e["id"] for e in c.lookup(d, "CPUE", "Platinum Redux")], ["rh-platinum-redux"])

    def test_schema_file_matches_module(self):
        s = json.loads((ROOT / "compat" / "compatibility-db.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(s["$defs"]["status"]["enum"], list(c.STATUSES))
        self.assertEqual(set(s["$defs"]["entry"]["properties"]), set(c.ENTRY_FIELDS))
        self.assertEqual(s["$defs"]["entry"]["required"], list(c.REQUIRED))

    def test_duplicate_or_misplaced_entries_refused(self):
        d = c.load_db()
        bad = copy.deepcopy(d)
        bad["internal"].append(copy.deepcopy(bad["internal"][0]))
        p = ROOT / "out" / "test-community-db.json"
        p.parent.mkdir(exist_ok=True)
        try:
            p.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(c.ReportError):
                c.load_db(p)
            bad = copy.deepcopy(d)
            bad["community"].append(entry(id="c1", source="internal"))
            p.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(c.ReportError):
                c.load_db(p)
        finally:
            p.unlink(missing_ok=True)


class Rules(unittest.TestCase):
    def test_community_never_verified(self):
        with self.assertRaises(c.ReportError):
            c.validate_entry(entry(status="VERIFIED"))
        c.validate_entry(entry(source="internal", status="VERIFIED"))

    def test_private_data_refused(self):
        for bad in ("C:\\Users\\me\\rom.nds", "/home/me/games/", "me@example.org", "a" * 40,
                    "00:11:22:33:44:55", "D:/roms/x.nds"):
            with self.assertRaises(c.ReportError, msg=bad):
                c.validate_entry(entry(notes=bad))
        c.validate_entry(entry(notes="crash after the 3rd gym, battle menu stays on top"))

    def test_unknown_values_refused(self):
        for kw in ({"status": "WORKS"}, {"source": "forum"}, {"menus": "ok"}, {"battles": {"quad": "pass"}},
                   {"unknown": "x"}, {"bugs": "not a list"}):
            with self.assertRaises(c.ReportError, msg=kw):
                c.validate_entry(entry(**kw))
        with self.assertRaises(c.ReportError):
            c.validate_entry({k: v for k, v in entry().items() if k != "title_id"})


class Reports(unittest.TestCase):
    def test_draft_uses_public_facts_only(self):
        insp = types.SimpleNamespace(game_code="CPUF", region="FR", game="Platinum",
                                     path=pathlib.Path("C:/Users/me/secret/rom.nds"), sha256="ab" * 32)
        res = types.SimpleNamespace(ok=True, output_path=pathlib.Path("C:/Users/me/out.nds"))
        e = c.draft_report(insp, res, "2.1.0-rc.2")
        self.assertEqual((e["title_id"], e["status"], e["converts"]), ("CPUF", "CONVERTS", "pass"))
        c.validate_entry(dict(e, id="draft", date="2026-12-02"))
        text = c.issue_text(e)
        self.assertNotIn("Users", text)
        self.assertNotIn("ab" * 32, text)
        self.assertIn("UNVERIFIED", text)

    def test_draft_without_conversion(self):
        e = c.draft_report(None, None, "2.1.0-rc.2")
        self.assertEqual((e["status"], e["converts"], e["title_id"]), ("UNTESTED", "untested", "unknown"))

    def test_issue_text_refuses_private_fragment(self):
        e = c.draft_report(None, None, "2.1.0-rc.2")
        e["emulator"] = "melonDS in C:\\Users\\me"
        with self.assertRaises(c.ReportError):
            c.issue_text(e)

    def test_module_has_no_network_code(self):
        tree = ast.parse((ROOT / "osc" / "community.py").read_text(encoding="utf-8"))
        names = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertFalse({"urllib", "http", "socket", "requests", "webbrowser"} & (names | mods))


class FormAndGui(unittest.TestCase):
    def test_issue_form_has_privacy_and_statuses(self):
        text = (ROOT / ".github" / "ISSUE_TEMPLATE" / "compatibility.yml").read_text(encoding="utf-8")
        self.assertIn("no ROM, no save file, no file path", text)
        self.assertIn("required: true", text)
        self.assertIn("UNVERIFIED", text)
        self.assertTrue(c.ISSUE_FORM_URL.endswith("template=compatibility.yml"))

    def test_gui_link_opens_window_and_sends_nothing(self):
        src = (ROOT / "osc" / "app" / "gui3.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        show = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "show_report")
        body = ast.unparse(show)
        self.assertIn("issue_text", body)
        self.assertIn("ISSUE_FORM_URL", body)
        self.assertNotIn("urllib", body)
        self.assertNotIn("webbrowser", body)                             # l'adresse est copiee, jamais ouverte
        self.assertIn('("Report compatibility \u2197", self.show_report, False)', src)


if __name__ == "__main__":
    unittest.main()
