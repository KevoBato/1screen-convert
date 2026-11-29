"""Service V2 : regressions des defauts E, F, H, I, I-bis, K, L, M et N demontres sur MACRO-03.

Fixture synthetique seulement (le dump reel est dans test_real_dump_v2). Les dossiers non inscriptibles sont
de vrais dossiers jetables munis d'une ACL de refus, retiree en fin de test.
"""

import dataclasses
import pathlib
import re
import shutil
import tempfile
import unittest
from unittest import mock

from osc import pipeline, report, service, vendor
from osc.errors import Refusal, RegistryError
from osc.registry import Registry

from ..app.support import AppCase, synthetic_registry
from .support import WINDOWS, write_denied

ENGINE = pathlib.Path(service.__file__).resolve().parents[1]


def as_default(inspection, name):
    """Analyse telle qu'un AUTRE catalogue l'aurait rendue : `name` y etait la sortie par defaut. Le registre
    refuse une sortie par defaut sur un profil synthetique ; le cas reel (x7) est dans test_real_dump_v2."""
    outputs = tuple(dataclasses.replace(o, default=(o.name == name)) for o in inspection.outputs)
    return dataclasses.replace(inspection, outputs=outputs)


class Base(AppCase):
    def setUp(self):
        super().setUp()
        self.inspection = service.inspect(self.rom, synthetic_registry(), include_synthetic=True)

    def run_it(self, output="synth-beta", name="sortie.nds", inspection=None, registry=None, directory=None,
               reports=None, **kw):
        return service.run(inspection or self.inspection, output, directory or self.dest, name,
                           experimental_confirmed=True, registry=registry or synthetic_registry(),
                           reports_root=reports or self.reports, **kw)

    def assertNothingTransformed(self, result, seen):
        self.assertNotIn("transform", [c for c, _s in seen])
        self.assertNotIn("stage_trace", [c["check"] for c in result.checks])
        self.assertEqual(self.nds_in_dest(), [])


class Binding(Base):
    """Defaut F : la sortie produite est toujours la sortie choisie, la ROM convertie toujours la ROM analysee."""

    def test_a_catalogue_change_after_inspection_is_refused_before_any_transform(self):
        inspection = as_default(self.inspection, "synth-beta")
        seen = []
        # Le catalogue courant n'a plus cette sortie par defaut : sans liaison, la sortie de base serait produite.
        result = self.run_it("synth-beta", inspection=inspection, listener=lambda c, s, d: seen.append((c, s)))
        self.assertEqual(result.code, "OUTPUT_CHANGED_SINCE_INSPECTION")
        self.assertFalse(result.ok)
        self.assertNothingTransformed(result, seen)
        self.assertTrue(result.report_path.is_file())
        self.assertEqual(result.checks[-1]["check"], "inspection_binding")
        self.assertOriginalsIntact()

    def test_an_explicit_choice_is_converted_normally(self):
        result = self.run_it("synth-beta")
        self.assertTrue(result.ok, result.code)
        self.assertEqual(result.output_sha256, "9cac27954cfe3a633f9939f0cac6ca2cf7aa527c937d0ead013d32b2202cc35c")

    def test_a_stale_inspection_of_another_file_is_refused(self):
        stale = dataclasses.replace(self.inspection, sha256="0" * 64)
        seen = []
        result = self.run_it(inspection=stale, listener=lambda c, s, d: seen.append((c, s)))
        self.assertEqual(result.code, "INPUT_CHANGED_SINCE_INSPECTION")
        self.assertNothingTransformed(result, seen)

    def test_a_replaced_file_is_never_converted(self):
        self.rom.write_bytes(b"\0" * 32768)               # fichier remplace apres l'analyse
        result = self.run_it()
        self.assertFalse(result.ok)
        self.assertEqual(self.nds_in_dest(), [])

    def test_on_success_the_checks_are_exactly_the_pipeline_checks(self):
        result = self.run_it()
        self.assertTrue(result.ok)
        self.assertEqual([c["check"] for c in result.checks],
                         [n for n, _l in service.STEPS if n != "transform"])


class NeverRaises(Base):
    """Defauts E et I-bis : run rend toujours un resultat, retire ce qu'il a publie, ecrit un rapport."""

    def test_an_unreadable_published_output_is_withdrawn_and_reported(self):
        with mock.patch.object(service, "_sha256", side_effect=PermissionError(13, "acces refuse")):
            result = self.run_it()
        self.assertEqual(result.code, "VERIFY_FAILED")
        self.assertIsNone(result.output_path)
        self.assertEqual(self.nds_in_dest(), [])
        self.assertTrue(result.report_path.is_file())

    def test_an_access_error_while_checking_the_destination_is_a_refusal(self):
        # check_destination est appele a chaque rafraichissement de la fenetre : il ne doit lever qu'un Refusal.
        with mock.patch.object(pathlib.Path, "exists", side_effect=PermissionError(13, "acces refuse")):
            with self.assertRaises(Refusal) as e:
                service.check_destination(self.dest, "x.nds", self.rom)
        self.assertEqual(e.exception.code, "DEST_NOT_WRITABLE")

    def test_an_unexpected_error_outside_the_pipeline_is_contained(self):
        with mock.patch.object(service, "_temp_files", side_effect=[set(), RuntimeError("imprevu")]):
            result = self.run_it()
        self.assertEqual(result.code, "UNEXPECTED_ERROR")         # publie puis retire : rien ne reste
        self.assertEqual(self.nds_in_dest(), [])
        self.assertTrue(result.report_path.is_file())
        with mock.patch.object(pipeline, "convert", side_effect=RuntimeError("imprevu")):
            result = self.run_it(name="b.nds")
        self.assertEqual(result.code, "UNEXPECTED_ERROR")
        self.assertTrue(result.report_path.is_file())

    def test_a_temp_listing_error_during_cleanup_does_not_mask_the_result(self):
        real = service._temp_files
        calls = []

        def flaky(directory, name):
            calls.append(1)
            if len(calls) > 1:
                raise PermissionError(13, "acces refuse")
            return real(directory, name)
        with mock.patch.object(service, "_temp_files", flaky):
            result = self.run_it()
        self.assertTrue(result.ok, result.code)


