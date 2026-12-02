"""Recette du dossier portable V2 : contenu, exclusions, confidentialite, reproductibilite, fonctionnement minimal."""

import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import zipfile

from osc import vendor
from osc.app import APP_VERSION, CANDIDATE_ID

from .support import ENGINE, builder

B = builder()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Content(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = B.plan()

    def test_no_rom_save_image_archive_or_secret(self):
        for rel in self.files:
            self.assertNotIn(pathlib.PurePosixPath(rel).suffix.lower(), B.FORBIDDEN_EXT, rel)

    def test_no_lab_test_harness_git_or_synthetic_fixture(self):
        for rel in self.files:
            parts = set(pathlib.PurePosixPath(rel).parts)
            self.assertFalse(parts & {"lab", "lab_m01_scope_guard", "tests", "harness", ".git", "__pycache__"}, rel)
            self.assertNotIn("synthetic_demo", rel)
            self.assertNotIn("PROVENANCE.md", rel.replace("LICENCES/1ScreenHGSS-PROVENANCE.md", ""))

    def test_no_private_path_or_identity_in_any_text(self):
        markers = [m.lower() for m in B.private_markers()]
        for rel, data in self.files.items():
            if pathlib.PurePosixPath(rel).suffix.lower() in B.TEXT_EXT:
                text = data.decode("utf-8", "replace").lower()
                for m in markers:
                    self.assertNotIn(m, text, rel)

    def test_x8_resident_is_there_lab_guard_is_not(self):
        self.assertIn("moteur/osc/resident/pokegear_phone_swap/phone_swap.bin", self.files)
        self.assertFalse(any("lab_m01" in r for r in self.files))

    def test_the_manifest_matches_every_file(self):
        lines = self.files["MANIFEST-SHA256.txt"].decode("utf-8").splitlines()
        listed = dict(reversed(line.split("  ", 1)) for line in lines)
        self.assertEqual(set(listed), set(self.files) - {"MANIFEST-SHA256.txt"})
        for rel, digest in listed.items():
            self.assertEqual(sha(self.files[rel]), digest, rel)

    def test_build_info(self):
        info = json.loads(self.files["moteur/BUILD-INFO.json"])
        self.assertEqual((info["candidate"], info["version"], info["experimental"]), (CANDIDATE_ID, APP_VERSION, True))
        self.assertTrue(info["source"].startswith(CANDIDATE_ID + "@"))
        self.assertEqual(info["defaut"], "crossover-x7")
        self.assertEqual(info["lab_m01"], "exclu")

    def test_the_compatibility_page(self):
        text = self.files["COMPATIBILITE.md"].decode("utf-8")
        self.assertIn("| `crossover-x7` | PARTIALLY_SUPPORTED | oui | non |", text)
        self.assertIn("| `crossover-x8` | EXPERIMENTAL | non | oui (confirmation exigee) |", text)
        self.assertNotIn("LAB-M01", text)
        self.assertNotIn("synth", text)

    def test_licences_are_declared(self):
        self.assertEqual(self.files["LICENCES/1ScreenHGSS-LICENSE.txt"],
                         (ENGINE / "third_party" / "1screenhgss" / "LICENSE").read_bytes())
        notice = self.files["LICENCES/LISEZ-MOI-LICENCES.md"].decode("utf-8")
        for word in ("GPL-3.0-or-later", "Rob.nvr", "MIT", "GPLv3", "NON (dependance a fournir)", "PRIVEE"):
            self.assertIn(word, notice)


class Refusals(unittest.TestCase):
    def test_forbidden_content_stops_the_build(self):
        for extra in ({"moteur/x.nds": b"x"}, {"moteur/a.sav": b"x"}, {"moteur/osc/lab/x.py": b""},
                      {"LISEZMOI.md": b"voir D:\\Claude\\osc-private\\x"}, {"moteur/tests/t.py": b""}):
            with self.assertRaises(B.BuildError, msg=str(extra)):
                B.check(extra)

    def test_a_non_empty_destination_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "deja.txt").write_text("x")
            with self.assertRaises(B.BuildError):
                B.build(pathlib.Path(d))


class Reproducible(unittest.TestCase):
    def test_two_builds_and_two_archives_are_identical(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            ra, rb = B.build(pathlib.Path(a) / "un"), B.build(pathlib.Path(b) / "deux é")
            fa = {p.relative_to(ra).as_posix(): p.read_bytes() for p in ra.rglob("*") if p.is_file()}
            fb = {p.relative_to(rb).as_posix(): p.read_bytes() for p in rb.rglob("*") if p.is_file()}
            self.assertEqual(fa, fb)
            za, zb = B.archive(fa), B.archive(fb)
            self.assertEqual(za, zb)
            import io
            with zipfile.ZipFile(io.BytesIO(za)) as z:
                self.assertEqual(sorted(n[len(B.NAME) + 1:] for n in z.namelist()), sorted(fa))
                self.assertTrue(all(i.date_time == B.ZIP_DATE for i in z.infolist()))

    def test_the_packaged_engine_runs_without_lab_and_its_vendor_copy_is_intact(self):
        with tempfile.TemporaryDirectory() as d:
            root = B.build(pathlib.Path(d))
            vendor.verify(root / "moteur" / "third_party" / "1screenhgss")
            p = subprocess.run([sys.executable, "-B", "-I", "-c",
                                "import sys;sys.path.insert(0,sys.argv[1]);import osc.cli, osc.service, osc.app.headless;"
                                "from osc.registry import Registry;r=Registry.load();"
                                "import importlib.util as u;print(u.find_spec('osc.lab') is None, len(r.variants))",
                                str(root / "moteur")], capture_output=True, text=True)
            self.assertEqual(p.stdout.split(), ["True", "10"], p.stderr)  # 9 HeartGold + curseur-combat (SS)


if __name__ == "__main__":
    unittest.main()
