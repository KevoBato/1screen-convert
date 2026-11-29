"""Controleur du parcours : etats, textes, garde-fous, sans aucune fenetre."""

import threading
from unittest import mock

from osc import service
from osc.app import controller as ctl
from osc.app.prefs import Preferences

from .support import AppCase, synthetic_registry


def make(run_inline=True, **kw):
    return ctl.Controller(registry_factory=synthetic_registry, run_inline=run_inline, include_synthetic=True, **kw)


class Journey(AppCase):
    def test_the_empty_state_asks_for_a_rom(self):
        c = make()
        self.assertEqual(c.state, "VIDE")
        self.assertFalse(c.can_start)
        self.assertIn("Choisissez une ROM", c.status_text())

    def test_an_unsupported_rom_is_explained_and_blocks_everything(self):
        c = ctl.Controller(run_inline=True)
        c.choose_rom(self.rom)
        self.assertEqual(c.state, "REFUSEE")
        self.assertIn("pas reconnu", c.status_text())
        self.assertEqual(c.output_rows(), [])
        c.set_directory(self.dest)
        self.assertFalse(c.start())
        self.assertEqual(self.nds_in_dest(), [])

    def test_the_full_journey(self):
        c = make(reports_root=self.reports)
        c.choose_rom(self.rom)
        self.assertEqual(c.state, "ROM_OK")
        self.assertEqual(c.choice.name, "synthetique-base")
        self.assertTrue(c.filename.endswith("-synthetique-base.nds"))
        self.assertIn("EXPERIMENTALE", c.limitation_text())
        self.assertIn("Validation globale du produit : NON.", c.limitation_text())
        c.select_output("synth-beta")
        c.set_directory(self.dest)
        self.assertFalse(c.can_start)                       # confirmation experimentale manquante
        self.assertIn("cochez", c.status_text())
        c.set_confirmed(True)
        self.assertTrue(c.can_start)
        self.assertTrue(c.start())
        self.assertEqual(c.state, "TERMINEE")
        self.assertTrue(all(row.startswith("[OK]") for row in c.step_rows()))
        self.assertTrue(c.result.verified)
        self.assertTrue(any(line.startswith("Termine") for line in c.journal))
        self.assertOriginalsIntact()

    def test_nothing_starts_without_the_explicit_action(self):
        with mock.patch.object(service, "run") as run:
            c = make()
            c.choose_rom(self.rom)
            c.select_output("synth-beta")
            c.set_directory(self.dest)
            c.set_confirmed(True)
            c.poll()
        run.assert_not_called()

    def test_an_unsafe_name_blocks_the_start(self):
        c = make()
        c.choose_rom(self.rom)
        c.set_directory(self.dest)
        c.set_confirmed(True)
        c.set_filename("..\\evasion.nds")
        self.assertFalse(c.can_start)
        self.assertFalse(c.start())
        c.set_filename("CON.nds")
        self.assertFalse(c.start())
        self.assertEqual(self.nds_in_dest(), [])

    def test_lab_candidates_are_not_selectable(self):
        c = make()
        c.choose_rom(self.rom)
        c.select_output("LAB-M01-GUARD")
        self.assertEqual(c.choice.name, "synthetique-base")

    def test_changing_output_resets_the_confirmation(self):
        c = make()
        c.choose_rom(self.rom)
        c.set_confirmed(True)
        c.select_output("synth-beta")
        self.assertFalse(c.confirmed)

    def test_a_refused_conversion_is_reported_without_output(self):
        (self.dest / "pris.nds").write_bytes(b"x")
        c = make(reports_root=self.reports)
        c.choose_rom(self.rom)
        c.set_directory(self.dest)
        c.set_confirmed(True)
        c.set_filename("pris.nds")
        self.assertFalse(c.start())
        self.assertIn("ne sera jamais ecrase", c.status_text())


class Background(AppCase):
    def test_actions_are_frozen_while_running_and_cancel_is_honoured(self):
        release = threading.Event()

        def slow_run(inspection, output, directory, name, **kw):
            kw["listener"]("output_path", "ok", "")
            release.wait(5)
            self.assertTrue(kw["cancel"].is_set())
            return service.RunResult(False, "FAILED", "INTERRUPTED", "x", service.explain("INTERRUPTED"), None,
                                     "NONE", None, False, [], [], None, [])
        c = make(run_inline=False)
        c.choose_rom(self.rom)
        c.set_directory(self.dest)
        c.set_confirmed(True)
        with mock.patch.object(service, "run", slow_run):
            self.assertTrue(c.start())
            self.assertTrue(c.can_cancel)
            self.assertFalse(c.can_start)
            before = c.choice.name
            c.select_output("synth-beta")
            c.choose_rom(self.rom)
            self.assertEqual(c.choice.name, before)
            c.request_cancel()
            release.set()
            c.worker.join(5)
        c.poll()
        self.assertEqual(c.state, "ECHEC")
        self.assertIn("interrompue", c.status_text())
        self.assertEqual(c.steps["output_path"], "ok")


class Preferences_(AppCase):
    def test_only_non_sensitive_preferences_are_kept(self):
        prefs = Preferences(self.tmp / "donnees")
        c = make(reports_root=self.reports, prefs=prefs)
        c.choose_rom(self.rom)
        c.set_directory(self.dest)
        c.set_confirmed(True)
        c.start()
        text = (self.tmp / "donnees" / "preferences.json").read_text(encoding="utf-8")
        self.assertIn("synthetique-base", text)
        self.assertNotIn(str(self.dest.name), text)
        self.assertNotIn("\\", text)
        for bad in ({"derniere_sortie": "C:\\x"}, {"chemin": "x"}, {"journal_detaille": "oui"}):
            with self.assertRaises(ValueError):
                prefs.update(**bad)

    def test_a_tampered_file_is_ignored(self):
        folder = self.tmp / "donnees"
        folder.mkdir()
        (folder / "preferences.json").write_text('{"derniere_sortie": "../../x", "autre": 1, '
                                                 '"journal_detaille": true}', encoding="utf-8")
        self.assertEqual(Preferences(folder).values, {"journal_detaille": True})
        (folder / "preferences.json").write_text("{pas du json", encoding="utf-8")
        self.assertEqual(Preferences(folder).values, {})