@unittest.skipUnless(WINDOWS, "ACL Windows")
class Permissions(Base):
    """Defauts H, I et I-bis : refus clairs AVANT la transformation."""

    def test_an_unwritable_destination_is_refused_before_the_transform(self):
        seen = []
        with write_denied(self.dest):
            result = self.run_it(listener=lambda c, s, d: seen.append((c, s)))
        self.assertEqual(result.code, "DEST_NOT_WRITABLE")
        self.assertNothingTransformed(result, seen)
        self.assertTrue(result.report_path.is_file())

    def test_an_unreadable_destination_is_a_clear_refusal(self):
        with write_denied(self.dest, "W"):
            result = self.run_it()
        self.assertEqual(result.code, "DEST_NOT_WRITABLE")
        self.assertTrue(result.report_path.is_file())

    def test_an_unwritable_reports_folder_is_refused_before_the_transform(self):
        self.reports.mkdir()
        seen = []
        with write_denied(self.reports):
            result = self.run_it(listener=lambda c, s, d: seen.append((c, s)))
        self.assertEqual(result.code, "REPORTS_UNWRITABLE")
        self.assertIsNone(result.report_path)
        self.assertNothingTransformed(result, seen)

    def test_the_write_probe_leaves_nothing(self):
        before = sorted(p.name for p in self.dest.iterdir())
        service.check_writable(self.dest)
        service.check_reports(self.reports)
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()), before)
        self.assertEqual(list(self.reports.iterdir()), [])


class Catalogue(AppCase):
    """Defaut K : un catalogue illisible est un refus clair, jamais une trace."""

    def test_inspect_refuses_clearly(self):
        with mock.patch.object(Registry, "load", side_effect=RegistryError("x.toml : illisible")):
            with self.assertRaises(Refusal) as e:
                service.inspect(self.rom)
        self.assertEqual(e.exception.code, "REGISTRY_INVALID")
        self.assertNotIn("x.toml", e.exception.message)

    def test_a_really_corrupted_file_is_a_registry_error(self):
        with tempfile.TemporaryDirectory() as d:
            copy = pathlib.Path(d) / "p"
            shutil.copytree(ENGINE / "profiles", copy)
            with (copy / "IPKF-f0901656.toml").open("a", encoding="utf-8") as f:
                f.write("\n[[[ corrompu\n")
            with self.assertRaises(RegistryError):
                Registry.load(copy)


class Privacy(unittest.TestCase):
    """Defaut L : aucun message destine aux rapports ne cite un chemin absolu."""

    def test_a_missing_vendor_manifest_is_named_without_its_path(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d) / "1screenhgss"
            shutil.copytree(vendor.VENDOR_ROOT, root)
            (root / "MANIFEST.sha256").unlink()
            with self.assertRaises(Refusal) as e:
                vendor.verify(root)
        self.assertEqual(e.exception.code, "VENDOR_ALTERED")
        self.assertIsNone(re.search(r"[A-Za-z]:[\\/]", e.exception.message))
        self.assertNotIn(d, e.exception.message)

    def test_no_message_of_the_engine_formats_a_full_path(self):
        suspicious = re.compile(r'(Refusal|EngineFailure)\([^)]*\{(manifest|root|path|directory|target)\}')
        for p in (ENGINE / "osc").rglob("*.py"):
            self.assertIsNone(suspicious.search(p.read_text(encoding="utf-8")), p.name)


class Texts(unittest.TestCase):
    """Defaut N et durcissement M."""

    def test_every_code_of_the_engine_has_an_explanation(self):
        codes = set()
        for p in (ENGINE / "osc").rglob("*.py"):
            text = p.read_text(encoding="utf-8")
            codes |= set(re.findall(r'(?:Refusal|EngineFailure)\(\s*"([A-Z][A-Z0-9_]+)"', text))
            codes |= set(re.findall(r'Decision\([^,]+,\s*"([A-Z][A-Z0-9_]+)"', text))
        codes.discard("PROFILE_MATCH")
        self.assertGreater(len(codes), 40)
        self.assertEqual(sorted(c for c in codes if c not in service.EXPLANATIONS), [])

    def test_the_historical_explanations_are_kept_word_for_word(self):
        # Les 42 explications de MACRO-03 restent exactes : aucune n'a ete reecrite.
        self.assertEqual(service.explain("OUTPUT_EXISTS"),
                         "Un fichier porte deja ce nom : il ne sera jamais ecrase. Choisissez un autre nom.")
        self.assertEqual(len(service.EXPLANATIONS), 42 + 5 + 4 + 2)      # MULTI-JEUX : GENERIC_MATCH, GENERIC_HGSS_FAILED

    def test_all_documented_reserved_names_are_refused(self):
        for name in ("CON .nds", "NUL .nds", "AUX..nds", "COM0.nds", "LPT0.nds", "COM¹.nds", "LPT³.nds",
                     "CONIN$.nds", "conout$.nds", "Com9 .x.nds"):
            with self.assertRaises(Refusal, msg=name) as e:
                service.check_name(name)
            self.assertEqual(e.exception.code, "NAME_INVALID", name)
        for name in ("CONSOLE.nds", "COM10.nds", "auxiliaire.nds", "Ma sortie é 漢字.nds"):
            self.assertEqual(service.check_name(name), name)


if __name__ == "__main__":
    unittest.main()
