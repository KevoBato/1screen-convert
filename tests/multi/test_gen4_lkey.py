# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Touche L des details et languette « L Info » des barres Gen 4 (Platine, HeartGold x9, SoulSilver), retour
utilisateur 2026-12-02 : « sur chaque version faut que y ai la languette L pour la description de visible, et
qu'elle fonctionne bien avec la touche L ».

- L maintenue : panneau de details ; Y n'est plus utilisee (rendue au jeu) ;
- sur la page des attaques, L est retiree des touches du jeu AVANT l'ajustement du mode « L = A » des options
  (sinon L choisirait l'attaque) ; ailleurs, le jeu recoit L comme avant ;
- L+R reste l'echange : L maintenue (panneau) puis R -> page du jeu, barre et panneau effaces ;
- la languette est dessinee (forme de celle de Noire, touche « L ») et une fenetre la protege des sprites.
Les tests sur copies memoire et ROM privees sont sautes sans elles."""
import os
import struct
import unittest

from osc.universal import armasm, attack_bar as ab, gen4_bar as g, gen4_wide as w
from tests.multi import armsim
from tests.multi.test_gen4_wide import Machine, _have

GSYS = 0x021BF85C                                                         # gSystem de Platine FR
STUB = 0x02380000                                                         # fonction d'ajustement simulee


def lka_stub(gsys=GSYS):
    """Ajustement « L = A » du jeu, simule en ARM : L maintenue/appuyee/repetee -> A en plus."""
    src = f"""
stub:
        ldr r1, ={gsys:#x}
""" + "\n".join(f"""        ldr r0, [r1, #{off:#x}]
        tst r0, #0x200
        orrne r0, r0, #1
        str r0, [r1, #{off:#x}]""" for off in w.KEY_FIELDS) + """
        bx lr
        .pool
"""
    return armasm.assemble(src, STUB)


class Model(unittest.TestCase):
    def test_tab_has_the_l_key_and_no_y(self):
        px = g.tab_pixels()
        kx, ky, _, _ = g.key_rect()
        for dx, dy in g.L_GLYPH:
            self.assertEqual(px[(kx + dx, ky + dy)], (-1, ab.I_WHITE))
        for dx, dy in ((2, 2), (6, 2), (5, 3)):                           # branches du « Y » de Noire : effacees
            self.assertNotEqual(px[(kx + dx, ky + dy)][1], ab.I_WHITE)
        self.assertTrue(all(y < ab.Y0 for _, y in px))

    def test_tab_is_in_the_bar_art_and_inside_its_window(self):
        uniq, slots = g.moves_art()
        tx, th, tw, tht = ab.TAB
        rows = range((ab.Y0 - th - ab.REGION_Y) // 8, (ab.Y0 - ab.REGION_Y) // 8)
        cols = range(tx // 8, (tx + tw + 7) // 8)
        self.assertTrue(all(slots[r * 32 + c] & 0xFFF for r in rows for c in cols))
        (l, r), (t, b) = divmod(g.TAB_WINDOW[0], 256), divmod(g.TAB_WINDOW[1], 256)
        xs = [x for x, _ in g.tab_pixels()]
        ys = [y for _, y in g.tab_pixels()]
        self.assertEqual((l, r, t, b), (min(xs), max(xs) + 1, min(ys), max(ys) + 1))

    def test_details_key_is_l(self):
        self.assertEqual(w.KEY_DETAILS, w.KEY_L)
        self.assertEqual(w.KEY_L, 0x200)


class PpMargin(unittest.TestCase):
    """Retour utilisateur 2026-12-02 : « les lettres PP touchent le bord du carre blanc ». Aucun pixel des PP ne doit
    toucher le contour de la boite blanche : au moins 1 px de blanc partout, 2 px a gauche et a droite pour tous les
    PP du jeu (« PP 5/35 » .. « PP 40/40 », 51 px au plus, ombre comprise)."""

    def box(self):
        buf, _slots = g._base(g.moves_art())
        outline = {p for p, v in g.box_pixels().items() if v[1] == ab.I_DARK}
        return buf, outline

    def blit(self, width, height=11):
        buf, outline = self.box()
        px = {(x, y): ab.I_DARK for x in range(width) for y in range(height) if (x + y) % 3}
        px.update({(0, 0): ab.I_DARK, (width - 1, height - 1): ab.I_DARK})
        g.blit_centred(buf, px, (0, 0, width - 1, height - 1), g.PP_RECT)
        bx, by, bw, bh = g.BOX
        ink = {(x, y) for x in range(bx, bx + bw) for y in range(ab.Y0 + by + 2, ab.Y0 + by + bh - 1)
               if (x, y) not in outline and ab.nib(buf, x, y - ab.REGION_Y) == ab.I_DARK}
        return ink, outline

    def gaps(self, ink, outline):
        rows = {y for _, y in ink}
        left = min(min(x for x, y in ink if y == r) - max(o for o, oy in outline if oy == r and o < 224) - 1
                   for r in rows)
        right = min(min(o for o, oy in outline if oy == r and o > 224) - max(x for x, y in ink if y == r) - 1
                    for r in rows)
        return left, right

    def test_no_pp_pixel_touches_the_box_outline(self):
        for width in range(20, 54):
            ink, outline = self.blit(width)
            near = {(x + dx, y + dy) for x, y in ink for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
            self.assertFalse(near & outline, width)

    def test_two_pixels_left_and_right_for_every_pp_width_of_the_game(self):
        for width in range(20, 52):                                       # « PP 5/35 » .. « PP 40/40 »
            left, right = self.gaps(*self.blit(width))
            self.assertGreaterEqual(left, 2, width)
            self.assertGreaterEqual(right, 2, width)

    def test_box_keeps_its_centre_and_the_badge(self):
        bx, _, bw, _ = g.BOX
        abx, _, abw, _ = ab.BOX
        self.assertEqual(2 * bx + bw, 2 * abx + abw)                    # meme centre : badge toujours centre
        self.assertEqual(bw, abw + 2)
        self.assertLessEqual(bx + bw, 253)                                # 2 px de cadre a droite
        self.assertEqual(g.PP_RECT[2], bw - 4)


@unittest.skipUnless(_have(), "ROM / copies Platine absentes (laboratoire prive)")
class Platinum(unittest.TestCase):
    def machine(self):
        import dataclasses
        from tests.multi.test_gen4_wide import setup_rom
        spec = dataclasses.replace(setup_rom()["spec"], key_orig=STUB)
        m = Machine("c13/pt-att", spec=spec)
        stub = lka_stub()
        for i in range(0, len(stub), 4):
            m.w32(STUB + i, struct.unpack_from("<I", stub, i)[0])
        return m

    def hook(self, m, mode, keys):
        m.w32(m.syms["G_MODE"], mode)
        m.w32(m.syms["G_SEL"], 0xFF)
        for off in w.KEY_FIELDS:
            m.w32(GSYS + off, keys)
        cpu = armsim.Cpu(m.mem)
        cpu.r[13], cpu.r[14], cpu.r[1] = 0x02300000, 0x02000004, GSYS
        cpu.run(m.syms["key_hook"], 0x02000004)
        return [m.mem.read(GSYS + off, 4) for off in w.KEY_FIELDS], m.mem.read(m.syms["G_KEYS"], 4)

    def test_l_never_reaches_the_game_on_the_move_page_even_with_l_equals_a(self):
        fields, held = self.hook(self.machine(), 3, 0x200)
        self.assertEqual(fields, [0, 0, 0])                               # ni L, ni A (mode « L = A »)
        self.assertEqual(held, 0x200)                                     # mais L relevee pour les details

    def test_elsewhere_the_game_gets_l_as_before(self):
        for mode in (0, 2):
            fields, _ = self.hook(self.machine(), mode, 0x200)
            self.assertEqual(fields, [0x201, 0x201, 0x201], mode)          # L, et A par le mode du jeu

    def test_y_and_other_keys_still_reach_the_game_on_the_move_page(self):
        fields, held = self.hook(self.machine(), 3, 0x800 | 0x1 | 0x2)
        self.assertEqual(fields, [0x803] * 3)
        m = Machine("c13/pt-att")
        m.w32(m.syms["G_KEYS"], 0x800)                                    # Y maintenue : plus de panneau
        m.irq()
        mp = w.MAP_ADDR - 0x06000000 + ab.PANEL_ROW0 * 64
        self.assertFalse(any(m.vram[mp:mp + ab.PANEL_SLOTS * 2]))

    def test_l_held_then_r_swaps_and_clears_everything(self):
        m = Machine("c13/pt-att")
        m.w32(m.syms["G_KEYS"], w.KEY_L)
        m.w16(0x04000130, 0x3FF & ~0x200)                                 # L maintenue
        m.irq()
        mp = w.MAP_ADDR - 0x06000000 + ab.PANEL_ROW0 * 64
        self.assertTrue(any(m.vram[mp:mp + ab.PANEL_SLOTS * 2]))
        m.w16(0x04000130, 0x3FF & ~0x300)                                 # puis R : L+R
        m.irq()
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0)                  # page du jeu en haut
        self.assertFalse(any(m.vram[0x1000:0x1800]))                     # barre et panneau effaces
        self.assertEqual(m.mem.read(m.syms["G_MODE"], 4), 0)              # L de nouveau transmise au jeu
        m.w32(m.syms["G_KEYS"], 0)
        m.w16(0x04000130, 0x3FF)                                          # tout relache : reste sur la page du jeu
        m.irq()
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0)
        m.w16(0x04000130, 0x3FF & ~0x300)                                 # L+R de nouveau : la barre revient
        m.irq()
        m.w16(0x04000130, 0x3FF)
        m.irq()
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0x8000)
        self.assertEqual(m.mem.read(m.syms["G_MODE"], 4), 3)
        self.assertFalse(any(m.vram[mp:mp + ab.PANEL_SLOTS * 2]))         # L relachee : pas de panneau

    def test_real_pp_keep_two_white_pixels_from_the_outline(self):
        m = Machine("c13/pt-att")
        m.irq()
        a = w.MAP_ADDR - 0x06000000 + w.ROW0 * 64
        entries = struct.unpack("<256H", m.vram[a:a + 512])
        outline = {p for p, v in g.box_pixels().items() if v[1] == ab.I_DARK}

        def nib(x, y):
            s = (y - ab.REGION_Y) // 8 * 32 + x // 8
            t = entries[s] & 0x3FF
            byte = m.vram[w.CHAR_ADDR - 0x06000000 + t * 32 + (y % 8) * 4 + (x % 8) // 2]
            return byte >> 4 if x & 1 else byte & 15

        x0, y0, rw, rh = g.PP_RECT
        ink = {(x, y) for x in range(g.BOX[0], g.BOX[0] + g.BOX[2]) for y in range(y0, y0 + rh)
               if (x, y) not in outline and nib(x, y) in (ab.I_DARK, ab.I_KEY)}
        self.assertTrue(ink)
        self.assertGreaterEqual(min(x for x, _ in ink), g.BOX[0] + 3)      # 2 px de blanc a gauche
        self.assertLessEqual(max(x for x, _ in ink), g.BOX[0] + g.BOX[2] - 4)  # 2 px a droite

    def test_tab_is_drawn_and_shielded_on_the_move_page(self):
        m = Machine("c13/pt-att")
        m.irq()
        kx, ky, _, _ = g.key_rect()
        a = w.MAP_ADDR - 0x06000000 + w.ROW0 * 64
        entries = struct.unpack("<256H", m.vram[a:a + 512])
        for dx, dy in g.L_GLYPH:                                          # pixels du « L » en VRAM : blanc
            x, y = kx + dx, ky + dy
            s = (y - ab.REGION_Y) // 8 * 32 + x // 8
            t = entries[s] & 0x3FF
            self.assertEqual(entries[s] >> 12, g.PAL_FRAME)
            byte = m.vram[w.CHAR_ADDR - 0x06000000 + t * 32 + (y % 8) * 4 + (x % 8) // 2]
            self.assertEqual(byte >> 4 if x & 1 else byte & 15, ab.I_WHITE, (x, y))
        self.assertEqual(m.mem.read(0x04000000, 4) & 0x2000, 0x2000)
        self.assertEqual((m.r16(0x04000040), m.r16(0x04000044)), g.TAB_WINDOW)


HG_GSYS = 0x021D112C                                                      # gSystem de HeartGold / SoulSilver


@unittest.skipUnless(__import__("tests.multi.test_gen4_hgss", fromlist=["_have_dumps"])._have_dumps(),
                     "copie memoire HeartGold absente (laboratoire prive)")
class HeartGold(unittest.TestCase):
    def machine(self):
        import dataclasses
        from osc.universal import gen4_hgss as gh
        from tests.multi import test_gen4_hgss as th
        m = th.Machine()
        sites = dataclasses.replace(m.s, key_orig=STUB)                  # ajustement du jeu (Thumb) -> stub ARM
        image, syms, _spec = gh._assemble(sites, m.p.base, m.c["rom"])
        base = m.p.base - 0x02000000
        m.ram[base:base + len(image)] = image
        stub = lka_stub(HG_GSYS)
        m.ram[STUB - 0x02000000:STUB - 0x02000000 + len(stub)] = stub
        return m, syms

    def hook(self, m, syms, mode, keys):
        m.mem.write(syms["G_MODE"], mode, 4)
        for off in w.KEY_FIELDS:
            m.mem.write(HG_GSYS + off, keys, 4)
        cpu = armsim.Cpu(m.mem)
        cpu.r[13], cpu.r[14], cpu.r[1] = 0x02300000, 0x02000004, HG_GSYS
        cpu.run(syms["key_hook"], 0x02000004)
        return [m.mem.read(HG_GSYS + off, 4) for off in w.KEY_FIELDS], m.mem.read(syms["G_KEYS"], 4)

    def test_l_is_kept_from_the_game_only_on_the_move_page(self):
        m, syms = self.machine()
        self.assertEqual(self.hook(m, syms, 3, 0x200), ([0, 0, 0], 0x200))
        self.assertEqual(self.hook(m, syms, 0, 0x200)[0], [0x201] * 3)    # hors barre : L (et A si « L = A »)
        self.assertEqual(self.hook(m, syms, 3, 0x803)[0], [0x803] * 3)    # Y, A, B : au jeu

    def test_the_hook_is_wired_to_the_key_update(self):
        from osc.universal import gen4_hgss as gh
        from tests.multi import test_gen4_hgss as th
        c = th.setup()
        new = gh.patch_arm9(c["arm9"], c["sites"], c["plan"])
        site = c["sites"].key_site
        self.assertEqual(new[site:site + 4], gh.thumb_blx(0x02000000 + site, c["plan"].key_hook))
        self.assertEqual(c["plan"].spec.key_orig, 0x0201A5E9)


if __name__ == "__main__":
    unittest.main()
