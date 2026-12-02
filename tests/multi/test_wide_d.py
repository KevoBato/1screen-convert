# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Menu D elargi sur Noire : donnees et programme ARM execute par le simulateur (tests/multi/armsim.py)."""
import dataclasses
import random
import unittest

from osc.universal import armasm, attack_bar, details, swap, wide_d
from tests.multi import armsim

IRQ = 0x01FF80F0
GLOBAL, STRUCT, TABLE, BGPTR, BGS = 0x02100000, 0x02101000, 0x02102000, 0x02103000, 0x02104000
BG1_MAP = 0x06004800
BG2_MAP = 0x06000000 + wide_d.MAP_BLOCK * 0x800
PAL = 0x05000000 + wide_d.PAL_TOP * 32
SPEC = wide_d.WideD(0x100, BGPTR)
AUTO = swap.Auto("Black/White", 0, 24, (93, 94), GLOBAL, 4, 0x100, flip=(70, 91), wide_d=SPEC)
TILES, CELLS, PALETTES, SELECT = wide_d.data()


class Machine:
    def __init__(self, page_scroll=0, dispcnt_b=0x1713, cursor=(144, 239)):
        self.base = swap.stub_base(AUTO)
        self.blob, self.hook = wide_d.build(IRQ, AUTO, SPEC, self.base)
        self.mem = armsim.Mem()
        self.mem.add(self.base, self.blob, "itcm")
        self.mem.add(0x01FF8000, 0x100, "irq")
        self.mem.add(0x02000000, 0x400000, "ram")
        self.mem.add(0x04000000, 0x2000, "io")
        self.mem.add(0x05000000, 0x800, "pal")
        self.vram = self.mem.add(0x06000000, 0x20000, "bg-a")
        self.mem.add(0x06200000, 0x20000, "bg-b")
        self.mem.add(0x06600000, 0x4000, "obj-b")
        self.mem.add(0x07000000, 0x800, "oam")
        w32, w16 = (lambda a, v: self.mem.write(a, v, 4)), (lambda a, v: self.mem.write(a, v, 2))
        w32(GLOBAL, STRUCT)
        w32(STRUCT + 4, TABLE)
        w32(TABLE, 93)
        w32(TABLE + 4, 1)
        w32(BGPTR, BGS)
        w32(BGS + 4 * 0x2C + 0x14, page_scroll)
        w32(BGS + 2 * 0x2C + 0x14, 144)                       # defilement de BG2 du haut voulu par le jeu
        w32(0x04000000, 0x00111F18)
        w16(0x0400000A, 0x0910)
        w16(0x0400000C, 0x4A08)
        w32(0x04000050, 0x071F3D42)
        w32(0x04001000, dispcnt_b)
        w16(0x04000130, 0x3FF)
        w32(0x04000214, 1)
        w16(0x04000006, 192)                                  # VCOUNT : l'IRQ VBlank arrive a la ligne 192
        w16(0x04000304, 0x8203)
        for r in range(17, 24):
            for c in range(32):
                inside = 19 <= r <= 22 and 1 <= c <= 30
                w16(BG1_MAP + (r * 32 + c) * 2, 9 + (r - 19) * 30 + c - 1 if inside else 0x002 + r)
        for k in range(32):
            w16(PAL + 2 * k, 0x1000 + k)                      # palettes 11-12 d'origine reconnaissables
        w16(wide_d.BOX_FILL, 0x0000)                          # fond de la boite du jeu : noir
        w16(0x07000420, cursor[0])
        w16(0x0700042A, cursor[1])

    def irq(self):
        cpu = armsim.Cpu(self.mem)
        cpu.r[13], cpu.r[14] = 0x02300000, 0x01FF8000
        cpu.run(self.base, IRQ + 4)
        return cpu

    def key(self, keys):
        cpu = armsim.Cpu(self.mem)
        cpu.r[13], cpu.r[14] = 0x02300000, 0x01FF8000
        cpu.r[0], cpu.r[2], cpu.r[3] = keys << 16, 0x1234, 0x5678
        cpu.run(self.hook, 0x01FF8000)
        return cpu

    def r16(self, a):
        return self.mem.read(a, 2)

    def snapshot(self):
        return (self.r16(0x0400000C), self.mem.read(0x04000050, 4), [self.r16(PAL + 2 * k) for k in range(32)],
                [self.r16(BG1_MAP + (r * 32 + c) * 2) for r, c, _ in CELLS], self.r16(wide_d.BOX_FILL))


BG1_TILES = 0x06010000                                       # BG1CNT 0x0910 : tuiles au bloc 4


def write(m, row, cols, word=0x11111111):
    """Texte dans la fenetre : colonnes 1..cols des rangees row et row + 1 (tuiles 9 + 30 r + c - 1)."""
    for r in (row, row + 1):
        for c in range(1, cols + 1):
            m.mem.write(BG1_TILES + 32 * (9 + (r - 19) * 30 + c - 1) + 4 * (r % 8), word, 4)


def window_map(m):
    return {(r, c): m.r16(BG1_MAP + (r * 32 + c) * 2) for r in range(19, 23) for c in range(32)}


class Data(unittest.TestCase):
    def test_menu_d_data_is_one_bar_around_the_game_text(self):
        text = {(r, c) for r in range(19, 23) for c in range(1, 15)}
        self.assertEqual(len(CELLS), 32 * 6 - 14 * 4)
        self.assertEqual({(r, c) for r, c, _ in CELLS}, {(r, c) for r in range(18, 24) for c in range(32)} - text)
        self.assertEqual(len(TILES), 32 * 78)                 # 77 tuiles + la tuile 0 transparente
        self.assertEqual({e >> 12 for r, _, e in CELLS if r <= 20}, {wide_d.PAL_TOP})
        self.assertEqual({e >> 12 for r, _, e in CELLS if r >= 21}, {wide_d.PAL_BOTTOM})
        self.assertTrue(all(1 <= (e & 0x3FF) <= 77 for _, _, e in CELLS))
        self.assertEqual([len(s) for s in SELECT], [5] * 4)
        self.assertTrue(all(len(PALETTES[16 * h + 1:16 * h + 16]) == 15 for h in (0, 1)))
        self.assertEqual((wide_d.EVA, wide_d.EVB), (15, 1))
        self.assertEqual(wide_d.panel(), 0x1CE7)              # #38383c


