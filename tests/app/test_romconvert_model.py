"""Interface 1Screen Convert (labo ROMCONVERT) : modele d'ecran anglais, sans aucune fenetre."""

import pathlib
import types
import unittest

from osc import service
from osc.app import __main__ as app_main
from osc.app import controller as ctl
from osc.app import gui3
from osc.app import romconvert_model as rc

from .support import AppCase, synthetic_registry

ALLOWED_ACCENTED = ("Pokémon", "Pokégear", "—", "×", "…", "·")


def make(**kw):
    return ctl.Controller(registry_factory=synthetic_registry, run_inline=True, include_synthetic=True, **kw)


def strings(model):
    out = []

    def walk(value):
        if isinstance(value, str):
            out.append(value)
        elif isinstance(value, (tuple, list)):
            for v in value:
                walk(v)
        elif isinstance(value, rc.Check):
            out.append(value.label)
    for field in rc.Model.__dataclass_fields__:
        walk(getattr(model, field))
    return out


class Tables(unittest.TestCase):
    def test_every_engine_step_and_code_has_an_english_text(self):
        self.assertEqual(set(rc.STEPS_EN), set(service.STEP_LABELS))
        self.assertEqual(set(rc.EXPLAIN_EN), set(service.EXPLANATIONS))

    def test_groups_cover_the_16_real_checks_in_order(self):
        spans = [(a, b) for _name, a, b in rc.GROUPS]
        self.assertEqual(spans, [(0, 4), (4, 7), (7, 13), (13, 16)])
        self.assertEqual(len(service.STEPS), 16)

    def test_engine_sentences_map_back_to_english(self):
        for code in ("OUTPUT_EXISTS", "DEST_NOT_WRITABLE", "NAME_EXTENSION", "OUTPUT_IS_INPUT"):
            self.assertEqual(rc.readiness_en(service.explain(code)), rc.EXPLAIN_EN[code])
        self.assertEqual(rc.readiness_en("Pret a convertir."), "Ready to convert.")
        self.assertEqual(rc.readiness_en("texte libre inconnu"), rc.GENERIC_EN)   # rien n'est invente

    def test_unknown_code_is_never_invented(self):
        self.assertEqual(rc.explain("CODE_INCONNU"), rc.GENERIC_EN)
        self.assertEqual(rc.explain(None), rc.GENERIC_EN)

    def test_sizes_and_games(self):
        self.assertEqual(rc.size_text(134217728), "128 MiB")
        self.assertEqual(rc.size_text(4096), "4,096 bytes")
        self.assertEqual(rc.game_names("Pokemon Version Or HeartGold (France)")[0], "Pokémon HeartGold")
        self.assertEqual(rc.game_names("Jeu inconnu")[0], "Jeu inconnu")         # nom brut, jamais invente


