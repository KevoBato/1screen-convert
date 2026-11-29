"""Dump HeartGold autorise (copie privee, lue seulement) : x7 conserve, liaison, dossier portable reel.
Saute sans OSC_REAL_DUMP. Les sorties produites sont dans des dossiers jetables, effaces en fin de test."""

import hashlib
import json
import os
import pathlib
import re
import shutil
import sys
import unittest

from osc import service
from osc.registry import Registry

from .support import TempDir, WINDOWS, build_package, launch, ordinary_env, write_denied

DUMP = os.environ.get("OSC_REAL_DUMP")
X7 = "a558ec7e74e691a3609db9425d276aedecc7a809e9030dde8561a8ce6418542b"
ENGINE = pathlib.Path(service.__file__).resolve().parents[1]


def sha(path) -> str:
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


@unittest.skipUnless(DUMP, "OSC_REAL_DUMP absent : copie privee non disponible")
class RealDump(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dump = pathlib.Path(DUMP)
        cls.dump_sha = sha(cls.dump)
        cls.tmp = TempDir("Réel é 漢字")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        assert sha(cls.dump) == cls.dump_sha

    def folder(self, name):
        d = self.tmp.root / name
        d.mkdir(parents=True)
        return d

    def test_f_the_catalogue_update_case_is_refused_and_x7_never_silently_replaced(self):
        prof = self.folder("f") / "profils"
        shutil.copytree(ENGINE / "profiles", prof)
        p = prof / "IPKF-f0901656.toml"
        p.write_text(re.sub(r'(?m)^default_variant = "crossover-x7"\n', "", p.read_text(encoding="utf-8")),
                     encoding="utf-8")
        v = prof / "variants" / "IPKF-f0901656-crossover-x7.toml"
        v.write_text(v.read_text(encoding="utf-8").replace('status = "PARTIALLY_SUPPORTED"', 'status = "EXPERIMENTAL"'),
                     encoding="utf-8")
        inspection = service.inspect(self.dump)
        self.assertEqual(inspection.default.name, "crossover-x7")
        dest, seen = self.folder("f-dest"), []
        result = service.run(inspection, "crossover-x7", dest, "sortie.nds", registry=Registry.load(prof),
                             reports_root=self.tmp.root / "f-rapports", listener=lambda c, s, d: seen.append(c))
        self.assertEqual(result.code, "OUTPUT_CHANGED_SINCE_INSPECTION")
        self.assertNotIn("transform", seen)
        self.assertEqual(list(dest.iterdir()), [])

    def test_l_an_altered_component_is_explained_and_the_report_has_no_full_path(self):
        dest = self.folder("l-dest")
        manifest = ENGINE / "third_party" / "1screenhgss" / "MANIFEST.sha256"
        from osc import vendor
        original = vendor.verify

        def without_manifest(root=vendor.VENDOR_ROOT):
            copy = self.tmp.root / "l-vendor"
            if not copy.exists():
                shutil.copytree(root, copy)
                (copy / manifest.name).unlink()
            return original(copy)
        from unittest import mock
        with mock.patch.object(vendor, "verify", without_manifest):
            result = service.run(service.inspect(self.dump), "crossover-x7", dest, "s.nds",
                                 reports_root=self.tmp.root / "l-rapports")
        self.assertEqual(result.code, "VENDOR_ALTERED")
        self.assertIn("1ScreenHGSS", result.explanation)
        text = result.report_path.read_text(encoding="utf-8") + result.report_path.with_suffix(".txt").read_text(
            encoding="utf-8")
        self.assertIsNone(re.search(r"[A-Za-z]:\\\\", text))
        self.assertNotIn(str(self.tmp.root), text)

    @unittest.skipUnless(WINDOWS, "lanceur Windows")
    def test_the_package_converts_x7_in_a_unicode_folder_and_never_overwrites(self):
        pkg = build_package(self.folder("paquet"))
        out = self.folder("sorties é")
        env = ordinary_env(OSC_PYTHON=sys.executable)
        args = ("--convertir", self.dump, "--dossier", out, "--nom", "HG x7 é.nds")
        code, text = launch(pkg / "1Screen-Convert.cmd", args, env, pkg)
        self.assertEqual(code, 0, text)
        produced = out / "HG x7 é.nds"
        self.assertEqual(sha(produced), X7)
        reports = list((pkg / "donnees-locales" / "rapports").glob("*.json"))
        self.assertEqual(len(reports), 1)
        doc = json.loads(reports[0].read_text(encoding="utf-8"))
        self.assertEqual(doc["provenance"]["git_state"], "PACKAGED")
        self.assertNotIn(str(self.tmp.root), reports[0].read_text(encoding="utf-8"))
        code, text = launch(pkg / "1Screen-Convert.cmd", args, env, pkg)
        self.assertEqual(code, 2, text)
        self.assertEqual(sha(produced), X7)
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["HG x7 é.nds"])

    @unittest.skipUnless(WINDOWS, "ACL Windows")
    def test_h_a_read_only_package_refuses_before_converting(self):
        pkg = build_package(self.folder("paquet-ro"))
        out = self.folder("sorties-ro")
        with write_denied(pkg):
            code, text = launch(pkg / "1Screen-Convert.cmd", ("--convertir", self.dump, "--dossier", out),
                                ordinary_env(OSC_PYTHON=sys.executable), pkg)
        self.assertEqual(code, 2, text)
        self.assertIn("rapports", text)
        self.assertEqual(list(out.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
