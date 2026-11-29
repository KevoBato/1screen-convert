"""Application V2 : regressions des defauts G (fenetre figee), H/I cote interface, K cote controleur ;
version, diagnostic sans trace, absence de tkinter, preferences. Vue construite sur un FAUX module graphique."""

import builtins
import io
import os
import pathlib
import unittest
from unittest import mock

from osc.app import CANDIDATE_ID, controller as ctl, gui, headless, paths, prefs
from osc.app import __main__ as app_main
from osc.errors import RegistryError
from osc.registry import Registry

from ..app.support import AppCase, synthetic_registry
from ..app.test_gui_mock import FakeRoot, FakeTk, FakeTtk
from .support import WINDOWS, write_denied


class BrokenPrefs:
    def update(self, **_):
        raise PermissionError(13, "acces refuse")


def make(**kw):
    return ctl.Controller(registry_factory=synthetic_registry, include_synthetic=True, **kw)


class Window(AppCase):
    def view(self, c):
        root = FakeRoot()
        return root, gui.TkView(root, FakeTk, FakeTtk, None, c)

    def test_g_a_preference_failure_never_freezes_the_window(self):
        c = make(reports_root=self.reports, prefs=BrokenPrefs())
        root, view = self.view(c)
        c.choose_rom(self.rom)
        c.set_confirmed(True)
        c.set_directory(self.dest)
        self.assertTrue(c.start())
        c.worker.join(120)
        before = len(root.scheduled)
        view._tick()
        self.assertEqual(len(root.scheduled), before + 1)            # la boucle continue
        self.assertEqual(c.state, "TERMINEE")
        self.assertTrue(view.status.options["text"].startswith("Termine"))
        self.assertTrue(any("Preferences non enregistrees" in line for line in c.journal))

    def test_g_the_loop_is_rescheduled_even_if_polling_fails(self):
        c = make(reports_root=self.reports)
        root, view = self.view(c)
        before = len(root.scheduled)
        with mock.patch.object(c, "poll", side_effect=RuntimeError("imprevu")):
            view._tick()
        self.assertEqual(len(root.scheduled), before + 1)
        self.assertIn("Erreur d'affichage", c.journal[-1])

    def test_the_title_shows_the_candidate(self):
        root, _view = self.view(make(reports_root=self.reports))
        self.assertIn(CANDIDATE_ID, root.titles[-1])


class Controller(AppCase):
    def test_k_a_catalogue_error_is_a_refusal_not_a_crash(self):
        c = ctl.Controller(reports_root=self.reports)
        with mock.patch.object(Registry, "load", side_effect=RegistryError("x")):
            c.choose_rom(self.rom)
        self.assertEqual(c.state, "REFUSEE")
        self.assertEqual(c.refusal[0], "REGISTRY_INVALID")
        self.assertFalse(c.can_start)

    def test_an_unexpected_error_at_rom_choice_is_a_refusal(self):
        c = make(reports_root=self.reports)
        with mock.patch("osc.service.inspect", side_effect=RuntimeError("imprevu")):
            c.choose_rom(self.rom)
        self.assertEqual((c.state, c.refusal[0]), ("REFUSEE", "UNEXPECTED_ERROR"))

    @unittest.skipUnless(WINDOWS, "ACL Windows")
    def test_i_an_unwritable_destination_disables_convert(self):
        c = make(reports_root=self.reports)
        c.choose_rom(self.rom)
        c.set_confirmed(True)
        with write_denied(self.dest):
            c.set_directory(self.dest)
        ready, reason = c.readiness()
        self.assertFalse(ready)
        self.assertIn("ecriture", reason)
        self.assertFalse(c.start())
        self.assertEqual(self.nds_in_dest(), [])

    @unittest.skipUnless(WINDOWS, "ACL Windows")
    def test_h_an_unwritable_reports_folder_disables_convert(self):
        self.reports.mkdir()
        c = make(reports_root=self.reports)
        c.choose_rom(self.rom)
        c.set_confirmed(True)
        c.set_directory(self.dest)
        with write_denied(self.reports):
            ready, reason = c.readiness()
        self.assertFalse(ready)
        self.assertIn("rapports", reason)

    def test_x7_like_default_choice_is_kept_through_the_conversion(self):
        c = make(reports_root=self.reports)
        c.choose_rom(self.rom)
        chosen = c.choice.name
        c.set_confirmed(True)
        c.set_directory(self.dest)
        c.run_inline = True
        c.start()
        self.assertTrue(c.result.ok)
        self.assertEqual(c.choice.name, chosen)
        self.assertTrue(c.result.output_path.name.endswith(f"-{chosen}.nds"))


class Headless(AppCase):
    def test_the_diagnostic_gives_the_version_and_leaves_nothing(self):
        data = self.tmp / "donnees"
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"OSC_DATA_DIR": str(data)}):
            code = headless.diagnostic(out)
        text = out.getvalue()
        self.assertIn(CANDIDATE_ID, text)
        self.assertIn("[OK] Dossier de donnees", text)
        self.assertIn("Reseau : aucun", text)
        self.assertFalse(data.exists())
        self.assertIn(code, (0, 1))

    def test_reports_of_the_app_go_to_its_data_folder(self):
        data = self.tmp / "donnees"
        with mock.patch.dict(os.environ, {"OSC_DATA_DIR": str(data)}):
            self.assertEqual(paths.reports_dir(), data / "rapports")
            code = headless.convertir(self.rom, self.dest, out=io.StringIO())
        self.assertEqual(code, 2)                       # fixture refusee par le catalogue livre
        self.assertEqual(self.nds_in_dest(), [])

    def test_version_flag(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.assertEqual(app_main.main(["--version"]), 0)
        self.assertIn("2.0.0-rc.2", out.getvalue())

    def test_without_tkinter_the_window_is_not_opened_and_the_code_is_9(self):
        real_import = builtins.__import__

        def no_tk(name, *a, **k):
            if name == "tkinter" or name.startswith("tkinter."):
                raise ImportError("tkinter absent (simulation)")
            return real_import(name, *a, **k)
        with mock.patch.object(gui, "main", side_effect=AssertionError("fenetre ouverte")), \
                mock.patch.object(builtins, "__import__", no_tk), mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(app_main.main([]), 9)


class Preferences(AppCase):
    def test_a_failed_write_leaves_no_temporary_file_and_keeps_the_old_values(self):
        folder = self.tmp / "donnees"
        p = prefs.Preferences(folder)
        p.update(derniere_sortie="crossover-x7")
        with mock.patch("os.replace", side_effect=PermissionError(13, "acces refuse")):
            with self.assertRaises(PermissionError):
                p.update(derniere_sortie="crossover-x8")
        self.assertEqual(p.get("derniere_sortie"), "crossover-x7")
        self.assertEqual(sorted(x.name for x in folder.iterdir()), ["preferences.json"])

    def test_unknown_keys_written_by_a_newer_version_are_ignored(self):
        folder = self.tmp / "donnees"
        folder.mkdir()
        (folder / "preferences.json").write_text('{"derniere_sortie": "crossover-x7", "nouvelle_cle": 3}',
                                                 encoding="utf-8")
        self.assertEqual(prefs.Preferences(folder).values, {"derniere_sortie": "crossover-x7"})


if __name__ == "__main__":
    unittest.main()
