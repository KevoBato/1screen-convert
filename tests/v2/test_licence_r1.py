# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Decision R1 (2026-11-25) : licence GPL-3.0-or-later, nom 1Screen Convert, titulaire Rob.nvr.

Controles : texte de licence integral et exact, en-tete dans chaque source livree, licence et avis dans le dossier
portable, plus aucun ancien nom de produit dans ce qui est livre (les noms de JEUX restent : compatibilite).
"""

import hashlib
import pathlib
import sys
import unittest

ENGINE = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ENGINE / "portable"))
import construire_paquet as B  # noqa: E402

from osc.app import APP_NAME  # noqa: E402

GPL_SHA = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"
SPDX = b"# SPDX-License-Identifier: GPL-3.0-or-later\n# Copyright (C) 2026 Rob.nvr\n"
OLD_NAMES = ("Pokemon OSC", "Pokémon OSC", "Pokemon-OSC", "pokemon-osc", "One Screen Converter", "One-Screen-Converter",
             "Rom Convert", "Rom-Convert")


class Licence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = B.plan()

    def test_the_licence_text_is_the_full_gplv3(self):
        data = (ENGINE / "LICENSE").read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), GPL_SHA)
        self.assertTrue(data.lstrip().startswith(b"GNU GENERAL PUBLIC LICENSE\n                       Version 3"))

    def test_the_package_ships_the_licence(self):
        self.assertEqual(self.files["LICENCES/GPL-3.0.txt"], (ENGINE / "LICENSE").read_bytes())
        notice = self.files["LICENCES/LISEZ-MOI-LICENCES.md"].decode("utf-8")
        for word in ("GPL-3.0-or-later", "Copyright (C) 2026 Rob.nvr", "`GPL-3.0.txt`", "ni affilie", "MIT"):
            self.assertIn(word, notice)
        self.assertNotIn("AUCUNE LICENCE DECLAREE", notice)
        self.assertIn("independant", notice)

    def test_every_shipped_python_source_has_the_header(self):
        sources = [r for r in self.files if r.endswith(".py") and not r.startswith("moteur/third_party/")]
        self.assertGreater(len(sources), 30)
        for rel in sources:
            self.assertTrue(self.files[rel].startswith(SPDX), rel)

    def test_the_launchers_have_the_header(self):
        for name in ("1Screen-Convert.cmd", "Diagnostic-1Screen-Convert.cmd"):
            lines = self.files[name].decode("ascii").split("\r\n")
            self.assertEqual(lines[:3], ["@echo off", "rem SPDX-License-Identifier: GPL-3.0-or-later",
                                         "rem Copyright (C) 2026 Rob.nvr"], name)

    def test_the_vendored_mit_component_is_untouched(self):
        for rel, data in self.files.items():
            if rel.startswith("moteur/third_party/"):
                self.assertNotIn(b"SPDX-License-Identifier: GPL", data, rel)

    def test_the_product_name(self):
        self.assertEqual(APP_NAME, "1Screen Convert")
        self.assertEqual(B.NAME, "1Screen-Convert-V2")
        self.assertIn("1Screen-Convert.cmd", self.files)
        self.assertNotIn("Pokemon-OSC.cmd", self.files)
        for rel, data in self.files.items():
            if pathlib.PurePosixPath(rel).suffix.lower() in B.TEXT_EXT:
                text = data.decode("utf-8", "replace")
                for old in OLD_NAMES:
                    self.assertNotIn(old, text, rel)

    def test_the_guide_states_licence_author_and_non_affiliation(self):
        guide = self.files["LISEZMOI.md"].decode("utf-8")
        for word in ("GPL-3.0-or-later", "Rob.nvr", "LICENCES/GPL-3.0.txt", "sans aucune garantie",
                     "ni affilié", "1Screen-Convert.cmd"):
            self.assertIn(word, guide)


if __name__ == "__main__":
    unittest.main()
