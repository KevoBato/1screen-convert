# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Police OSC : les libelles du menu D redessines au pixel pres, et couverture des noms d'attaques."""
import json
import pathlib
import unittest

from osc.universal import oscfont as f

BAR = pathlib.Path(f.__file__).resolve().parent / "data" / "wide_d_bar.json"
WHITE = {(11, 6), (12, 5)}
DARK = {(11, 1), (12, 1)}


def bar_pixels():
    d = json.loads(BAR.read_text())
    raw, cols = bytes.fromhex(d["tiles"]), d["cols"]
    out = {}
    for s, e in enumerate(d["map"]):
        if e is None:
            continue
        ty, tx = divmod(s, cols)
        n, hf, vf, p = (e & 0x3FF) - d["tile_base"], e >> 10 & 1, e >> 11 & 1, e >> 12
        for y in range(8):
            for x in range(8):
                sx, sy = (7 - x if hf else x), (7 - y if vf else y)
                b = raw[n * 32 + sy * 4 + sx // 2]
                out[(tx * 8 + x, ty * 8 + y)] = (p, b >> 4 if sx & 1 else b & 15)
    return out


class LabelsTest(unittest.TestCase):
    # (texte, coin haut gauche du premier glyphe dans la barre)
    LABELS = (("ATTAQUE", (137, 10)), ("SAC", (213, 10)), ("POKéMON", (137, 32)), ("FUITE", (208, 32)))

    def test_labels_pixel_exact(self):
        bar = bar_pixels()
        for text, (x0, y0) in self.LABELS:
            px, w = f.layout(text, normalise_case=False)
            for (x, y), v in px.items():
                got = bar[(x0 + x, y0 + y)]
                want = WHITE if v == f.BODY else DARK
                self.assertIn(got, want, f"{text} ({x}, {y})")
            # aucun pixel blanc du libelle oublie
            whites = {(x - x0, y - y0) for (x, y), v in bar.items() if v in WHITE
                      and x0 - 1 <= x < x0 + w and y0 <= y < y0 + 7}
            self.assertEqual(whites, {p for p, v in px.items() if v == f.BODY}, text)

    def test_case_and_accents(self):
        self.assertEqual(f.normalise("Poing-Éclair"), "POING-ÉCLAIR")
        self.assertEqual(f.normalise("Pokémon"), "POKéMON")
        px, w = f.layout("É")
        self.assertTrue(any(y < 0 for _, y in px))             # accent au-dessus
        px, w = f.layout("Ç")
        self.assertTrue(any(y >= 7 for _, y in px))            # cedille dessous
        self.assertIsNone(f.layout("たいあたり"))                 # hors police : None (repli sur le jeu)

    def test_advance(self):
        self.assertEqual(f.layout("A")[1], 6)
        self.assertEqual(f.layout("AA")[1], 12)
        self.assertEqual(f.layout("I")[1], 4)

    def test_fit(self):
        long = "COUP D'BOULE ZZ"
        self.assertGreater(f.layout(long)[1], 78)
        r = f.fit(long, 78)
        self.assertIsNotNone(r)
        self.assertLessEqual(r[1], 78)
        self.assertIsNone(f.fit("W" * 20, 78))


if __name__ == "__main__":
    unittest.main()