class Program(unittest.TestCase):
    def test_command_page_shows_the_menu_on_bg2_over_the_scene(self):
        m = Machine()
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x8203)                           # pas d'echange
        self.assertEqual(m.r16(0x0400000C), wide_d.MAP_BLOCK << 8 | wide_d.CHAR_BLOCK << 2)
        self.assertEqual(m.mem.read(0x04000050, 4), (wide_d.EVB << 8 | wide_d.EVA) << 16 | 0x3946)
        self.assertEqual(m.mem.read(0x04000018, 4), 0)
        self.assertEqual(bytes(m.vram[0x18000:0x18000 + len(TILES)]), TILES)
        for r, c, e in CELLS:
            self.assertEqual(m.r16(BG2_MAP + (r * 32 + c) * 2), e)
            self.assertEqual(m.r16(BG1_MAP + (r * 32 + c) * 2), 0)             # boite du jeu masquee
        self.assertEqual(m.r16(BG2_MAP + (10 * 32 + 3) * 2), 0)                # hors zone : transparent
        self.assertEqual(m.r16(BG1_MAP + (20 * 32 + 3) * 2), 9 + 30 + 2)       # message du jeu intact
        self.assertEqual(m.r16(BG1_MAP + (22 * 32 + 14) * 2), 0x70)            # garde, dans la zone de texte
        self.assertEqual(m.r16(BG2_MAP + (20 * 32 + 3) * 2), 0)                # zone de texte : BG2 vide
        self.assertEqual(m.r16(wide_d.BOX_FILL), wide_d.panel())               # fond de boite = panneau

    def test_selection_rewrites_five_colours_of_the_chosen_pill(self):
        for sel, cursor in ((0, (22, 241)), (1, (143, 65)), (2, (144, 239)), (3, (151, 153))):
            m = Machine(cursor=cursor)
            m.irq()
            colours = list(PALETTES)
            for off, col in SELECT[sel]:
                colours[off // 2] = col
            self.assertEqual([m.r16(PAL + 2 * k) for k in range(32)], colours, sel)

    def test_leaving_the_page_restores_everything(self):
        m = Machine()
        before = m.snapshot()
        m.irq()
        m.mem.write(0x04001000, 0x1C13, 4)                                     # animation
        m.irq()
        self.assertEqual(m.snapshot(), before)
        self.assertEqual(m.mem.read(0x04000018, 4), 144)                       # defilement du jeu rendu

    def test_dpad_follows_the_grid_only_on_the_command_page(self):
        m = Machine()
        self.assertEqual(m.key(0x80).r[1], 0x80)
        m.irq()
        cpu = m.key(0x10 | 0x01)
        self.assertEqual(cpu.r[1], 0x20 | 0x01)
        self.assertEqual((cpu.r[2], cpu.r[3]), (0x1234, 0x5678))
        cpu = m.key(0x80)
        self.assertEqual(cpu.r[1], 0)
        self.assertTrue(cpu.z)
        m.mem.write(0x07000420, 22, 2)
        self.assertEqual(m.key(0x80).r[1], 0x10)
        self.assertEqual(m.key(0x10).r[1], 0x20)

    def test_move_page_and_bag_swap_like_before(self):
        for kw in ({"page_scroll": 256}, {"dispcnt_b": 0x1F10}):
            m = Machine(**kw)
            before = m.snapshot()
            m.irq()
            self.assertEqual(m.r16(0x04000304), 0x0203, kw)
            self.assertEqual(m.snapshot(), before, kw)

    def test_attack_animation_keeps_the_scene_on_top(self):
        m = Machine(dispcnt_b=0x1C13)                                          # fond Poke Ball seul (BG2, BG3)
        before = m.snapshot()
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x8203)
        self.assertEqual(m.snapshot(), before)

    def test_sliding_between_pages_keeps_the_scene_without_menu(self):
        m = Machine(page_scroll=96)
        before = m.snapshot()
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x8203)
        self.assertEqual(m.snapshot(), before)

    def test_lr_on_the_command_page_shows_the_bottom_menu_and_restores(self):
        m = Machine()
        before = m.snapshot()
        m.irq()
        m.mem.write(0x04000130, 0x0FF, 2)
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x0203)
        self.assertEqual(m.snapshot(), before)
        self.assertEqual(m.key(0x10).r[1], 0x10)

    def test_vcount_rewrites_the_palettes_after_the_game_and_is_given_back(self):
        m = Machine()
        m.mem.write(0x04000004, 0x0008, 2)                                     # DISPSTAT : IRQ VBlank
        m.mem.write(0x04000210, 0x0001, 4)                                     # IE : VBlank
        m.irq()
        self.assertEqual(m.r16(0x04000004), wide_d.VCOUNT_LINE << 8 | 0x28)
        self.assertEqual(m.mem.read(0x04000210, 4), 0x0005)
        menu = [m.r16(PAL + 2 * k) for k in range(32)]
        for k in range(32):
            m.mem.write(PAL + 2 * k, 0, 2)                                     # le jeu recopie ses palettes
        m.mem.write(wide_d.BOX_FILL, 0, 2)
        m.mem.write(0x04000214, 4, 4)                                          # IRQ VCount
        m.irq()
        self.assertEqual([m.r16(PAL + 2 * k) for k in range(32)], menu)
        self.assertEqual(m.r16(wide_d.BOX_FILL), wide_d.panel())
        m.mem.write(0x04000214, 1, 4)
        m.mem.write(0x04001000, 0x1C13, 4)
        m.irq()
        self.assertEqual((m.r16(0x04000004), m.mem.read(0x04000210, 4)), (0x0008, 0x0001))

    def test_thumb_hook_returns_shifted_keys_and_the_word_it_replaced(self):
        spec = wide_d.WideD(0x100, BGPTR, wide_d.B2W2)
        auto = swap.Auto("Black 2/White 2", 0, 28, (167, 168), GLOBAL, 4, 0x100, wide_d=spec)
        m = Machine()
        m.blob, m.hook = wide_d.build(IRQ, auto, spec, m.base)
        m.mem.regions[0] = (m.base, bytearray(m.blob), "itcm")
        m.mem.write(TABLE, 168, 4)                                             # combat de Noire 2
        m.irq()
        m.mem.write(0x02200000 + 0xC, 0xCAFE, 4)
        cpu = armsim.Cpu(m.mem)
        cpu.r[13], cpu.r[14], cpu.r[4] = 0x02300000, 0x01FF8000, 0x02200000
        cpu.r[0], cpu.r[2], cpu.r[3] = 0x10 | 0x01, 0x1234, 0x5678
        cpu.run(m.hook, 0x01FF8000)
        self.assertEqual((cpu.r[0], cpu.r[1]), ((0x20 | 0x01) << 16, 0xCAFE))
        self.assertEqual((cpu.r[2], cpu.r[3]), (0x1234, 0x5678))

    def test_hook_words(self):
        arm = wide_d.hook_word(wide_d.WideD(0, 0, wide_d.BW), 0x02035F3C, 0x01FFEE00)
        self.assertEqual(arm[3], 0xEB)
        h1, h2 = __import__("struct").unpack("<HH", wide_d.hook_word(wide_d.WideD(0, 0, wide_d.B2W2), 0x0203DCD4,
                                                                      0x01FFEE00))
        self.assertEqual((h1 >> 11, h2 >> 11), (0x1E, 0x1D))                 # blx
        off = ((h1 & 0x7FF) << 12 | (h2 & 0x7FF) << 1)
        off -= 1 << 23 if off & (1 << 22) else 0
        self.assertEqual(((0x0203DCD4 + 4) & ~3) + off, 0x01FFEE00)

    def test_move_page_puts_the_prompt_back_on_one_line(self):
        m = Machine(page_scroll=256)
        write(m, 19, 7)                                                        # « Que doit faire »
        write(m, 21, 4)                                                        # « Samurott ? »
        before = window_map(m)
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x0203)                           # echange comme avant
        after = window_map(m)
        blank = before[(22, 30)]
        for c in range(1, 5):
            self.assertEqual(after[(19, 7 + c)], before[(21, c)])
            self.assertEqual(after[(20, 7 + c)], before[(22, c)])
            self.assertEqual((after[(21, c)], after[(22, c)]), (blank, blank))
        self.assertEqual({k: v for k, v in after.items() if before[k] != v}.keys(),
                         {(r, c) for r in (19, 20) for c in range(8, 12)} | {(r, c) for r in (21, 22) for c in
                                                                             range(1, 5)})
        m.irq()
        self.assertEqual(window_map(m), after)                                 # stable tant que rien ne change
        m.mem.write(BGS + 4 * 0x2C + 0x14, 96, 4)                              # glissement vers les commandes
        m.irq()
        self.assertEqual(window_map(m), before)

    def test_new_text_or_command_page_gives_the_two_lines_back(self):
        m = Machine(page_scroll=256)
        write(m, 19, 7)
        write(m, 21, 4)
        before = window_map(m)
        m.irq()
        write(m, 19, 9, 0x77777777)                                            # le jeu ecrit un autre message
        m.irq()
        self.assertEqual(window_map(m), before)
        m.irq()                                                                # nouveau texte : recalcule
        self.assertEqual(window_map(m)[(19, 10)], before[(21, 1)])
        m.mem.write(BGS + 4 * 0x2C + 0x14, 0, 4)                               # retour a la page de commandes
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x8203)
        for (r, c), v in window_map(m).items():
            if 1 <= c <= 14:
                self.assertEqual(v, before[(r, c)], (r, c))                    # zone de texte intacte
        m.mem.write(0x04001000, 0x1C13, 4)                                     # fin du menu
        m.irq()
        self.assertEqual(window_map(m), before)

    def test_prompt_that_cannot_fit_on_one_line_stays_on_two(self):
        for first, second in ((27, 4), (5, 14), (0, 4), (6, 0)):
            m = Machine(page_scroll=256)
            write(m, 19, first)
            write(m, 21, second)
            before = window_map(m)
            m.irq()
            self.assertEqual(window_map(m), before, (first, second))

    def test_unexpected_text_window_falls_back_to_the_swap(self):
        m = Machine()
        m.mem.write(BG1_MAP + (19 * 32 + 1) * 2, 0x55, 2)
        before = m.snapshot()
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x0203)
        self.assertEqual(m.snapshot(), before)


