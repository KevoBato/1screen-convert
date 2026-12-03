"""MACRO-06 (preparation a la distribution) : regressions des defauts demontres sur la branche V2 (0cc512d) et
controles du dossier distribuable. Fixtures inoffensives uniquement : octets synthetiques d'OSC, faux jetons
faits de zeros, dossiers vides, interpretes factices controles (support.fake_python) et le lanceur Python
officiel `py` s'il est installe (jamais un programme place par le test).

S1 ROM ou archive cachee sous une autre extension ; S2 secret ; S3 lien de fichier ; S4 moteur pris dans le
dossier parent ; S5 lanceur `py` sans Python 3.12 (code 103) ; et : verification d'un dossier construit,
archive sans chemin dangereux, coherence des versions, x8 jamais par defaut, entrees corrompues ou verrouillees.
"""

import ctypes
import importlib.util
import io
import json
import os
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile
from unittest import mock

from osc import service
from osc.adapters import synthetic_demo as synth
from osc.app import APP_VERSION, CANDIDATE_ID
from osc.errors import Refusal
from osc.identify import describe

from .support import ENGINE, SYS32, WINDOWS, TempDir, builder, fake_python, launch, ordinary_env, venv_cfg

B = builder()
ZERO_TOKEN = "ghp_" + "0" * 36


