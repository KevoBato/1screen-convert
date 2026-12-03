# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""DA de Noire / Blanche (noire_da.py) : art des deux barres, programme ARM du menu de commandes et de la barre des
attaques compare au modele Python (micro-simulateur). Ces tests ne remplacent pas un essai en jeu."""
import dataclasses
import unittest
from unittest import mock

from osc.universal import labels, noire_da as n, wide_d
from tests.multi import test_wide_d as t

SPEC_N = dataclasses.replace(t.SPEC, style="noire")
AUTO_N = dataclasses.replace(t.AUTO, wide_d=SPEC_N)
PAL11 = 0x05000000 + 11 * 32


def machine(**kw):
    with mock.patch.multiple(t, SPEC=SPEC_N, AUTO=AUTO_N):
        return t.Machine(**kw)


def palettes_11_15(m):
    return [m.r16(PAL11 + 2 * k) for k in range(80)]


class Art(unittest.TestCase):
    def test_move_bar_tiles_and_palettes(self):
        uniq, slots = n.art()
        self.assertEqual(len(slots), 256)
        self.assertLess(len(uniq), 128)
        self.assertEqual({e >> 12 for e in slots}, {10, 11, 12, 13, 14, 15})
        for s in n.badge_slots():
            self.assertEqual(slots[s] >> 12, n.PAL_BADGE)
            self.assertIn(s, n.box_slots())
        px, py, pw, ph = n.PP_DST
        for y in range(py, py + ph):
            for x in range(px, px + pw):
                self.assertIn(((y - n.REGION_Y) // 8) * 32 + x // 8, n.box_slots())
                self.assertEqual(slots[((y - n.REGION_Y) // 8) * 32 + x // 8] >> 12, n.PAL_FRAME)

    def test_each_plate_has_its_own_tiles_and_marks_only_on_the_bar_background(self):
        px = n.roles()
        for k, (x0, y0) in enumerate(n.MOVE_PILLS):
            plate = n.hexa(x0, y0, n.MOVE_W, n.PLATE_H, n.PLATE_D)
            marks = {p for p, (g, i) in px.items() if g == k and i == n.I_MARK}
            self.assertEqual(len(marks), 4 * (2 * 4 * 2 - 4))
            self.assertFalse(marks & plate)
            self.assertTrue(all(p[1] > n.Y0 + 2 for p in marks))           # sous les filets du haut

    def test_names_and_pp_land_inside_their_plate_and_the_tab(self):
        bl = n.blits()
        for k, (sx, sy, dx, dy, w, h) in enumerate(bl[:4]):
            x0, y0 = n.MOVE_PILLS[k]
            inside = n.inner(n.hexa(x0, y0, n.MOVE_W, n.PLATE_H, n.PLATE_D), 3)
            self.assertTrue(all((x, n.REGION_Y + dy + 3 + j) in inside for x in range(dx, dx + w) for j in range(9)))
        tab = {p for p, (g, i) in n.roles().items() if i == n.I_PANEL}
        sx, sy, dx, dy, w, h = bl[4]
        self.assertTrue(all((x, n.REGION_Y + dy + j) in tab for x in range(dx, dx + w) for j in range(h)))

    def test_plate_colours(self):
        c = n.ab.TYPE_COLOURS[9]
        hi, lo, fill, mesh, mark, fill_lo = n.plate_colours(c, False)
        self.assertEqual((lo, fill, mesh, mark, fill_lo), (c, n.PLATE, n.PLATE_MESH, n.BG, n.PLATE))
        hi, lo, fill, mesh, mark, fill_lo = n.plate_colours(c, True)
        self.assertEqual(mark, n.PINK)
        self.assertNotIn(fill, (n.PLATE, fill_lo))

    def test_menu_bar_in_every_language(self):
        for lang in labels.LANGS + ("ja",):
            tiles, cells, pals, select, panel = n.menu(lang)
            text = {(r, c) for r in range(19, 23) for c in range(1, 15)}
            self.assertEqual({(r, c) for r, c, _ in cells}, {(r, c) for r in range(18, 24) for c in range(32)} - text)
            self.assertLessEqual(len(tiles), 128 * 32)
            self.assertTrue(all(1 <= (e & 0x3FF) < len(tiles) // 32 for _, _, e in cells))
            self.assertEqual({e >> 12 for _, _, e in cells}, {11, 12, 13, 14, 15})
            self.assertEqual(len(pals), 80)
            self.assertEqual(panel, n.PLATE)
            for k, pairs in enumerate(select):
                self.assertEqual(len(pairs), 6)
                self.assertTrue(all(off // 32 == 1 + k for off, _ in pairs))
                self.assertIn((32 * (1 + k) + 2 * n.I_MARK, n.PINK), pairs)

    def test_prepare_picks_the_style_by_game(self):
        self.assertEqual(wide_d.WideD(0, 0).style, "osc")
        self.assertEqual(wide_d.data("fr", "noire")[0], n.menu("fr")[0])
        self.assertEqual(wide_d.panel("noire"), n.PLATE)


class CommandPage(unittest.TestCase):
    TILES, CELLS, PALS, SELECT, _ = n.menu("fr")

    def test_menu_is_drawn_and_the_chosen_plate_lights_up(self):
        for sel, cursor in ((0, (22, 241)), (1, (143, 65)), (2, (144, 239)), (3, (151, 153))):
            m = machine(cursor=cursor)
            m.irq()
            self.assertEqual(bytes(m.vram[0x18000:0x18000 + len(self.TILES)]), self.TILES)
            for r, c, e in self.CELLS:
                self.assertEqual(m.r16(t.BG2_MAP + (r * 32 + c) * 2), e)
            colours = list(self.PALS)
            for off, col in self.SELECT[sel]:
                colours[off // 2] = col
            self.assertEqual(palettes_11_15(m), colours, sel)
            self.assertEqual(m.r16(wide_d.BOX_FILL), n.PLATE)

    def test_leaving_the_page_gives_back_palettes_11_to_15(self):
        m = machine()
        for k in range(80):
            m.mem.write(PAL11 + 2 * k, 0x2000 + k, 2)
        m.irq()
        self.assertNotEqual(palettes_11_15(m), [0x2000 + k for k in range(80)])
        m.mem.write(0x04001000, 0x1C13, 4)                                 # plus de page de commandes
        m.irq()
        self.assertEqual(palettes_11_15(m), [0x2000 + k for k in range(80)])


class MoveBar(unittest.TestCase):
    def check(self, m, bitmap, badges, sel, types=None):
        want, pals = n.render(bitmap, badges, sel, types)
        self.assertEqual(t.bar_tiles(m), want, sel)
        self.assertEqual(t.bar_palettes(m), pals, sel)

    def test_bar_matches_the_model_for_every_choice(self):
        m = machine(page_scroll=256)
        bitmap, badges = t.moves_page(m, sel=0)
        m.irq()
        _, slots = n.art()
        for s in range(256):
            self.assertEqual(m.r16(t.AB_MAP + 2 * s), (slots[s] & 0xF000) | (wide_d.AB_TILE0 + s))
        self.check(m, bitmap, badges, 0)
        for sel in (3, 1, 2):
            m.mem.write(0x07000420, 31 if sel < 2 else 79, 2)
            m.mem.write(0x07000422, 0x1000 | (0 if sel % 2 == 0 else 128), 2)
            m.irq()
            self.check(m, bitmap, badges, sel)

    def test_missing_moves_and_new_text(self):
        m = machine(page_scroll=256)
        bitmap, badges = t.moves_page(m, sel=2, badges=(True, False, False, True), seed=7)
        m.irq()
        self.check(m, bitmap, badges, 2)
        bitmap, badges = t.moves_page(m, sel=2, seed=11)
        m.irq()
        self.check(m, bitmap, badges, 2)

    def test_free_indices_of_the_badge(self):
        """Badge qui utilise tous les index (repli : un seul index libre), ou tous sauf 1 et 9."""
        for unused, want in (((), (1, 1)), ((1, 9), (1, 9)), ((4,), (4, 4))):
            m = machine(page_scroll=256)
            bitmap, badges = t.moves_page(m, sel=1, seed=3)
            values = [v for v in range(1, 16) if v not in unused]
            pix = bytes(values[i % len(values)] | values[(i * 7 + 3) % len(values)] << 4 for i in range(256))
            for i in range(0, 256, 2):
                m.mem.write(0x06600000 + (300 + 8) * 32 + i, pix[i] | pix[i + 1] << 8, 2)
            badges[1] = (pix, badges[1][1])
            m.irq()
            counts = n.ab.badge_colour([(x >> sh) & 15 for x in pix for sh in (0, 4)], badges[1][1])[1]
            self.assertEqual(n.free_indices(counts), want)
            self.check(m, bitmap, badges, 1)

if __name__ == "__main__":
    unittest.main()