BG2B_CNT = 2 << 8 | 6 << 2                                    # carte au bloc 2 (0x1000), tuiles au bloc 6 (0x18000)
BMP_TILE0 = 0x280
AB_MAP = BG2_MAP + attack_bar.REGION_ROW0 * 64
AB_PAL = 0x05000000 + attack_bar.PAL_BADGE * 32


def moves_page(m, sel=0, badges=(True, True, True, True), seed=1):
    """Page des attaques du bas comme Noire 2 : fenetre bitmap de BG2 (rangees 4-15), badges 32 x 16 en sprites
    8-11, curseur (sprite 4) ; -> (fenetre, badges) pour le modele attack_bar.render."""
    rnd = random.Random(seed)
    w16 = lambda a, v: m.mem.write(a, v, 2)                                    # noqa: E731
    m.mem.write(0x04001000, 0x1713 | 0x10, 4)                                  # BG2 du bas affiche, OBJ 1D 32 o
    w16(0x0400100C, BG2B_CNT)
    for r in range(4, 16):
        for c in range(32):
            w16(0x06201000 + (r * 32 + c) * 2, 13 << 12 | BMP_TILE0 + (r - 4) * 32 + c)
    bitmap = bytes(rnd.choice((0, 0, 0, 0x01, 0x12, 0x20, 0x21, 0x10, 0x33)) for _ in range(384 * 32))
    m.mem.regions[[r[2] for r in m.mem.regions].index("bg-b")][1][0x18000 + BMP_TILE0 * 32:
                                                                  0x18000 + BMP_TILE0 * 32 + len(bitmap)] = bitmap
    model = []
    for k, present in enumerate(badges):
        a = 0x07000400 + 8 * (8 + k)
        x, y = (18 if k % 2 == 0 else 146), (57 if k < 2 else 105)
        tile, pal = 300 + 8 * k, 8 + k
        if not present:
            w16(a, 0x0200)                                                     # cache
            model.append(None)
            continue
        w16(a, 0x4000 | y)
        w16(a + 2, 0x8000 | x)
        w16(a + 4, pal << 12 | tile)
        pix = bytes(rnd.choice((0x00, 0xEE, 0xFF, 0x55, 0x57, 0x75, 0x5E, 0x66 + k)) for _ in range(256))
        for i in range(0, 256, 2):
            w16(0x06600000 + tile * 32 + i, pix[i] | pix[i + 1] << 8)
        colours = [rnd.randrange(0x8000) for _ in range(16)]
        for i, c in enumerate(colours):
            w16(0x05000600 + pal * 32 + 2 * i, c)
        model.append((pix, colours))
    w16(0x07000420, 0x0000 | (31 if sel < 2 else 79))                       # curseur : sprite 4
    w16(0x07000422, 0x1000 | (0 if sel % 2 == 0 else 128))
    return bitmap, model