class Screens(AppCase):
    def assertEnglish(self, model):
        user_data = {model.filename, model.folder, model.status_rest, model.game[0]} - {None}
        for text in strings(model):
            if any(u and u in text for u in user_data):        # noms de fichiers de l'utilisateur : donnees, pas texte
                continue
            bare = text
            for word in ALLOWED_ACCENTED:
                bare = bare.replace(word, "")
            self.assertFalse(any(ch in bare for ch in "éèàçêôûùÉ"), text)

    def test_home(self):
        m = rc.build(make())
        self.assertEqual(m.screen, "home")
        self.assertEqual(m.verdict[0], "idle")
        self.assertFalse(m.primary[2])
        self.assertIsNone(m.secondary)                       # le choix se fait dans la zone de depot
        self.assertEqual({k.state for k in m.checks}, {"attente"})
        self.assertEqual(m.done, 0)
        self.assertEnglish(m)

    def test_refused_file_says_nothing_was_written(self):
        bad = self.src_dir / "pas une rom.nds"
        bad.write_bytes(b"\0" * 4096)
        c = make()
        c.choose_rom(bad)
        m = rc.build(c)
        self.assertEqual(m.screen, "refused")
        self.assertEqual(m.verdict[:2], ("err", "Not compatible"))
        self.assertFalse(m.output_editable)
        self.assertIn("No file created", m.safe_note)
        self.assertFalse(m.primary[2])
        self.assertEnglish(m)
        self.assertEqual(self.nds_in_dest(), [])

    def test_ready_then_done_with_the_real_16_checks(self):
        c = make(reports_root=self.reports)
        c.choose_rom(self.rom)
        c.set_directory(self.dest)
        m = rc.build(c)
        self.assertEqual(m.screen, "ready")
        self.assertEqual(m.verdict[:2], ("ok", "Compatible"))
        self.assertTrue(m.output_editable)
        self.assertEqual(m.folder, str(self.dest))
        if m.needs_confirm:                                  # sortie experimentale : la confirmation est exigee
            self.assertFalse(m.primary[2])
            self.assertEqual(m.problem, "Experimental output: tick the confirmation.")
            c.set_confirmed(True)
            m = rc.build(c)
        self.assertTrue(m.primary[2])
        self.assertIsNone(m.problem)
        self.assertEnglish(m)
        self.assertTrue(c.start())
        m = rc.build(c)
        self.assertEqual(m.screen, "done")
        self.assertEqual(m.done, 16)
        self.assertEqual({k.state for k in m.checks}, {"ok"})
        self.assertEqual(m.primary[1], "open_folder")
        self.assertTrue(m.output_created)
        self.assertFalse(m.output_editable)                  # plus rien a modifier une fois le fichier ecrit
        self.assertEqual(m.filename, c.result.output_path.name)
        self.assertEqual(m.arrow_progress, 1.0)
        self.assertEnglish(m)
        self.assertOriginalsIntact()

    def test_converting_locks_the_output_and_offers_cancel(self):
        c = make(reports_root=self.reports)
        c.choose_rom(self.rom)
        c.set_directory(self.dest)
        c.state = "EN_COURS"                                 # etat observe pendant le fil de travail
        c.steps = {name: "ok" for name, _ in service.STEPS[:11]}
        m = rc.build(c)
        self.assertEqual(m.screen, "converting")
        self.assertEqual(m.done, 11)
        self.assertEqual(m.checks[11].state, "en_cours")
        self.assertEqual(m.check_line, "Check 12 · Reference fingerprint")
        self.assertFalse(m.output_editable)
        self.assertEqual(m.secondary[:2], ("Cancel", "cancel"))
        self.assertFalse(m.primary[2])
        c.cancel.set()
        m = rc.build(c)
        self.assertIn("Cancelling", m.check_line)
        self.assertFalse(m.secondary[2])                     # une seule demande d'annulation


class Failures(unittest.TestCase):
    def fake(self, code, steps):
        choice = types.SimpleNamespace(name="crossover-x7", status="PARTIALLY_SUPPORTED", experimental=False,
                                       demonstrated=("x",), limitations=("y",))
        inspection = types.SimpleNamespace(supported=True, game="Pokemon Version Or HeartGold (France)",
                                           profile_id="IPKF-f0901656", size=134217728,
                                           path=pathlib.Path("C:/rom/hg.nds"), game_code="IPKF", region="FRA")
        result = types.SimpleNamespace(ok=False, code=code, output_path=None, report_path=pathlib.Path("r.json"))
        return types.SimpleNamespace(state="ECHEC", inspection=inspection, choice=choice, result=result, refusal=None,
                                     steps=steps, directory=pathlib.Path("C:/out"), filename="hg-x7.nds",
                                     confirmed=False, needs_confirmation=False, cancel=types.SimpleNamespace(
                                         is_set=lambda: False), can_start=False, readiness=lambda: (False, ""))

    def test_failure_names_the_failed_check_and_never_claims_a_file(self):
        steps = {name: "ok" for name, _ in service.STEPS[:8]}
        steps[service.STEPS[8][0]] = "echec"
        m = rc.build(self.fake("OUTPUT_INVALID", steps))
        self.assertEqual(m.screen, "failed")
        self.assertEqual(m.check_line, "Stopped at check 9: " + rc.EXPLAIN_EN["OUTPUT_INVALID"])
        self.assertEqual(m.check_badge, ("err", "Error"))
        self.assertFalse(m.output_created)
        self.assertIn("No file published", m.safe_note)
        self.assertTrue(m.report_available)

    def test_cancellation_is_not_shown_as_an_error(self):
        m = rc.build(self.fake("INTERRUPTED", {name: "ok" for name, _ in service.STEPS[:5]}))
        self.assertEqual(m.title, "Conversion cancelled")
        self.assertEqual(m.check_badge, ("idle", "Cancelled"))

    def test_hg_x7_summary_matches_the_catalogue_points_only(self):
        c = self.fake("INTERRUPTED", {})
        c.state, c.result = "ROM_OK", None
        m = rc.build(c)
        self.assertEqual(m.support, ("warn", "Partial"))
        self.assertEqual([t for _k, t in m.features], [t for _k, t in rc.FEATURES_EN["crossover-x7"]])
        self.assertTrue(m.notes_available)                   # les notes completes du catalogue restent lisibles

    def test_experimental_output_is_flagged_not_hidden(self):
        c = self.fake("INTERRUPTED", {})
        c.state, c.result = "ROM_OK", None
        c.choice.experimental, c.choice.status, c.needs_confirmation = True, "EXPERIMENTAL", True
        m = rc.build(c)
        self.assertEqual(m.support, ("warn", "Experimental"))
        self.assertEqual(m.features, rc.FEATURES_EXPERIMENTAL)
        self.assertTrue(m.needs_confirm)


