# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""DA de HeartGold / SoulSilver (hgss_da.py, variante 1 « Reference ») : art des deux barres et branchement dans
gen4_bar (dessin « hgss »). Le programme ARM dans ce dessin est compare au modele sur de vraies copies dans
test_gen4_hgss. Ces tests ne remplacent pas un essai en jeu."""
import unittest

from osc.universal import attack_bar as ab, gen4_bar as g, hgss_da as h, labels

DA = g.da_of("hgss")


class Art(unittest.TestCase):
    def test_moves_art_one_card_per_tile_and_badge_in_the_box(self):
        uniq, slots = h.moves_art()
        self.assertEqual(len(slots), 256)
        self.assertLess(len(uniq), 256)
        self.assertEqual({e >> 12 for e in slots}, {8, 9, 12, 13, 14, 15})
        box = h.rounded(*h.BOX, 2)
        for s in h.badge_slots():
            self.assertEqual(slots[s] >> 12, h.PAL_BADGE)
        bx, by = h.BADGE
        badge = {(bx + x, by + y) for x in range(32) for y in range(16)}
        self.assertTrue(badge <= box)
        px = h.roles()
        self.assertEqual({px[q][1] for q in badge}, {h.I_WHITE})                    # badge sur le blanc
        for rect in (h.PP_RECT, h.CANCEL_RECT):
            x0, y0, rw, rh = rect
            self.assertTrue({(x, y) for x in range(x0, x0 + rw) for y in range(y0, y0 + rh)} <= box, rect)
        x0, y0, rw, rh = h.PP_RECT
        self.assertTrue(y0 > h.BOX_CUT)                                             # PP dans la bande beige
        x0, y0, rw, rh = h.CANCEL_RECT
        self.assertTrue(y0 + rh <= h.BOX_CUT)                                       # ANNULER sur le blanc

    def test_tab_stays_inside_its_window(self):
        tab = {q for q, (grp, i) in h.roles().items() if q[1] < h.Y0}
        (l, r), (t, b) = divmod(h.TAB_WINDOW[0], 256), divmod(h.TAB_WINDOW[1], 256)
        self.assertTrue(tab and all(l <= x < r and t <= y < b for x, y in tab))

    def test_names_fit_inside_the_white_part_of_the_card(self):
        px = h.roles()
        for k, (x0, y0) in enumerate(h.MOVE_KEYS):
            paper = {q for q, (grp, i) in px.items() if grp == k and i in (h.I_PAPER, h.I_BAND)}
            buf = bytearray(256 * 32)
            self.assertTrue(g.draw_name(buf, "POKéMON", (x0, y0, DA.pw, DA.ph), None, DA))
            ink = {(x, y) for y in range(128, 192) for x in range(256) if ab.nib(buf, x, y - 128)}
            self.assertTrue(ink and ink <= paper, k)

    def test_marks_are_outside_the_cards(self):
        px = h.roles()
        for k, (x0, y0) in enumerate(h.MOVE_KEYS):
            card = h.rounded(x0, y0, h.MOVE_W, h.KEY_H, 2)
            marks = {q for q, (grp, i) in px.items() if grp == k and i == h.I_MARK}
            self.assertEqual(len(marks), 4 * (2 * 6 * 2 - 4))
            self.assertFalse(marks & card)

    def test_commands_art_in_every_language(self):
        c0, c1, r0, r1 = h.ZONE
        zone = {(r - 16) * 32 + c for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}
        for lang in labels.LANGS + ("ja",):
            buf, slots = h.commands_art(lang)
            self.assertTrue(all(slots[s] == 0 and not any(buf[s * 32:s * 32 + 32]) for s in zone), lang)
            self.assertTrue(all(slots[s] == 0 for s in range(64)), lang)               # rangees 16-17 libres
            self.assertEqual({e >> 12 for e in slots if e}, {9, 12}, lang)

    def test_command_palettes_mark_only_the_chosen_key(self):
        for sel in range(4):
            p9, p12 = h.commands_palettes(sel)
            marks = [(p12 if k < 2 else p9)[h.CMD_INDEX[k & 1][3]] for k in range(4)]
            self.assertEqual(marks, [h.RED if k == sel else h.CREAM for k in range(4)])
            for k in range(4):                                                      # touches fixes (comme le jeu)
                p = p12 if k < 2 else p9
                self.assertEqual(tuple(p[i] for i in h.CMD_INDEX[k & 1][:3]), h.COMMAND_TONES[k])

    def test_key_tones(self):
        c = ab.TYPE_COLOURS[9]
        self.assertEqual(h.key_tones(c, False), h.key_tones(c, True))               # choix : crochets seuls
        band, lo, hi, paper = h.key_tones(c, False)
        self.assertEqual((band, hi, paper), (h.BEIGE, c, h.PAPER))
        self.assertEqual(set(h.key_tones(c, False, empty=True)), {h.EMPTY})        # case vide : toute grise


class Wiring(unittest.TestCase):
    def test_da_of_hgss(self):
        self.assertIn("hgss", g.STYLES)
        self.assertEqual(DA.name, "hgss")
        self.assertFalse(DA.remap)                                                  # croix gardee (x7)
        self.assertTrue(g.da_of("osc").remap and g.da_of("platine").remap)
        self.assertEqual(DA.badge_slots, tuple(h.badge_slots()))
        self.assertEqual(g.moves_art_of(DA), h.moves_art())
        self.assertEqual(g.commands_art_of(DA), h.commands_art())
        self.assertEqual(g.base_row_of(DA), h.base_row())

    def test_empty_card_is_grey_in_the_model(self):
        self.assertEqual(set(g.key_tones_of(DA, ab.TYPE_COLOURS[3], True, True)), {h.EMPTY})

    def test_unknown_style_is_refused(self):
        with self.assertRaises(ValueError):
            g.da_of("inconnu")


if __name__ == "__main__":
    unittest.main()