def bar_tiles(m):
    return bytes(m.vram[wide_d.AB_TILES_ADDR - 0x06000000:wide_d.AB_TILES_ADDR - 0x06000000 + attack_bar.SLOTS * 32])


def bar_palettes(m):
    m.mem.write(0x04000214, 4, 4)                                              # IRQ VCount (ligne 40)
    m.mem.write(0x04000006, wide_d.AB_VCOUNT, 2)
    m.irq()
    m.mem.write(0x04000214, 1, 4)
    m.mem.write(0x04000006, 192, 2)
    return [[m.r16(AB_PAL + 32 * p + 2 * i) for i in range(16)] for p in range(6)]


def field_machine(overlays):
    """Hors combat : table des overlays charges = `overlays` (id -> actif)."""
    m = Machine()
    for k in range(24):
        m.mem.write(TABLE + 8 * k, 0, 4)
        m.mem.write(TABLE + 8 * k + 4, 0, 4)
    for k, (ov, on) in enumerate(overlays.items()):
        m.mem.write(TABLE + 8 * k, ov, 4)
        m.mem.write(TABLE + 8 * k + 4, on, 4)
    return m


class FieldMenus(unittest.TestCase):
    """Menu X et sauvegarde de Noire / Noire 2 dessines en bas : terrain charge sans le C-Gear -> echange."""

    def test_field_with_cgear_is_left_alone(self):
        m = field_machine({10: 1, 20: 1, 29: 1})
        for _ in range(10):
            m.irq()
        self.assertEqual(m.r16(0x04000304), 0x8203)

    def test_menu_x_swaps_after_six_stable_frames_and_comes_back_at_once(self):
        m = field_machine({10: 1, 20: 1, 29: 0})
        for k in range(1, wide_d.FIELD_FRAMES):
            m.irq()
            self.assertEqual(m.r16(0x04000304), 0x8203, k)                    # pas d'eclair
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x0203)                           # menu du bas en haut
        m.mem.write(TABLE + 8 * 2 + 4, 1, 4)                                  # C-Gear de retour
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x8203)

    def test_hblank_interrupts_do_not_count_as_frames(self):
        m = field_machine({20: 1, 29: 0})
        m.mem.write(0x04000214, 2, 4)                                         # IRQ HBlank seulement
        for _ in range(3 * wide_d.FIELD_FRAMES):
            m.irq()
        self.assertEqual(m.r16(0x04000304), 0x8203)

    def test_lr_still_toggles_on_top_of_the_menu_rule(self):
        m = field_machine({20: 1, 29: 0})
        for _ in range(wide_d.FIELD_FRAMES):
            m.irq()
        m.mem.write(0x04000130, 0x0FF, 2)                                     # L+R
        m.irq()
        m.mem.write(0x04000130, 0x3FF, 2)
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x8203)                           # menu remis en bas a la main

    def test_without_field_overlay_nothing_changes(self):
        m = field_machine({70: 1})                                            # sac (gere par ses propres sites)
        for _ in range(10):
            m.irq()
        self.assertEqual(m.r16(0x04000304), 0x8203)


