"""Dossier portable : lanceur Windows, diagnostic et refus, dans un dossier aux espaces et caracteres Unicode.

Le lanceur est execute pour de vrai (cmd.exe), SANS fenetre : seuls --diagnostic et --convertir sont joues.
Le dossier est une copie jetable ; l'interpreteur est celui de la suite (OSC_PYTHON), rien n'est installe.
"""

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

from osc.adapters import synthetic_demo as synth

ENGINE = pathlib.Path(__file__).resolve().parents[2]


@unittest.skipUnless(sys.platform == "win32", "lanceur Windows")
class Launcher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = pathlib.Path(cls._tmp.name) / "Dossier é 漢字 test" / "1Screen Convert"
        moteur = cls.root / "moteur"
        for rel in ("osc", "profiles", "third_party"):
            shutil.copytree(ENGINE / rel, moteur / rel, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("1Screen-Convert.cmd", "Diagnostic-1Screen-Convert.cmd", "lancer.py"):
            shutil.copy2(ENGINE / "portable" / name, cls.root / name)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def launch(self, script, *args):
        env = dict(os.environ, OSC_PYTHON=sys.executable, PYTHONIOENCODING="utf-8")
        cmd = f'"{self.root / script}"' + "".join(f' "{a}"' for a in args)
        p = subprocess.run(f'cmd /d /c "{cmd}"', capture_output=True, env=env, cwd=self.root, timeout=600)
        return p.returncode, p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")

    def test_the_diagnostic_passes_in_a_unicode_folder(self):
        code, text = self.launch("Diagnostic-1Screen-Convert.cmd")
        self.assertEqual(code, 0, text)
        self.assertIn("[OK] Profils", text)
        self.assertNotIn("ECHEC", text)

    def test_an_unknown_rom_is_refused_through_the_launcher(self):
        rom = self.root.parent / "fixture é.nds"
        rom.write_bytes(synth.build_fixture())
        out = self.root.parent / "sorties"
        out.mkdir(exist_ok=True)
        code, text = self.launch("1Screen-Convert.cmd", "--convertir", rom, "--dossier", out)
        self.assertEqual(code, 2, text)
        self.assertIn("pas reconnu", text)
        self.assertEqual(list(out.iterdir()), [])

    def test_the_launcher_finds_its_engine_by_relative_path(self):
        text = (self.root / "lancer.py").read_text(encoding="utf-8")
        self.assertNotIn("D:\\", text)
        self.assertNotIn("osc-private", text)
        launcher = (self.root / "1Screen-Convert.cmd").read_text(encoding="utf-8")
        for word in ("setx", "reg add", "PATH=", "pip install", "curl", "Invoke-WebRequest"):
            self.assertNotIn(word, launcher)
