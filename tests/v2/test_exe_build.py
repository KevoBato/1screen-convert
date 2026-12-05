# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Recette de l'executable (fork) : le moteur n'est jamais embarque dans l'executable, et `runtime/` reste controle
(chemins du poste, secrets) sans etre refuse pour son archive de bibliotheque Python. PyInstaller n'est pas requis."""
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "portable" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ExeRecipeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = load("construire_exe")
        cls.paquet = cls.exe.paquet

    def test_engine_modules_are_listed_for_analysis_then_removed(self):
        mods = self.exe.modules(ROOT)
        self.assertIn("osc.app.gui4", mods)
        self.assertIn("osc.service", mods)
        self.assertIn("onescreen", mods)
        self.assertNotIn("osc.adapters.synthetic_demo", mods)
        self.assertFalse([m for m in mods if "lab" in m.split(".")])
        self.assertEqual(self.exe.OWN, ("osc", "onescreen"))
        self.assertIn("a.pure = [e for e in a.pure if e[0].split(\".\")[0] not in own]", self.exe.SPEC)

    def test_runtime_archive_is_allowed_but_private_names_are_not(self):
        base = {"README.md": b"ok\n", "runtime/base_library.zip": b"PK\x03\x04 c:/users/barney"}
        self.exe.check(base)
        marker = next(m for m in self.paquet.private_markers() if m not in self.paquet.STATIC_PRIVATE)
        with self.assertRaises(self.paquet.BuildError):
            self.exe.check({**base, "runtime/x.dll": b"build " + marker.encode()})
        with self.assertRaises(self.paquet.BuildError):
            self.exe.check({**base, "runtime/x.txt": b"ghp_" + b"a" * 36})
        with self.assertRaises(self.paquet.BuildError):            # hors runtime/ : controle complet
            self.exe.check({**base, "notes.zip": b"PK\x03\x04"})

    def test_the_exe_imports_the_engine_from_the_readable_folder(self):
        src = (ROOT / "portable" / "lancer_exe.py").read_text(encoding="utf-8")
        self.assertIn('os.path.join(here(), "moteur")', src)
        self.assertIn('"donnees-locales"', src)
        for forbidden in ("subprocess", "urllib", "socket", "webbrowser"):
            self.assertNotIn(forbidden, src)


if __name__ == "__main__":
    unittest.main()