class AttackBar(unittest.TestCase):
    def test_art_fits_the_palettes_and_tiles(self):
        uniq, slots = attack_bar.art()
        self.assertEqual(len(slots), 256)
        self.assertLess(len(uniq), 128)
        self.assertEqual({e >> 12 for e in slots}, {10, 11, 12, 13, 14, 15})
        for s in attack_bar.badge_slots():
            self.assertEqual(slots[s] >> 12, attack_bar.PAL_BADGE)
        self.assertTrue(all(s not in attack_bar.badge_slots() for s in attack_bar.box_slots()
                            if slots[s] >> 12 != attack_bar.PAL_BADGE))

    def test_move_page_draws_the_bar_over_the_scene_without_swap(self):
        m = Machine(page_scroll=256)
        bitmap, badges = moves_page(m, sel=0)
        m.mem.write(0x04000000, 0x00111F18 | 0x200, 4)                         # BG1 (boite de texte) affiche
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x8203)                           # pas d'echange
        self.assertEqual(m.mem.read(0x04000000, 4) & 0x600, 0x400)              # BG2 affiche, BG1 cache
        self.assertEqual(m.r16(0x0400000C), wide_d.MAP_BLOCK << 8 | wide_d.CHAR_BLOCK << 2)
        self.assertEqual(m.mem.read(0x04000050, 4), (wide_d.EVB << 8 | wide_d.EVA) << 16 | 0x3946)
        self.assertEqual(m.r16(0x04000004) >> 8, wide_d.AB_VCOUNT)
        _, slots = attack_bar.art()
        for s in range(256):
            self.assertEqual(m.r16(AB_MAP + 2 * s), (slots[s] & 0xF000) | (wide_d.AB_TILE0 + s))
        self.assertEqual(m.r16(BG2_MAP + 2 * 5), 0)                            # au-dessus : transparent
        want, pals = attack_bar.render(bitmap, badges, 0)
        self.assertEqual(bar_tiles(m), want)
        self.assertEqual(bar_palettes(m), pals)

    def test_selection_redraws_the_box_and_the_colours(self):
        m = Machine(page_scroll=256)
        bitmap, badges = moves_page(m, sel=0)
        m.irq()
        for sel in (3, 1, 2):
            m.mem.write(0x07000420, 31 if sel < 2 else 79, 2)
            m.mem.write(0x07000422, 0x1000 | (0 if sel % 2 == 0 else 128), 2)
            m.irq()
            want, pals = attack_bar.render(bitmap, badges, sel)
            self.assertEqual(bar_tiles(m), want, sel)
            self.assertEqual(bar_palettes(m), pals, sel)

    def test_pulsing_cursor_left_of_the_screen_stays_on_the_left_column(self):
        m = Machine(page_scroll=256)
        bitmap, badges = moves_page(m, sel=2)
        m.mem.write(0x07000422, 0x1000 | 511, 2)                               # coin a x = -1 (pulsation)
        m.irq()
        self.assertEqual(bar_tiles(m), attack_bar.render(bitmap, badges, 2)[0])

    def test_missing_moves_are_grey_and_empty(self):
        m = Machine(page_scroll=256)
        bitmap, badges = moves_page(m, sel=2, badges=(True, False, None, True), seed=7)
        m.irq()
        want, pals = attack_bar.render(bitmap, badges, 2)
        self.assertEqual(bar_tiles(m), want)
        self.assertEqual(bar_palettes(m), pals)
        self.assertEqual(pals[0][1], attack_bar.COLOURS[attack_bar.I_PANEL])     # pas de badge : panneau

    def test_new_text_redraws_the_names(self):
        m = Machine(page_scroll=256)
        moves_page(m, sel=1)
        m.irq()
        bitmap, badges = moves_page(m, sel=1, seed=5)
        m.irq()
        self.assertEqual(bar_tiles(m), attack_bar.render(bitmap, badges, 1)[0])

    def test_leaving_the_move_page_gives_everything_back(self):
        m = Machine(page_scroll=256)
        moves_page(m)
        m.mem.write(0x04000000, 0x00111F18 | 0x200, 4)
        m.mem.write(0x04000004, 0x0008, 2)
        m.mem.write(0x04000210, 0x0001, 4)
        before = m.snapshot()
        m.irq()
        m.mem.write(0x04001000, 0x1C13, 4)                                     # animation : fin de la page
        m.irq()
        self.assertEqual(m.snapshot(), before)
        self.assertEqual(m.mem.read(0x04000000, 4) & 0x200, 0x200)              # BG1 rendu
        self.assertEqual((m.r16(0x04000004), m.mem.read(0x04000210, 4)), (0x0008, 0x0001))
        self.assertEqual(m.mem.read(0x04000018, 4), 144)

    def test_lr_on_the_move_page_shows_the_bottom_screen(self):
        m = Machine(page_scroll=256)
        moves_page(m)
        before = m.snapshot()
        m.irq()
        m.mem.write(0x04000130, 0x0FF, 2)
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x0203)
        self.assertEqual(m.snapshot(), before)

    def test_mix_matches_the_model(self):
        m = Machine()
        sym = armasm.assemble_symbols(wide_d.source(IRQ, AUTO, SPEC), m.base)[1]
        rnd = random.Random(3)
        for _ in range(40):
            a, b, t = rnd.randrange(0x8000), rnd.randrange(0x8000), rnd.choice((31, 46, 64, 128, 166, 255))
            cpu = armsim.Cpu(m.mem)
            cpu.r[13], cpu.r[14] = 0x02300000, 0x01FF8000
            cpu.r[0], cpu.r[1], cpu.r[2] = a, b, t
            cpu.run(sym["mix"], 0x01FF8000)
            self.assertEqual(cpu.r[0], attack_bar.mix(a, b, t), (a, b, t))


class FakeFont:
    """Police synthetique au format 5e generation (3 octets decalage / largeur / avance + 45 octets de pixels)."""

    def __init__(self, seed=2):
        rnd = random.Random(seed)
        self.default = 0
        self.glyphs, self.map = [], {}
        for g, code in enumerate(range(0x20, 0x7F)):
            px = bytearray(rnd.choice((0, 0, 0x40, 0x80, 0x55, 0x24, 0xA8)) for _ in range(45))
            width = rnd.randrange(3, 9)
            self.glyphs.append(bytes([rnd.randrange(0, 2), width, width + 1]) + bytes(px))
            self.map[code] = g


DET, SCR = 0x02181F20, 0x02195000
G, M, P, BPP = 0x02141130, 0x02246000, 0x02257000, 0x0225B000
Z = 0x0225F744                                                  # client du joueur
BPP2, BPP3 = 0x0225B428, 0x0225B64C                              # 2e et 3e Pokemon actifs (double, triple)
SPEC_D = wide_d.WideD(0x100, BGPTR, dataclasses.replace(wide_d.BW, moves=(G - GLOBAL, 0x350, 0x10, 8, 0x104, 14)), DET, SCR,
                       actor_global=G)
AUTO_D = dataclasses.replace(AUTO, wide_d=SPEC_D)
PANEL_VRAM = 0x0601B000


def details_blob():
    text = lambda s: [ord(c) for c in s] + [0xFFFF]                        # noqa: E731
    descs = [text(f"Description {i}") for i in range(300)]
    descs[57] = text("Une vague￾sur deux lignes")
    names = [text(f"Att{i}") for i in range(300)]
    moves = [bytes([i % 17, 0, i % 3, (i * 7) % 130, 101 if i % 5 == 0 else (i * 3) % 101]) for i in range(300)]
    moves[297] = bytes([30, 0, 1, 60, 90])                                # type hors table (romhack)
    moves[298] = bytes([3, 0, 1, 250, 100])                               # puissance > 150 (jauge plafonnee)
    moves[299] = bytes([4, 0, 1, 1, 100])                                 # puissance 1 = variable (« --- »)
    return details.pack(FakeFont(), descs, names, (text("POUVOIR"), text("PRECISION")), moves)


