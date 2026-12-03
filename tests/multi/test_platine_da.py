# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""DA de Platine (platine_da.py) : art des deux barres, et programme ARM de gen4_wide dans ce dessin, execute par le
simulateur sur de VRAIES copies de la memoire du jeu et compare au modele gen4_bar au pixel pres. Ces tests ne
remplacent pas un essai en jeu. Copies et ROM privees (laboratoire) : sans elles, les tests reels sont sautes."""
import struct
import unittest

from osc.universal import attack_bar as ab, gen4_bar as g, gen4_wide as w, labels, platine_da as p
from tests.multi import armsim
from tests.multi.test_gen4_wide import DUMPS, Machine, _have, expected_map, setup_rom

DA = g.da_of("platine")


class Art(unittest.TestCase):
    def test_moves_art_one_key_per_tile_and_badge_in_the_tab(self):
        uniq, slots = p.moves_art()
        self.assertEqual(len(slots), 256)
        self.assertLess(len(uniq), 256)
        self.assertEqual({e >> 12 for e in slots}, {8, 9, 12, 13, 14, 15})
        tab = {q for q, (grp, i) in p.roles().items() if q[1] < p.Y0}
        for s in p.badge_slots():
            self.assertEqual(slots[s] >> 12, p.PAL_BADGE)
        bx, by = p.BADGE
        self.assertTrue({(bx + x, by + y) for x in range(32) for y in range(16)} <= tab)
        for rect in (p.PP_RECT, p.CANCEL_RECT):
            x0, y0, rw, rh = rect
            self.assertTrue({(x, y) for x in range(x0, x0 + rw) for y in range(y0, y0 + rh)} <= tab, rect)
        (l, r), (t, b) = divmod(p.TAB_WINDOW[0], 256), divmod(p.TAB_WINDOW[1], 256)
        self.assertTrue(all(l <= x < r and t <= y < b for x, y in tab))

    def test_badge_row0_lies_on_the_tab_outline(self):
        px = p.roles()
        bx, by = p.BADGE
        self.assertEqual({px[(bx + x, by)][1] for x in range(32)}, {p.I_DARK})
        self.assertEqual({px[(bx + x, by + y)][1] for x in range(32) for y in range(1, 16)}, {p.I_CREAM})

    def test_names_fit_inside_the_cream_label(self):
        px = p.roles()
        for k, (x0, y0) in enumerate(p.MOVE_KEYS):
            label = {q for q, (grp, i) in px.items() if grp == k and i == p.I_LABEL}
            buf = bytearray(256 * 32)
            self.assertTrue(g.draw_name(buf, "POKéMON", (x0, y0, DA.pw, DA.ph), None, DA))
            ink = {(x, y) for y in range(128, 192) for x in range(256) if ab.nib(buf, x, y - 128)}
            self.assertTrue(ink and ink <= label, k)

    def test_marks_are_outside_the_keys(self):
        px = p.roles()
        for k, (x0, y0) in enumerate(p.MOVE_KEYS):
            key = p.rounded(x0, y0, p.MOVE_W, p.KEY_H, 2)
            marks = {q for q, (grp, i) in px.items() if grp == k and i == p.I_MARK}
            self.assertEqual(len(marks), 4 * (2 * 5 * 2 - 4))
            self.assertFalse(marks & key)

    def test_commands_art_in_every_language(self):
        c0, c1, r0, r1 = p.ZONE
        zone = {(r - 16) * 32 + c for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}
        for lang in labels.LANGS + ("ja",):
            buf, slots = p.commands_art(lang)
            self.assertTrue(all(slots[s] == 0 and not any(buf[s * 32:s * 32 + 32]) for s in zone), lang)
            self.assertTrue(all(slots[s] == 0 for s in range(64)), lang)               # rangees 16-17 libres
            self.assertEqual({e >> 12 for e in slots if e}, {9, 12}, lang)
            self.assertNotEqual(buf, p.commands_art("fr")[0] if lang not in ("fr",) else b"", lang)

    def test_command_palettes_light_only_the_chosen_key(self):
        for sel in range(4):
            p9, p12 = p.commands_palettes(sel)
            marks = [(p12 if k < 2 else p9)[p.CMD_INDEX[k & 1][3]] for k in range(4)]
            self.assertEqual(marks, [p.RED if k == sel else p.GREEN for k in range(4)])
            faces = [(p12 if k < 2 else p9)[p.CMD_INDEX[k & 1][0]] for k in range(4)]
            self.assertEqual(faces[sel], p.lt(p.COMMAND_COLOURS[sel], 0.15))

    def test_key_tones(self):
        c = ab.TYPE_COLOURS[9]
        label, lip, face, top = p.key_tones(c, False)
        self.assertEqual((label, face), (p.CREAM, c))
        label, lip, face, top = p.key_tones(c, True)
        self.assertEqual(label, p.CREAM_LIT)
        self.assertEqual(face, p.lt(c, 0.2))
        label, lip, face, top = p.key_tones(p.EMPTY, False, True)
        self.assertEqual(label, face)                                        # touche vide : pas d'etiquette

    def test_style_by_family(self):
        self.assertEqual(w.Gen4Spec(0, b"").style, "osc")
        self.assertEqual(g.da_of("osc").pills, ab.PILLS)
        self.assertEqual(DA.badge_row0, p.EDGE)
        self.assertFalse(DA.fill_empty)
        with self.assertRaises(ValueError):
            g.da_of("x")


def platine_machine(dump, **kw):
    return Machine(dump, spec=setup_rom("platine")["spec"], **kw)


@unittest.skipUnless(_have(), "ROM / copies Platine absentes (laboratoire prive)")
class RealDumps(unittest.TestCase):
    def check_moves(self, m):
        c = setup_rom("platine")
        buf, slots, rows = g.render_moves(m.sprites(), bytes(m.obj), bytes(m.pal0[0x600:0x800]), table=c["table"],
                                          da=DA)
        self.assertEqual(m.tiles(), bytes(buf))
        self.assertEqual(m.bar_map(), expected_map(slots))
        for r, colours in rows.items():
            self.assertEqual(m.row(r), list(colours), f"palette {r}")
        return buf, rows

    def test_spec_is_platine(self):
        self.assertEqual(setup_rom("platine")["spec"].style, "platine")

    def test_moves_page_matches_model(self):
        m = platine_machine("c13/pt-att")
        m.irq()
        buf, rows = self.check_moves(m)
        self.assertEqual((m.r16(0x04000040), m.r16(0x04000044), m.r16(0x04000048)),
                         (DA.tab_window[0], DA.tab_window[1], w.WININ_MOVES))
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0x8000)
        self.assertEqual(rows[g.PAL_PILL0][ab.I_CUR], p.RED)                 # Charge choisie : crochets rouges
        self.assertEqual(rows[g.PAL_PILL0 + 1][ab.I_CUR], p.GREEN)
        badge = rows[g.PAL_BADGE]
        self.assertIn(p.CREAM, badge)
        self.assertIn(p.EDGE, badge)

    def test_free_indices_of_the_badge(self):
        """Badge modifie : rangee 0 transparente, index libres varies -> fond creme, rangee 0 au contour."""
        for unused in ((3, 9), (5,), ()):
            m = platine_machine("c13/pt-att")
            badge = next(s for s in m.sprites() if (s.w, s.h) == (32, 16) and s.prio == 1 and s.x < 128)
            values = [v for v in range(1, 16) if v not in unused]
            raw = bytearray(256)
            for i in range(256):
                if i % 32 >= 4:                                              # rangee 0 de chaque tuile vide
                    raw[i] = values[i % len(values)] | values[(i * 7 + 3) % len(values)] << 4
            m.obj[badge.tile * 32:badge.tile * 32 + 256] = raw
            m.irq()
            _, rows = self.check_moves(m)
            row = rows[g.PAL_BADGE]
            free = unused[0] if unused else 1
            self.assertEqual(row[free], p.CREAM, unused)
            if len(unused) > 1:
                self.assertEqual(row[unused[1]], p.EDGE, unused)
            tiles = m.tiles()
            s0 = DA.badge_slots[0]
            v = ab.nib(tiles, (s0 % 32) * 8, (s0 // 32) * 8)
            self.assertEqual(row[v], p.EDGE if len(unused) > 1 else p.CREAM, unused)

    def test_pp_sit_between_the_badge_and_the_tab_edge(self):
        m = platine_machine("c13/pt-att")
        _, cells, sel = g.classify(m.sprites())
        px, (x0, y0, x1, y1) = g.ink(cells[sel]["pps"], bytes(m.obj), DA.pp_ink)
        rx, ry, rw, rh = DA.pp_rect
        left = rx + (rw - (x1 - x0 + 1)) // 2
        right = left + x1 - x0
        self.assertGreaterEqual(left, p.BADGE[0] + 32 + 2)
        self.assertLessEqual(right, p.TAB[0] + p.TAB[2] - 3)

    def test_commands_page_matches_model_in_three_languages(self):
        c = setup_rom("platine")
        for lang in ("fr", "en", "it"):
            spec = w.prepare(c["rom"], c["auto"], lang=lang, style="platine")
            m = Machine("c2/pt-cmd", spec=spec)
            m.irq()
            buf, slots, rows = g.render_commands_da(m.sprites(), bytes(m.obj), lang, DA)
            self.assertEqual(m.tiles(), bytes(buf), lang)
            self.assertEqual(m.bar_map(), expected_map(slots), lang)
            for r, colours in rows.items():
                self.assertEqual(m.row(r), list(colours), f"{lang} palette {r}")
            self.assertEqual(m.r16(0x04000040), w.WIN_CMD[0])

    def test_command_palettes_of_every_choice_are_in_the_data(self):
        c = setup_rom("platine")
        lay = w.layout_of(c["spec"])
        m = platine_machine("c2/pt-cmd")
        for sel in range(4):
            pa, pb = p.commands_palettes(sel)
            got = [m.mem.read(lay.cpal + 64 * sel + 2 * i, 2) for i in range(32)]
            self.assertEqual(got, list(pa) + list(pb), sel)

    def test_empty_slot_selected_keeps_the_tab(self):
        m = platine_machine("c3/pt-annuler")
        m.irq()
        self.assertEqual(g.classify(m.sprites())[2], 2)
        buf, rows = self.check_moves(m)
        uniq, slots = p.moves_art()
        for s in DA.badge_slots:
            self.assertEqual(buf[s * 32:s * 32 + 32], uniq[slots[s] & 0xFFF])
        self.assertEqual(rows[g.PAL_BADGE], p.base_row())

    def test_cancel_selected_shows_its_label_in_the_tab(self):
        m = platine_machine("c3/pt-annuler")
        for i, (x, y) in enumerate(((-1, 146), (113, 146), (-1, 176), (113, 176))):
            a = 0x07000400 + 8 * i
            m.w16(a, (m.r16(a) & ~0xFF) | y)
        m.irq()
        self.assertEqual(g.classify(m.sprites())[2], 4)
        buf, _ = self.check_moves(m)
        before = platine_machine("c3/pt-annuler")                         # meme page, case vide choisie
        before.irq()
        art = before.tiles()
        changed = {s for s in range(256) if buf[s * 32:s * 32 + 32] != art[s * 32:s * 32 + 32]}
        self.assertTrue(changed)
        self.assertTrue(all(s < 64 for s in changed), changed)                # seulement l'onglet

    def test_details_panel_with_l(self):
        m = platine_machine("c13/pt-att")
        m.w32(m.syms["G_KEYS"], w.KEY_L)
        m.irq()
        c = setup_rom("platine")
        d = w.dlayout_of(m.spec)
        oscd = m.spec.dblob[:d.psrc - m.spec.ddata]
        lay = w.layout_of(m.spec)
        scr = bytes(m.ram[lay.scratch - 0x02000000:lay.scratch - 0x02000000 + 256 * 32])
        badge = b"".join(scr[s * 32:s * 32 + 32] for s in DA.badge_slots)
        e = c["table"][g.name_hash(g.classify(m.sprites())[1][0], bytes(m.obj))]
        buf, cols = g.render_details(oscd, e.move, badge, e.osc_type)
        a = w.CHAR_ADDR - 0x06000000 + w.PANEL_TILE0 * 32
        self.assertEqual(bytes(m.vram[a:a + ab.PANEL_SLOTS * 32]), buf)
        m.w32(m.syms["G_KEYS"], 0)
        m.irq()
        self.assertEqual(m.r16(0x04000040), DA.tab_window[0])

    def test_osc_name_drawn_by_the_program_matches_draw_name(self):
        m = platine_machine("c13/pt-att")
        c = setup_rom("platine")
        lay = w.layout_of(m.spec)
        e = next(e for e in c["table"].values() if e.name == "Façade")
        n = m.mem.read(lay.ntab, 4)
        k = sorted(c["table"]).index(e.hash)
        off = m.mem.read(lay.ntab + 4 + 12 * k + 4, 2)
        a = lay.scratch - 0x02000000
        m.ram[a:a + 256 * 32] = bytes(256 * 32)
        cpu = armsim.Cpu(m.mem)
        cpu.r[13], cpu.r[14], cpu.r[0], cpu.r[1] = 0x02300000, 0x02000004, 1, lay.ntab + 4 + 12 * n + off
        cpu.run(m.syms["draw_osc"], 0x02000004)
        want = bytearray(256 * 32)
        x0, py0 = DA.pills[1]
        self.assertTrue(g.draw_name(want, e.name, (x0, ab.Y0 + py0, DA.pw, DA.ph), None, DA))
        self.assertEqual(bytes(m.ram[a:a + 256 * 32]), bytes(want))

    def test_leave_restores_everything(self):
        m = platine_machine("c13/pt-att")
        before = (bytes(m.pal[:0x200]), m.r16(0x0400000C), m.mem.read(0x04000000, 4))
        m.irq()
        m.set_loaded(14, False)
        m.irq()
        self.assertEqual((bytes(m.pal[:0x200]), m.r16(0x0400000C), m.mem.read(0x04000000, 4)), before)
        self.assertFalse(any(m.vram[0x1000:0x1800]))


if __name__ == "__main__":
    unittest.main()
