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
        s = json.loads((ROOT / "compat" / "compatibility-schema.json").read_text(encoding="utf-8"))
        self.assertEqual(s["properties"]["schema_version"]["const"], c.SCHEMA_VERSION)
        self.assertEqual(s["$defs"]["status"]["enum"], list(c.STATUSES))
        self.assertEqual(s["$defs"]["check"]["enum"], list(c.CHECK_VALUES))
        self.assertEqual(set(s["$defs"]["entry"]["properties"]["battles"]["properties"]), set(c.BATTLE_KINDS))
        for key in c.CHECKS:
            self.assertEqual(s["$defs"]["entry"]["properties"][key]["$ref"], "#/$defs/check", key)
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


class Workflow(unittest.TestCase):
    """Mission FINAL-PRODUCT-CLOSURE : chaque signalement distingue conversion, demarrage, exploration, menus,
    combats simple / double / triple / rotatif, sauvegarde, bugs, version du romhack et du convertisseur."""

    def test_every_dimension_is_in_entry_form_and_text(self):
        form = (ROOT / ".github" / "ISSUE_TEMPLATE" / "compatibility.yml").read_text(encoding="utf-8")
        for key in c.CHECKS + ("battles", "bugs", "romhack", "converter"):
            self.assertIn(f"id: {key}", form, key)
        for kind in c.BATTLE_KINDS:
            self.assertIn(f"- label: {kind.capitalize()} battles", form, kind)
        e = c.draft_report(None, None, "2.1.0-rc.4", romhack="Some Hack", romhack_version="1.2")
        self.assertEqual(set(c.CHECKS) - set(e), set())
        text = c.issue_text(e)
        for label in ("Conversion", "Boots", "Exploration", "Menus", "Battles", "Save and reload", "Bugs seen",
                      "Romhack: Some Hack 1.2", "Converter version: 2.1.0-rc.4"):
            self.assertIn(label, text)

    def test_internal_and_community_are_kept_apart(self):
        d = c.load_db()
        self.assertTrue(all(e["source"] == "internal" for e in d["internal"]))
        self.assertTrue(all(e["status"] != "VERIFIED" for e in d["community"]))
        verified = [e for e in d["internal"] if e["status"] == "VERIFIED"]
        self.assertTrue(all(e["evidence"] in ("maintainer_reproduced", "emulator_session") for e in verified))

    def test_bad_check_values_refused(self):
        for key in c.CHECKS:
            with self.assertRaises(c.ReportError, msg=key):
                c.validate_entry(entry(**{key: "works"}))
            c.validate_entry(entry(**{key: "partial"}))

    def test_public_table(self):
        d = c.load_db()
        table = c.table_markdown(d)
        lines = table.strip().splitlines()
        self.assertEqual(len(lines), 2 + len(d["internal"]) + len(d["community"]))
        self.assertTrue(all(line.count("|") == 15 for line in lines))
        self.assertIn("| internal | Platinum (CPUF) |", table)
        self.assertIsNone(c.find_private(table))

    def test_save_and_exploration_are_checked_values(self):
        self.assertEqual(c.CHECKS, ("converts", "boots", "exploration", "menus", "save"))
        for key in ("save", "exploration"):
            with self.assertRaises(c.ReportError, msg=key):
                c.validate_entry(entry(**{key: "ok"}))

    def test_public_table_lists_community_reports_apart(self):
        d = {"internal": [entry(id="i1", source="internal", status="VERIFIED")],
             "community": [entry(id="c1", romhack="Some Hack", romhack_version="2.0")]}
        lines = c.table_markdown(d).strip().splitlines()
        self.assertEqual(len(lines), 4)
        self.assertTrue(lines[2].startswith("| internal |"))
        self.assertTrue(lines[3].startswith("| community | Platinum (CPUF) | Some Hack 2.0 | BOOTS |"))

    def test_contribution_guide_and_moderation_rules_exist(self):
        guide = (ROOT / "compat" / "CONTRIBUTING.md").read_text(encoding="utf-8")
        rules = (ROOT / "compat" / "MODERATION.md").read_text(encoding="utf-8")
        for s in c.STATUSES:
            self.assertIn(f"`{s}`", guide)
        self.assertIn("never `VERIFIED`", guide)
        self.assertIn("Never ask a reporter for their ROM or save", rules)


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