def details_machine(sel=1, ids=(206, 57, 14, 127), seed=1):
    m = Machine(page_scroll=256)
    m.blob, m.hook = wide_d.build(IRQ, AUTO_D, SPEC_D, m.base)
    m.mem.regions[0] = (m.base, bytearray(m.blob), "itcm")
    blob = details_blob()
    ram = m.mem.regions[[r[2] for r in m.mem.regions].index("ram")][1]
    ram[DET - 0x02000000:DET - 0x02000000 + len(blob)] = blob
    w32 = lambda a, v: m.mem.write(a, v, 4)                                  # noqa: E731
    w32(G, M)
    w32(M + 0x350, P)
    w32(P + 0xCC, BPP)                                                     # equipe : 1er Pokemon
    w32(P + 0x10, Z)
    w32(Z, P)
    w32(Z + 8, BPP)                                                        # acteur : celui qui choisit
    for k, i in enumerate(ids):
        m.mem.write(BPP + 0x104 + 14 * k, i, 2)
    bitmap, badges = moves_page(m, sel=sel, seed=seed)
    return m, blob, badges


def free_index(badge):
    if badge is None:
        return 1
    counts = [0] * 16
    for x in badge[0]:
        counts[x & 15] += 1
        counts[x >> 4] += 1
    return next((i for i in range(1, 16) if not counts[i]), 1)


def model_panel(blob, move, sel, badges, free):
    t = details.Blob(blob).type(move)
    if t >= len(attack_bar.TYPE_COLOURS):                                     # type inconnu : couleur du badge
        return attack_bar.render_details(blob, move, sel, badges, free)[0]
    typ = attack_bar.TYPE_COLOURS[t]
    return attack_bar.render_details(blob, move, sel, badges, free, typ)[0]


def panel(m):
    return bytes(m.vram[PANEL_VRAM - 0x06000000:PANEL_VRAM - 0x06000000 + attack_bar.PANEL_SLOTS * 32])


def panel_map(m):
    return [m.r16(BG2_MAP + attack_bar.PANEL_ROW0 * 64 + 2 * s) for s in range(attack_bar.PANEL_SLOTS)]