class Launcher(unittest.TestCase):
    def test_rom_convert_is_the_lab_default_and_old_windows_remain(self):
        p = app_main.build_parser()
        self.assertEqual(p.parse_args([]).interface, "lanceur")
        self.assertEqual(p.parse_args(["--interface", "romconvert"]).interface, "romconvert")
        self.assertEqual(p.parse_args(["--interface", "moderne"]).interface, "moderne")
        self.assertEqual(p.parse_args(["--interface", "classique"]).interface, "classique")

    def test_drawing_helpers_without_a_window(self):
        self.assertEqual(gui3.blend("#000000", "#ffffff", 0.5), "#808080")
        self.assertEqual(gui3.blend("#1f232b", "#1f232b", 0.3), "#1f232b")

    def test_mac_launcher_is_a_plain_script_in_the_package(self):
        import importlib.util
        root = pathlib.Path(__file__).resolve().parents[2] / "portable"
        spec = importlib.util.spec_from_file_location("paquet_rc", root / "construire_paquet.py")
        paquet = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(paquet)
        script = (root / "1Screen-Convert.command").read_bytes()
        self.assertTrue(script.startswith(b"#!/bin/bash" + bytes([10])))
        self.assertNotIn(bytes([13]), script)                # fins de ligne Unix, sinon bash refuse
        self.assertIn(b'-B -I "$DIR/lancer.py"', script)
        self.assertIn(".command", paquet.TEXT_EXT)

    def test_linux_launcher_is_a_plain_executable_script_in_the_package(self):
        import importlib.util
        import io
        import zipfile
        root = pathlib.Path(__file__).resolve().parents[2] / "portable"
        spec = importlib.util.spec_from_file_location("paquet_rc5", root / "construire_paquet.py")
        paquet = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(paquet)
        script = (root / "1Screen-Convert.sh").read_bytes()
        self.assertTrue(script.startswith(b"#!/bin/sh" + bytes([10])))
        self.assertNotIn(bytes([13]), script)
        self.assertIn(b'-B -I "$DIR/lancer.py"', script)
        self.assertIn(".sh", paquet.TEXT_EXT)
        z = zipfile.ZipFile(io.BytesIO(paquet.archive({"1Screen-Convert.sh": script, "README.md": b"x"})))
        modes = {i.filename.split("/", 1)[1]: i.external_attr >> 16 for i in z.infolist()}
        self.assertEqual(modes, {"1Screen-Convert.sh": 0o755, "README.md": 0o644})

    def test_paths_open_only_where_no_program_is_launched(self):
        self.assertEqual(gui3.can_open_paths(), hasattr(__import__("os"), "startfile"))

    def test_logo_is_embedded_png(self):
        import base64
        from osc.app.logo_data import LOGO_PNG
        for width, parts in LOGO_PNG.items():
            self.assertTrue(base64.b64decode("".join(parts)).startswith(b"\x89PNG"), width)


if __name__ == "__main__":
    unittest.main()