def load_lancer(path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(f"lancer_{abs(hash(str(path)))}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ContentSignatures(unittest.TestCase):
    """S1 : le contenu decide, pas l'extension."""

    def refused(self, rel, data):
        with self.assertRaises(B.BuildError, msg=rel):
            B.check({rel: data})

    def test_a_ds_header_under_another_extension_is_refused(self):
        self.refused("moteur/osc/ui/tuiles.bin", synth.build_fixture())
        self.refused("moteur/osc/ui/notes.md", synth.build_fixture())

    def test_archives_and_compressed_streams_are_refused(self):
        tar = bytearray(512)
        tar[257:262] = b"ustar"
        for magic in (b"PK\x03\x04", b"PK\x05\x06", b"7z\xbc\xaf\x27\x1c", b"Rar!\x1a\x07", b"\x1f\x8b",
                      b"\xfd7zXZ\x00", b"BZh", bytes(tar)):
            self.refused("moteur/osc/donnees.dat", magic + bytes(80))

    def test_a_gba_header_is_refused(self):
        data = bytearray(0xC0)
        data[0xB2] = 0x96
        data[0xBD] = (-(sum(data[0xA0:0xBD]) + 0x19)) & 0xFF
        self.refused("moteur/osc/x.bin", bytes(data))

    def test_saves_and_states_are_refused(self):
        self.refused("moteur/osc/x.bin", bytes(1000) + b"|-DESMUME SRAM-|" + bytes(100))
        self.refused("moteur/osc/x.bin", b"MELN" + bytes(100))
        self.refused("moteur/osc/x.bin", bytes(512 * 1024))

    def test_ordinary_files_stay_accepted(self):
        B.check({"moteur/osc/x.bin": bytes(1000), "moteur/osc/y.py": b"print('ok')\n",
                 "moteur/osc/z.bin": bytes(512 * 1024 + 1)})

    def test_the_real_plan_has_no_false_positive(self):
        files = B.plan()
        for rel, data in files.items():
            self.assertIsNone(B.content_problem(data), rel)
            self.assertIsNone(B.secret_problem(data), rel)


class Secrets(unittest.TestCase):
    """S2 : formats de secrets courants refuses dans tout fichier (faux secrets faits de zeros)."""

    def test_token_formats_are_refused(self):
        samples = (ZERO_TOKEN, "github_pat_" + "0" * 30, "AKIA" + "0" * 16, "xoxb-" + "0" * 20,
                   "sk-" + "0" * 30, "sk-ant-" + "0" * 30, "AIza" + "0" * 35)
        for s in samples:
            for rel in ("LISEZMOI.md", "moteur/osc/x.bin"):
                with self.assertRaises(B.BuildError, msg=f"{rel} {s[:8]}"):
                    B.check({rel: f"valeur = {s}\n".encode()})

    def test_lookalikes_are_not_secrets(self):
        B.check({"LISEZMOI.md": b"ghp_court sk-court AKIA123 xoxb- sk-ant-\n"})


class PrivateMarkersInBinaries(unittest.TestCase):
    def test_a_private_path_in_a_binary_is_refused_in_utf8_and_utf16(self):
        for encoding in ("utf-8", "utf-16-le"):
            with self.assertRaises(B.BuildError, msg=encoding):
                B.check({"moteur/osc/x.bin": b"\x00\x01" + "D:\\Claude\\osc-private".encode(encoding)})


class Links(unittest.TestCase):
    """S3 : un lien de FICHIER est refuse (simule : creer un lien demande un privilege absent du poste)."""

    def test_a_file_link_in_the_source_is_refused(self):
        real = pathlib.Path.is_symlink
        target = ENGINE / "osc" / "errors.py"

        def fake(self):
            return self == target or real(self)

        with mock.patch.object(pathlib.Path, "is_symlink", fake):
            with self.assertRaises(B.BuildError) as cm:
                B.plan()
        self.assertIn("lien refuse : osc/errors.py", str(cm.exception))


class VerifyPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TempDir("verif é")
        cls.root = B.build(cls.tmp.root / "p")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def copy(self, name):
        dst = self.tmp.root / name / B.NAME
        shutil.copytree(self.root, dst)
        return dst

    def test_a_fresh_build_verifies(self):
        report = B.verify_package(self.root)
        self.assertTrue(report["conforme"], report)
        self.assertTrue(report["source"].startswith(CANDIDATE_ID + "@"))

    def test_user_data_is_ignored(self):
        root = self.copy("donnees")
        (root / "donnees-locales" / "rapports").mkdir(parents=True)
        (root / "donnees-locales" / "preferences.json").write_text("{}")
        self.assertTrue(B.verify_package(root)["conforme"])

    def test_alterations_are_reported(self):
        root = self.copy("altere")
        (root / "LISEZMOI.md").write_bytes(b"autre\n")
        (root / "en-plus.txt").write_bytes(b"x")
        (root / "moteur" / "osc" / "errors.py").unlink()
        problems = B.verify_package(root)["problemes"]
        self.assertIn("modifie : LISEZMOI.md", problems)
        self.assertIn("non liste : en-plus.txt", problems)
        self.assertIn("absent : moteur/osc/errors.py", problems)
        self.assertIn("empreinte du moteur differente de BUILD-INFO.json", problems)

    def test_a_missing_manifest_is_reported(self):
        root = self.copy("sans-manifeste")
        (root / "MANIFEST-SHA256.txt").unlink()
        self.assertIn("manifeste absent", B.verify_package(root)["problemes"])

    def test_the_declared_engine_digest_is_the_real_one(self):
        files = {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        info = json.loads(files["moteur/BUILD-INFO.json"])
        self.assertEqual(info["moteur_sha256"], B._tree_sha(files))


class Archive(unittest.TestCase):
    def test_entries_are_safe_relative_paths_under_one_folder(self):
        files = B.plan()
        with zipfile.ZipFile(io.BytesIO(B.archive(files))) as z:
            for info in z.infolist():
                name = info.filename
                self.assertTrue(name.startswith(B.NAME + "/"), name)
                self.assertNotIn("\\", name)
                self.assertNotIn("..", pathlib.PurePosixPath(name).parts)
                self.assertFalse(name.startswith("/") or ":" in name, name)
                # rc.5 : seuls les lanceurs Unix (.sh, .command) sont executables
                self.assertEqual(info.external_attr >> 16, 0o755 if name.endswith((".sh", ".command")) else 0o644)

    def test_an_archive_inside_the_built_folder_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            dest = pathlib.Path(d) / "dest"
            with self.assertRaises(B.BuildError):
                B.main([str(dest), "--zip", str(dest / B.NAME / "x.zip")])
            self.assertFalse(dest.exists())


class EngineRoot(unittest.TestCase):
    """S4 : un dossier portable sans moteur/ ne prend jamais le code d'un dossier parent."""

    def test_a_package_without_engine_does_not_use_the_parent_folder(self):
        with tempfile.TemporaryDirectory() as d:
            parent = pathlib.Path(d) / "parent"
            (parent / "osc").mkdir(parents=True)
            (parent / "osc" / "__init__.py").write_bytes(b"")
            (parent / "profiles").mkdir()
            pkg = parent / B.NAME
            pkg.mkdir()
            shutil.copy2(ENGINE / "portable" / "lancer.py", pkg / "lancer.py")
            self.assertIsNone(load_lancer(pkg / "lancer.py").engine_root())

    def test_the_source_layout_still_finds_its_engine(self):
        self.assertEqual(pathlib.Path(load_lancer(ENGINE / "portable" / "lancer.py").engine_root()), ENGINE)

    def test_the_recipe_is_never_packaged(self):
        self.assertFalse(any(r.endswith("construire_paquet.py") for r in B.plan()))


def _real_py():
    found = shutil.which("py")
    return pathlib.Path(found) if found else None


def _py_lacks_312() -> bool:
    py = _real_py()
    if py is None or not WINDOWS:
        return False
    env = ordinary_env([py.parent])
    env.pop("PYLAUNCHER_ALLOW_INSTALL", None)
    return subprocess.run([str(py), "-3.12", "-c", "pass"], capture_output=True, env=env).returncode == 103


@unittest.skipUnless(WINDOWS and venv_cfg() is not None, "lanceur Windows et environnement virtuel requis")
class PyLauncherWithout312(unittest.TestCase):
    """S5 : le lanceur `py` present sans Python 3.12 ne fait plus sortir le code 103 ni un message anglais."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = TempDir("py sans 3.12 é")
        cls.pkg = B.build(cls.tmp.root / "p")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_probe_is_in_the_launcher(self):
        lines = (self.pkg / "1Screen-Convert.cmd").read_text(encoding="ascii").splitlines()
        probe = lines.index('py -3.12 -c "pass" >nul 2>nul')
        self.assertEqual(lines[probe + 1], "if errorlevel 103 if not errorlevel 104 goto py_recent")
        self.assertLess(probe, lines.index('py -3.12 -B -I "%OSC_DIR%lancer.py" %*'))
        # rc.5 : sans 3.12, un Python 3 plus recent du lanceur py est essaye, sinon "python" du PATH
        recent = lines.index(":py_recent")
        self.assertTrue(lines[recent + 2].startswith('py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 12)'))
        self.assertEqual(lines[recent + 3], "if errorlevel 1 goto chercher_python")

    @unittest.skipUnless(_py_lacks_312(), "lanceur py officiel absent, ou il dispose d'un Python 3.12")
    def test_a_newer_python_of_the_py_launcher_is_used(self):
        # rc.5 (retour Reddit : « Python 3.13 seul n'est pas trouve ») : sans 3.12, le Python 3 le plus recent de
        # « py » sert s'il est en 3.12 ou plus ; jamais le code 103 ni le message anglais du lanceur py.
        env = ordinary_env([_real_py().parent])
        env.pop("PYLAUNCHER_ALLOW_INSTALL", None)
        code, text = launch(self.pkg / "1Screen-Convert.cmd", ("--diagnostic",), env, self.pkg)
        self.assertIn(code, (0, 1), text)
        self.assertRegex(text, r"\[OK\] Python : 3\.(1[2-9]|[2-9]\d)")
        self.assertNotIn("No suitable Python runtime", text)

    @unittest.skipUnless(_py_lacks_312(), "lanceur py officiel absent, ou il dispose d'un Python 3.12")
    def test_the_python_of_the_path_is_then_used(self):
        fakebin = self.tmp.root / "fakebin"
        fake_python(fakebin, "python.exe")          # Python de base, sans ndspy
        env = ordinary_env([_real_py().parent, fakebin])
        env.pop("PYLAUNCHER_ALLOW_INSTALL", None)
        code, text = launch(self.pkg / "1Screen-Convert.cmd", ("--convertir", "x.nds", "--dossier", "."), env, self.pkg)
        self.assertEqual(code, 9, text)
        self.assertIn("Dependance manquante : ndspy", text)


class Versions(unittest.TestCase):
    def test_build_info_version_and_ndspy_pin_agree(self):
        files = B.plan()
        info = json.loads(files["moteur/BUILD-INFO.json"])
        self.assertEqual(info["version"], APP_VERSION)
        self.assertIn(APP_VERSION, files["VERSION.txt"].decode("utf-8"))
        pin = (ENGINE / "requirements.txt").read_text(encoding="utf-8").strip()
        profile = tomllib.loads((ENGINE / "profiles" / "IPKF-f0901656.toml").read_text(encoding="utf-8"))
        self.assertEqual(pin, "ndspy==" + profile["transform"]["ndspy_version"])

    def test_x7_is_the_default_and_x8_is_never_promoted(self):
        info = json.loads(B.plan()["moteur/BUILD-INFO.json"])
        self.assertEqual(info["defaut"], "crossover-x7")
        profile = tomllib.loads((ENGINE / "profiles" / "IPKF-f0901656.toml").read_text(encoding="utf-8"))
        self.assertEqual(profile["default_variant"], "crossover-x7")
        x8 = tomllib.loads((ENGINE / "profiles" / "variants" / "IPKF-f0901656-crossover-x8.toml")
                           .read_text(encoding="utf-8"))
        self.assertEqual(x8["status"], "EXPERIMENTAL")


class HostileInputs(unittest.TestCase):
    """Entrees corrompues : seul un refus lisible est possible, jamais une autre exception."""

    def test_corrupted_headers_never_raise_anything_but_a_refusal(self):
        rng = random.Random(20261125)
        base = bytearray(synth.build_fixture())
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "entree.nds"
            for i in range(160):
                data = bytearray(base)
                if i % 4 == 0:
                    data = bytearray(rng.randbytes(rng.choice((0, 1, 0x1FF, 0x200, 0x400, 4096))))
                else:
                    for _ in range(rng.randint(1, 12)):
                        data[rng.randrange(0, 0x200)] = rng.randrange(256)
                    if i % 4 == 2:
                        data = data[:rng.randint(0, len(data))]
                path.write_bytes(bytes(data))
                try:
                    result = service.inspect(path)
                except Refusal:
                    continue
                self.assertFalse(result.supported, i)
                if len(data) >= 0x200:
                    describe(bytes(data))

    @unittest.skipUnless(WINDOWS, "verrou exclusif Windows")
    def test_a_locked_rom_is_a_clear_refusal(self):
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.restype = ctypes.c_void_p
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "verrou.nds"
            path.write_bytes(synth.build_fixture())
            handle = kernel32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)   # aucun partage
            self.assertNotEqual(handle, ctypes.c_void_p(-1).value)
            try:
                with self.assertRaises(Refusal) as cm:
                    service.inspect(path)
                self.assertEqual(cm.exception.code, "INPUT_UNREADABLE")
                self.assertNotIn(str(path.parent), cm.exception.message)
            finally:
                kernel32.CloseHandle(ctypes.c_void_p(handle))


if __name__ == "__main__":
    unittest.main()