class Details(unittest.TestCase):
    def test_numbers_and_strings_of_the_block(self):
        d = details.Blob(details_blob())
        self.assertEqual(d.n, 300)
        self.assertEqual(d.info(57), (0, 57 * 7 % 130, 57 * 3 % 101))
        self.assertEqual(d.number(0), [d.dash] * 3)
        self.assertEqual(d.number(1, 255), [d.dash] * 3)                      # puissance variable (Retour)
        self.assertEqual(d.number(101), [d.dash] * 3)
        self.assertEqual(len(d.number(100)), 3)
        self.assertEqual(d.number(150, 255), [d.digits[1], d.digits[5], d.digits[0]])
        self.assertIn(details.NEWLINE, d.desc(57))

    def test_l_shows_the_details_of_the_chosen_move(self):
        m, blob, badges = details_machine(sel=1)
        m.irq()
        self.assertEqual(set(panel_map(m)), {0})                               # sans L : rien
        cpu = m.key(wide_d.KEY_DETAILS | 0x01)
        self.assertEqual(cpu.r[1], 0x01)                                        # L retiree au jeu
        m.irq()
        _, slots, _ = attack_bar.panel_art()
        self.assertEqual(panel_map(m), [(e & 0xF000) | (wide_d.PANEL_TILE0 + s) for s, e in enumerate(slots)])
        self.assertEqual(panel(m), model_panel(blob, 57, 1, badges, free_index(badges[1])))
        m.mem.write(0x07000420, 79, 2)                                         # autre attaque : redessine
        m.mem.write(0x07000422, 0x1000 | 128, 2)
        m.irq()
        self.assertEqual(panel(m), model_panel(blob, 127, 3, badges, free_index(badges[3])))
        _, dyn = attack_bar.render_details(blob, 127, 3, badges, free_index(badges[3]),
                                           attack_bar.TYPE_COLOURS[127 % 17])
        pal11 = bar_palettes(m)[1]
        self.assertEqual({i: pal11[i] for i in dyn}, dyn)                     # contour, jauges, icone
        m.key(0)
        m.irq()
        self.assertEqual(set(panel_map(m)), {0})

    def test_every_number_shape(self):
        for ids in ((5, 10, 20, 100), (0x3, 0x7, 0x0B, 0x13), (1, 17, 18, 15), (33, 50, 67, 84), (298, 299, 7, 8)):
            for sel in range(4):
                m, blob, badges = details_machine(sel=sel, ids=ids, seed=3)
                m.key(wide_d.KEY_DETAILS)
                m.irq()
                self.assertEqual(panel(m), model_panel(blob, ids[sel], sel, badges,
                                                                     free_index(badges[sel])), (ids, sel))

    def test_pills_take_the_osc_colour_of_each_move_type(self):
        ids = (206, 57, 14, 127)
        m, blob, badges = details_machine(sel=2, ids=ids)
        m.irq()
        bitmap = bytes(m.mem.read(0x06218000 + 0x280 * 32 + i, 1) for i in range(384 * 32))
        want, pals = attack_bar.render(bitmap, badges, 2, [i % 17 for i in ids])
        self.assertEqual(bar_tiles(m), want)
        self.assertEqual(bar_palettes(m), pals)

    def test_unknown_type_of_a_romhack_keeps_the_badge_colour(self):
        ids = (297, 57, 14, 127)                                               # 297 : type 30 (hors table)
        m, blob, badges = details_machine(sel=0, ids=ids)
        m.irq()
        bitmap = bytes(m.mem.read(0x06218000 + 0x280 * 32 + i, 1) for i in range(384 * 32))
        want = attack_bar.render(bitmap, badges, 0, [None, 57 % 17, 14 % 17, 127 % 17])[1]
        self.assertEqual(bar_palettes(m), want)

    def test_moves_that_do_not_match_the_badges_keep_the_badge_colours(self):
        m, blob, badges = details_machine(sel=0, ids=(206, 0, 14, 127))      # emplacement 1 : badge sans attaque
        m.irq()
        bitmap = bytes(m.mem.read(0x06218000 + 0x280 * 32 + i, 1) for i in range(384 * 32))
        want, pals = attack_bar.render(bitmap, badges, 0)
        self.assertEqual(bar_palettes(m), pals)

    def test_details_and_colours_follow_the_pokemon_that_chooses(self):
        """Double / triple : l'acteur (client du joueur + 8) n'est pas forcement le 1er de l'equipe."""
        for actor, ids in ((BPP2, (58, 249, 206, 19)), (BPP3, (94, 85, 7, 8))):
            m, blob, badges = details_machine(sel=1)
            for k, i in enumerate(ids):
                m.mem.write(actor + 0x104 + 14 * k, i, 2)
            m.mem.write(Z + 8, actor, 4)
            m.key(wide_d.KEY_DETAILS)
            m.irq()
            self.assertEqual(panel(m), model_panel(blob, ids[1], 1, badges, free_index(badges[1])), hex(actor))
            bitmap = bytes(m.mem.read(0x06218000 + 0x280 * 32 + i, 1) for i in range(384 * 32))
            got, want = bar_palettes(m), attack_bar.render(bitmap, badges, 1, [i % 17 for i in ids])[1]
            for i in (attack_bar.I_ICON, attack_bar.I_ICON_DK, attack_bar.I_ACCENT):  # couleurs du panneau
                got[1][i] = want[1][i]
            self.assertEqual(got, want)

    def test_actor_change_redraws_the_bar_colours(self):
        m, blob, badges = details_machine(sel=0)
        m.irq()
        for k, i in enumerate((58, 249, 206, 19)):
            m.mem.write(BPP2 + 0x104 + 14 * k, i, 2)
        m.mem.write(Z + 8, BPP2, 4)                                            # rotation / acteur suivant
        m.mem.write(0x07000420, 31, 2)                                         # le jeu redessine la page
        m.irq()
        bitmap = bytes(m.mem.read(0x06218000 + 0x280 * 32 + i, 1) for i in range(384 * 32))
        want = attack_bar.render(bitmap, badges, 0, [i % 17 for i in (58, 249, 206, 19)])[1]
        self.assertEqual(bar_palettes(m), want)

    def test_client_that_does_not_point_back_is_refused(self):
        m, _, _ = details_machine()
        m.mem.write(Z, P + 4, 4)                                               # [Z] != conteneur
        m.key(wide_d.KEY_DETAILS)
        m.irq()
        self.assertEqual(set(panel_map(m)), {0})

    def test_target_page_without_badges_is_shown_full_screen(self):
        m = Machine(page_scroll=256)
        moves_page(m, badges=(False, False, False, False))                    # page des cibles (double)
        before = m.snapshot()
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x0203)                           # echange plein ecran
        self.assertEqual(m.snapshot(), before)

    def test_palettes_are_written_once_per_frame_by_the_first_early_interrupt(self):
        """Le jeu ne fait pas toujours passer son IRQ VCount par OS_IrqHandler : une IRQ HBlank (ou autre) avant
        la ligne 44 suffit ; une seule ecriture par image ; rien apres la ligne 44."""
        m, blob, badges = details_machine(sel=0)
        m.irq()                                                                # VBlank : rendu, drapeau remis a 0
        pal = AB_PAL + 32 * 1 + 2 * attack_bar.I_FRAME
        for line, expect in ((60, 0x1234), (12, attack_bar.COLOURS[attack_bar.I_FRAME])):
            m.mem.write(pal, 0x1234, 2)                                        # le jeu recopie son tampon
            m.mem.write(0x04000214, 2, 4)                                      # IRQ HBlank
            m.mem.write(0x04000006, line, 2)
            m.irq()
            self.assertEqual(m.r16(pal), expect, line)
        m.mem.write(pal, 0x1234, 2)
        m.mem.write(0x04000006, 20, 2)
        m.irq()                                                                # deja ecrite pour cette image
        self.assertEqual(m.r16(pal), 0x1234)
        m.mem.write(0x04000214, 1, 4)
        m.mem.write(0x04000006, 192, 2)
        m.irq()                                                                # image suivante
        m.mem.write(0x04000214, 2, 4)
        m.mem.write(0x04000006, 5, 2)
        m.irq()
        self.assertEqual(m.r16(pal), attack_bar.COLOURS[attack_bar.I_FRAME])

    def test_bad_pointer_or_move_shows_nothing(self):
        for broken in ("null", "move"):
            m, _, _ = details_machine()
            if broken == "null":
                m.mem.write(M + 0x350, 0, 4)
            else:
                m.mem.write(BPP + 0x104 + 14, 999, 2)
            m.key(wide_d.KEY_DETAILS)
            m.irq()
            self.assertEqual(set(panel_map(m)), {0}, broken)

    def test_l_is_left_to_the_game_outside_the_move_page(self):
        m = Machine()
        self.assertEqual(wide_d.KEY_DETAILS, wide_d.KEY_L)
        self.assertEqual(m.key(wide_d.KEY_L).r[1], wide_d.KEY_L)
        self.assertEqual(m.key(wide_d.KEY_Y).r[1], wide_d.KEY_Y)


class LKey(unittest.TestCase):
    """Demande utilisateur 2026-12-02 : languette « L » visible, details avec la touche L (et plus Y)."""

    def test_y_goes_to_the_game_on_the_move_page_and_shows_nothing(self):
        m, _, _ = details_machine(sel=1)
        m.irq()
        cpu = m.key(wide_d.KEY_Y | 0x01)
        self.assertEqual(cpu.r[1], wide_d.KEY_Y | 0x01)                          # Y rendue au jeu
        m.irq()
        self.assertEqual(set(panel_map(m)), {0})

    def test_only_l_is_masked_on_the_move_page(self):
        m, _, _ = details_machine(sel=1)
        m.irq()
        for keys in (wide_d.KEY_L, wide_d.KEY_L | wide_d.KEY_R, wide_d.KEY_L | 0x0F):
            self.assertEqual(m.key(keys).r[1], keys & ~wide_d.KEY_L, hex(keys))

    def test_l_with_r_shows_no_panel(self):
        m, _, _ = details_machine(sel=1)
        m.irq()
        m.key(wide_d.KEY_L | wide_d.KEY_R)
        m.irq()
        self.assertEqual(set(panel_map(m)), {0})                               # L+R : echange, pas de panneau

    def test_l_then_r_swaps_screens_and_releasing_l_hides_the_panel(self):
        m, _, _ = details_machine(sel=1)
        m.irq()
        m.key(wide_d.KEY_L)
        m.irq()
        self.assertNotEqual(set(panel_map(m)), {0})                            # L seule : panneau
        bg2cnt_bar = m.r16(0x0400000C)
        m.mem.write(0x04000130, 0x0FF, 2)                                      # L+R appuyees (registre materiel)
        m.key(wide_d.KEY_L | wide_d.KEY_R)
        m.irq()
        self.assertEqual(m.r16(0x04000304), 0x0203)                            # ecran du bas en haut
        self.assertNotEqual(m.r16(0x0400000C), bg2cnt_bar)                     # barre et panneau rendus au jeu
        m.mem.write(0x04000130, 0x3FF, 2)                                      # relachees
        m.key(0)
        m.irq()
        m.mem.write(0x04000130, 0x0FF, 2)                                      # L+R de nouveau : retour
        m.irq()
        m.mem.write(0x04000130, 0x3FF, 2)
        m.irq()
        self.assertNotEqual(m.r16(0x04000304), 0x0203)
        self.assertEqual(m.r16(0x0400000C), bg2cnt_bar)                        # barre revenue
        self.assertEqual(set(panel_map(m)), {0})                               # L relachee : pas de panneau

    def test_the_tab_shows_an_l_keycap(self):
        tx, th, _, _ = attack_bar.TAB
        kx, ky = tx + 7, attack_bar.Y0 - th + 3
        r = attack_bar.roles()
        white = {(x - kx, y - ky) for (x, y), (_, i) in r.items()
                 if i == attack_bar.I_WHITE and kx <= x < kx + 10 and ky <= y < ky + 9}
        self.assertEqual(white, {(3, j) for j in range(2, 7)} | {(4, 6), (5, 6), (6, 6)})   # « L », pas « Y »



def region_pixel(buf, x, y):
    """Index de palette du pixel (x, y) ecran dans le tampon de la zone (cases 32 x 8, 4 bpp)."""
    ry = y - attack_bar.REGION_Y
    s = (ry // 8) * 32 + x // 8
    b = buf[s * 32 + (ry % 8) * 4 + (x % 8) // 2]
    return (b >> 4) if x & 1 else (b & 15)


class PPMargin(unittest.TestCase):
    """Retour utilisateur 2026-12-02 : « les lettres PP touchent le bord du carre ». Aucun pixel du « PP xx/yy »
    recopie du jeu ne doit etre a moins de 2 px du contour de la boite (au moins 2 px de fond entre les deux)."""

    OUTLINE = attack_bar.edge(attack_bar.rounded(attack_bar.BOX_G5[0], attack_bar.Y0 + attack_bar.BOX_G5[1],
                                                 attack_bar.BOX_G5[2], attack_bar.BOX_G5[3], 2))

    def ink_window(self, m, cols):
        """Fenetre bitmap du bas : encre (corps 1 / ombre 2) dans les colonnes `cols` des quatre PP, partout ailleurs
        du bruit sans encre ; le jeu dessine « PP xx/yy » a gauche ou a droite selon la largeur."""
        raw = bytearray(384 * 32)
        for k in range(4):
            qx, qy = (k & 1) * 128, (k >> 1) * 48
            for y in range(qy + 20, qy + 48):
                for x in cols:
                    v = 1 + ((x + y) & 1)
                    i = (y // 8 * 32 + (qx + x) // 8) * 32 + (y % 8) * 4 + ((qx + x) % 8) // 2
                    raw[i] |= v << (4 * ((qx + x) & 1))
        m.mem.regions[[r[2] for r in m.mem.regions].index("bg-b")][1][
            0x18000 + BMP_TILE0 * 32:0x18000 + BMP_TILE0 * 32 + len(raw)] = raw
        return bytes(raw)

    def check(self, buf, label):
        bx, by, bw, bh = attack_bar.BOX_G5
        ink = {(x, y) for y in range(attack_bar.Y0 + by + 2, attack_bar.Y0 + by + bh - 2)
               for x in range(bx + 1, bx + bw - 1)
               if (x, y) not in self.OUTLINE and region_pixel(buf, x, y) in (attack_bar.I_WHITE, attack_bar.I_DARK)
               and (x, y)[1] >= 168}
        self.assertTrue(ink, label)
        near = [(x, y) for x, y in ink for ox, oy in self.OUTLINE if max(abs(x - ox), abs(y - oy)) < 3]
        self.assertEqual(near, [], label)

    def test_pp_text_keeps_two_pixels_from_the_box_outline(self):
        widths = {"Noire, PP 40/40": range(52, 105), "Noire 2, PP 40/40": range(53, 105),
                  "a gauche, etroit": range(52, 85), "a droite, etroit": range(73, 105),
                  "debordant (pire cas)": range(40, 128)}
        for label, cols in widths.items():
            for sel in (0, 3):
                m = Machine(page_scroll=256)
                _, badges = moves_page(m, sel=sel)
                bitmap = self.ink_window(m, cols)
                m.irq()
                self.assertEqual(bar_tiles(m), attack_bar.render(bitmap, badges, sel)[0], label)   # ARM = modele
                self.check(bar_tiles(m), f"{label}, attaque {sel}")
                if "pire" not in label:                       # texte reel du jeu (x 52-104, rangees 28-38) : rien rogne
                    dx0, dy0 = attack_bar.PP_DST[0] - 52, attack_bar.PP_DST[1] - 26
                    for x in cols:
                        for y in range(28, 39):
                            want = attack_bar.I_WHITE if (x + y) & 1 == 0 else attack_bar.I_DARK
                            self.assertEqual(region_pixel(bar_tiles(m), dx0 + x, dy0 + y), want, (label, x, y))

    def test_box_is_wider_and_the_badge_does_not_move(self):
        self.assertEqual(attack_bar.BOX_G5, (attack_bar.BOX[0] - 2, attack_bar.BOX[1], attack_bar.BOX[2] + 3,
                                             attack_bar.BOX[3]))
        self.assertEqual(attack_bar.BADGE, (208, 152))
        self.assertEqual(attack_bar.PP_DST, (197, 169, 53, 15))
        self.assertEqual(attack_bar.blits()[4][:2], (52, 26))                       # tout le texte du jeu recopie


if __name__ == "__main__":
    unittest.main()
