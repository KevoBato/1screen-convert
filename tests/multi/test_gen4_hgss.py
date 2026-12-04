# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Barre des attaques HeartGold (crossover-x9, gen4_hgss / hgss_movebar).

Tests synthetiques (encodages) et tests de laboratoire sur la VRAIE sortie x7 et une VRAIE copie de la memoire du
jeu en combat (page des attaques, releve HG-X7-4) : programme ARM execute par le simulateur et compare au modele
gen4_bar au pixel pres. ROM et copies privees : sans elles (OSC_HG_X7, OSC_HG_DUMPS), ces tests sont sautes."""
import hashlib
import os
import pathlib
import struct
import unittest

from osc.adapters import hgss_movebar as mb
from osc.universal import gen4_bar as g, gen4_hgss as gh, gen4_names as gn, gen4_wide as w, swap
from tests.multi import armsim

X7 = os.environ.get("OSC_HG_X7", "")                    # sortie x7 a558ec7e (privee, labo)
DUMPS = os.environ.get("OSC_HG_DUMPS", "")              # hg-att.ram / .vram / .pal (prives, labo)
X9_SHA = "1ccd9aed9154a800af0dd07e9d11c2d9750931a4a6dd96b7a54a438b5a95858a"     # DA HG / SS (hgss_da)
DA = g.da_of("hgss")
COMMAND_DUMPS = {0: "hg-cmd-attaque", 1: "hg-cmd-sac", 2: "hg-cmd-pokemon", 3: "hg-cmd-fuite"}   # releve HGCMD-2
ARENA_LO_SEEN = 0x023C0130                              # bas de l'arene principale releve en combat (x7)


def _have_rom():
    return bool(X7) and os.path.exists(X7)


def _have_dumps():
    return _have_rom() and bool(DUMPS) and os.path.exists(os.path.join(DUMPS, "hg-att.ram"))


_C = {}


def setup():
    if "plan" not in _C:
        import ndspy.rom
        data = pathlib.Path(X7).read_bytes()
        rom = ndspy.rom.NintendoDSRom(data)
        arm9 = bytes(rom.arm9)
        ovs = {i: (o.ramAddress, len(o.data) + o.bssSize) for i, o in rom.loadArm9Overlays().items()}
        sites, plan = gh.plan(data[:0x200], arm9, ovs, rom)
        _C.update(data=data, rom=rom, arm9=arm9, ovs=ovs, sites=sites, plan=plan,
                  table={e.hash: e for e in gn.entries(rom, "HeartGold")})
    return _C


class Encodings(unittest.TestCase):
    def test_thumb_blx_reaches_an_arm_target(self):
        site, target = 0x02000DB0, 0x023C57DC
        hi, lo = struct.unpack("<HH", gh.thumb_blx(site, target))
        self.assertEqual((hi >> 11, lo >> 11), (0x1E, 0x1D))
        off = ((hi & 0x7FF) << 12) | ((lo & 0x7FF) << 1)
        off -= 1 << 23 if off & (1 << 22) else 0
        self.assertEqual(((site + 4) & ~3) + off, target)

    def test_thumb_blx_refuses_unaligned_or_far_targets(self):
        with self.assertRaises(gh.BarError):
            gh.thumb_blx(0x02000DB0, 0x023C57DE)
        with self.assertRaises(gh.BarError):
            gh.thumb_blx(0x02000DB0, 0x02800000)

    def test_rec_key_rounds_rows_to_32_pixels(self):
        text = gh.rec_key(0x02300000)
        self.assertIn("add r0, r0, #8", text)
        self.assertIn("lsr #5", text)

    def test_model_orders_hg_cells_by_row_then_column(self):
        S = g.Sprite
        badges = [S(0, 144, 52, 32, 16, 0, 0, 1, 0, 0), S(1, 16, 53, 32, 16, 0, 0, 1, 0, 0),
                  S(2, 144, 115, 32, 16, 0, 0, 1, 0, 0), S(3, 16, 116, 32, 16, 0, 0, 1, 0, 0)]
        page, cells, _sel = g.classify(badges)
        self.assertEqual(page, "moves")
        self.assertEqual([(c["badge"].x, c["badge"].y) for c in cells], [(16, 53), (144, 52), (16, 116), (144, 115)])


@unittest.skipUnless(_have_rom(), "sortie x7 HeartGold absente (laboratoire prive)")
class Patch(unittest.TestCase):
    def test_output_is_the_pinned_x9_and_reproducible(self):
        c = setup()
        chosen = mb.PATCH_SETS[mb.GEN4_MOVE_BAR]
        a = mb.apply(c["data"], chosen)
        self.assertEqual(hashlib.sha256(a).hexdigest(), X9_SHA)
        self.assertEqual(a, mb.apply(c["data"], chosen))

    def test_only_five_places_of_the_arm9_change(self):
        c = setup()
        sites, p = c["sites"], c["plan"]
        new = gh.patch_arm9(c["arm9"], sites, p)
        lo, le = struct.unpack_from("<II", new, gh.AUTOLOAD_LIST)
        self.assertEqual(gh.ENTRY.unpack_from(new, le - 0x02000000 - 12), (p.base, len(p.image), 0))
        self.assertEqual(new[sites.list_off:sites.list_off + len(p.image)], p.image)
        self.assertEqual(lo - 0x02000000, sites.list_off + len(p.image))
        self.assertEqual(struct.unpack_from("<I", new, sites.hi_literal)[0], p.base)
        self.assertEqual(struct.unpack_from("<I", c["arm9"], sites.hi_literal)[0], gh.ARENA_HI)
        site = gh.MAIN_LOOP_SITE - 0x02000000
        self.assertEqual(new[site:site + 4], gh.thumb_blx(gh.MAIN_LOOP_SITE, p.frame_entry))
        self.assertEqual(struct.unpack_from("<I", new, sites.irq_off)[0], swap.branch(sites.irq_addr, p.entry))
        self.assertEqual(sites.key_site + 0x02000000, 0x0201A556)          # bl de la mise a jour des touches
        self.assertEqual(new[sites.key_site:sites.key_site + 4], gh.thumb_blx(0x0201A556, p.key_hook))
        old_img = c["arm9"][:sites.list_off]
        changed = {i for i in range(0, len(old_img), 2) if new[i:i + 2] != old_img[i:i + 2]}
        allowed = set()
        for a, n in ((gh.AUTOLOAD_LIST, 8), (site, 4), (sites.irq_off, 4), (sites.hi_literal, 4),
                     (sites.key_site, 4)):
            allowed |= set(range(a, a + n, 2))
        self.assertTrue(changed <= allowed, sorted(changed - allowed))
        self.assertIn(sites.key_site, changed)

    def test_main_loop_wrapper_calls_the_hook_then_the_screen_choice(self):
        c = setup()
        p = c["plan"]
        syms = gh._assemble(c["sites"], p.base, c["rom"])[1]
        img = p.image
        start, end = syms["frame_entry"] - p.base, syms["hg_pow"] - p.base
        targets = []
        for off in range(start, end, 4):
            word = struct.unpack_from("<I", img, off)[0]
            if word >> 24 == 0xEB:                                        # bl (toujours)
                d = word & 0xFFFFFF
                d -= 1 << 24 if d & (1 << 23) else 0
                targets.append(p.base + off + 8 + 4 * d)
        self.assertEqual(targets, [syms["hg_pow"]])
        ldr = struct.unpack_from("<I", img, start + 4)[0]                  # ldr ip, =OneScreen_Frame | 1
        self.assertEqual(ldr & 0xFFFFF000, 0xE59FC000)
        self.assertEqual(struct.unpack_from("<I", img, start + 4 + 8 + (ldr & 0xFFF))[0], gh.FRAME | 1)
        self.assertEqual(struct.unpack_from("<I", img, start + 8)[0], 0xE12FFF3C)   # blx ip

    def test_the_zone_stays_inside_the_never_used_top_of_the_arena(self):
        p = setup()["plan"]
        self.assertGreater(p.base, ARENA_LO_SEEN)
        self.assertLessEqual(p.base + len(p.image), gh.ARENA_HI)
        self.assertEqual(p.base % gh.ALIGN, 0)
        self.assertTrue(p.base <= p.entry < p.spec.data < p.spec.ddata < p.base + len(p.image))

    def test_sites_are_refused_when_anything_differs(self):
        c = setup()
        a9 = bytearray(c["arm9"])
        site = gh.MAIN_LOOP_SITE - 0x02000000
        a9[site:site + 4] = bytes(4)
        with self.assertRaises(gh.BarError):
            gh.find_sites(c["data"][:0x200], bytes(a9), c["ovs"])
        a9 = bytearray(c["arm9"])
        struct.pack_into("<I", a9, c["sites"].payload_img + 4, 35)
        with self.assertRaises(gh.BarError):
            gh.find_sites(c["data"][:0x200], bytes(a9), c["ovs"])
        a9 = bytearray(c["arm9"])
        struct.pack_into("<I", a9, 0x100, gh.ARENA_HI)                    # deuxieme litteral candidat
        with self.assertRaises(gh.BarError):
            gh.find_sites(c["data"][:0x200], bytes(a9), c["ovs"])

    def test_wrong_base_or_options_are_refused(self):
        c = setup()
        chosen = mb.PATCH_SETS[mb.GEN4_MOVE_BAR]
        with self.assertRaises(mb.MoveBarError) as e:
            mb.apply(c["data"][:-1] + b"\x01", chosen)
        self.assertEqual(e.exception.code, mb.BASE_MISMATCH)
        with self.assertRaises(mb.MoveBarError):
            mb.check_options({"ui_layer": "gba-compact-grid", "resource_set": "xmenu-no-band"}, chosen)
        mb.check_options(dict(mb.X7_OPTIONS), chosen)


class Machine:
    """Programme HG a sa vraie adresse, RAM / VRAM / OAM / palettes d'une vraie copie en combat."""

    def __init__(self, name="hg-att"):
        c = setup()
        p, s = c["plan"], c["sites"]
        self.p, self.s, self.c = p, s, c
        ram = bytearray(pathlib.Path(f"{DUMPS}/{name}.ram").read_bytes())
        vram = pathlib.Path(f"{DUMPS}/{name}.vram").read_bytes()
        pal = pathlib.Path(f"{DUMPS}/{name}.pal").read_bytes()
        ram[p.base - 0x02000000:p.base - 0x02000000 + len(p.image)] = p.image
        self.mem = armsim.Mem()
        self.itcm = self.mem.add(0x01FF8000, 0x8000, "itcm")
        struct.pack_into("<H", self.itcm, gh.FRAME - 0x01FF8000, 0x4770)            # OneScreen_Frame : bx lr
        self.ram = self.mem.add(0x02000000, bytes(ram), "ram")
        self.io = self.mem.add(0x04000000, 0x2000, "io")
        self.pal = self.mem.add(0x05000000, pal[:0x800], "pal")
        self.vram = self.mem.add(0x06000000, vram[:0x20000], "bg-a")
        self.obj = self.mem.add(0x06600000, vram[640 * 1024:656 * 1024], "obj-b")
        self.oam = self.mem.add(0x07000000, pal[0x800:0x1000], "oam")
        self.pal0 = bytes(pal[:0x800])
        for a, v, n in ((0x04000000, 0x00111F18, 4), (0x0400000C, 0xC20D, 2), (0x04000004, 0x0008, 2),
                        (0x04000210, 0x00040049, 4), (0x04001000, 0x00011510, 4), (0x04000130, 0x3FF, 2),
                        (0x04000304, 0x020F, 2), (0x04000006, 192, 2)):
            self.mem.write(a, v, n)

    def irq(self, flags=1):
        self.mem.write(0x04000214, flags, 4)
        cpu = armsim.Cpu(self.mem)
        cpu.r[13], cpu.r[14] = 0x02300000, 0x01FF8000
        cpu.run(self.p.entry, self.s.irq_addr + 4, limit=20_000_000)
        return cpu

    def hg_pow(self, want):
        """Le corps de l'enveloppe de la boucle principale apres OneScreen_Frame (Thumb, non simule)."""
        syms = gh._assemble(self.s, self.p.base, self.c["rom"])[1]
        cpu = armsim.Cpu(self.mem)
        cpu.r[0], cpu.r[13], cpu.r[14] = want, 0x02300000, 0x02000DB4
        cpu.run(syms["hg_pow"], 0x02000DB4, limit=1_000_000)

    def r16(self, a):
        return self.mem.read(a, 2)

    def p_sym(self, name):
        if not hasattr(self, "_syms"):
            self._syms = gh._assemble(self.s, self.p.base, self.c["rom"])[1]
        return self._syms[name]

    def tiles(self):
        a = w.CHAR_ADDR - 0x06000000 + 32
        return bytes(self.vram[a:a + 256 * 32])

    def bar_map(self):
        a = w.MAP_ADDR - 0x06000000 + w.ROW0 * 64
        return list(struct.unpack("<256H", self.vram[a:a + 512]))

    def row(self, r):
        return list(struct.unpack("<16H", self.pal[r * 32:r * 32 + 32]))


@unittest.skipUnless(_have_dumps(), "copie memoire HeartGold absente (laboratoire prive)")
class RealDump(unittest.TestCase):
    def test_moves_page_matches_the_model_and_the_scene_comes_back_on_top(self):
        m = Machine()
        m.irq()
        sprites = g.parse(bytes(m.oam[0x400:0x800]))
        buf, slots, rows = g.render_moves(sprites, bytes(m.obj), bytes(m.pal0[0x600:0x800]), table=m.c["table"],
                                          da=DA)
        self.assertEqual(m.tiles(), bytes(buf))
        self.assertEqual(m.bar_map(), [0 if e == 0 else (e >> 12) << 12 | (1 + s) for s, e in enumerate(slots)])
        for r, colours in rows.items():
            self.assertEqual(m.row(r), list(colours), f"palette {r}")
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0x8000)          # moteur A (la scene) en haut
        self.assertEqual(m.r16(0x0400000C), w.BG2CNT)

    def test_first_cell_is_the_top_left_move(self):
        m = Machine()
        m.irq()
        sprites = g.parse(bytes(m.oam[0x400:0x800]))
        _page, cells, _sel = g.classify(sprites)
        first = m.c["table"].get(g.name_hash(cells[0], bytes(m.obj)))
        self.assertEqual(first.name, "Griffe")

    def test_outside_battle_nothing_is_drawn_nor_swapped(self):
        m = Machine()
        m.mem.write(m.s.config["app_callback"], m.s.config["ov12_hi"] + 0x100, 4)
        before = m.tiles()
        m.irq()
        self.assertEqual(m.tiles(), before)
        self.assertEqual(m.r16(0x04000304), 0x020F)

    def test_lr_shows_the_native_move_page_and_hides_the_bar(self):
        m = Machine()
        m.irq()
        m.mem.write(0x04000130, 0x0FF, 2)                                 # L+R appuyes
        m.irq()
        m.mem.write(0x04000130, 0x3FF, 2)                                 # relaches
        m.irq()
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0)                  # moteur B (page native) en haut
        self.assertEqual(m.bar_map(), [0] * 256)

    def test_main_loop_entry_puts_the_scene_back_after_the_hook(self):
        m = Machine()
        m.irq()
        m.mem.write(0x04000304, 0x020F, 2)                                # OneScreen_AutoBattle : bas en haut
        m.hg_pow(3)
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0x8000)
        m.mem.write(0x04000304, 0x020F, 2)
        m.hg_pow(0)                                                       # autre page : rien
        self.assertEqual(m.r16(0x04000304), 0x020F)

    def test_l_held_draws_the_details_panel_and_y_does_not(self):
        import osc.universal.attack_bar as ab
        m = Machine()
        m.irq()
        a = w.MAP_ADDR - 0x06000000 + ab.PANEL_ROW0 * 64
        m.mem.write(m.p_sym("G_KEYS"), 0x800, 4)                          # Y : rendue au jeu, pas de panneau
        m.irq()
        self.assertFalse(any(m.vram[a:a + ab.PANEL_SLOTS * 2]))
        m.mem.write(m.p_sym("G_KEYS"), w.KEY_L, 4)                        # L maintenue (relevee par key_hook)
        m.irq()
        self.assertTrue(any(m.vram[a:a + ab.PANEL_SLOTS * 2]))
        m.mem.write(m.p_sym("G_KEYS"), 0, 4)                              # relachee : panneau efface
        m.irq()
        self.assertFalse(any(m.vram[a:a + ab.PANEL_SLOTS * 2]))


def _have_command_dumps():
    return _have_rom() and bool(DUMPS) and all(os.path.exists(os.path.join(DUMPS, f"{n}.ram"))
                                               for n in COMMAND_DUMPS.values())


@unittest.skipUnless(_have_command_dumps(), "copies memoire HeartGold de la page de commandes absentes (labo prive)")
class RealCommandPage(unittest.TestCase):
    """Page de commandes (menu x7 du crochet) : la barre HG / SS est dessinee par-dessus, au pixel pres du modele."""

    def test_each_choice_matches_the_model(self):
        for sel, name in COMMAND_DUMPS.items():
            m = Machine(name)
            m.irq()
            sprites = g.parse(bytes(m.oam[0x400:0x800]))
            self.assertEqual(g.classify(sprites)[::2], ("commands", sel), name)
            buf, slots, rows = g.render_commands_da(sprites, bytes(m.obj), "fr", DA)
            got = m.tiles()
            for s_, e in enumerate(slots):
                if e:
                    self.assertEqual(got[s_ * 32:s_ * 32 + 32], buf[s_ * 32:s_ * 32 + 32], (name, s_))
            self.assertEqual(m.bar_map(), [0 if e == 0 else (e >> 12) << 12 | (1 + s_) for s_, e in enumerate(slots)])
            for r, colours in rows.items():
                self.assertEqual(m.row(r)[1:], list(colours)[1:], (name, r))
            self.assertEqual(m.mem.read(m.p_sym("G_MODE"), 4), 2, name)
            self.assertEqual(m.r16(0x0400000C), w.BG2CNT, name)

    def test_the_game_message_window_and_the_x7_grid_hidden(self):
        m = Machine("hg-cmd-attaque")
        m.irq()
        self.assertEqual((m.r16(0x04000040), m.r16(0x04000044)), w.WIN_CMD)   # fenetre 0 : message du jeu
        self.assertEqual(m.r16(0x04000048), w.WININ)                          # fenetre 1 : sans BG1 ni sprites
        self.assertEqual(m.mem.read(0x04000000, 4) & 0x6000, 0x6000)

    def test_the_cross_is_not_remapped(self):
        import dataclasses
        import types
        c = setup()
        s = c["sites"]
        auto = types.SimpleNamespace(ids=(12,), table=0, entries=0)
        kw = dict(entry=gh.entry(s.irq_addr, s.config), rec_key=gh.rec_key(0x02000000))
        self.assertEqual(c["plan"].spec.style, "hgss")
        self.assertNotIn("=REMAP", w.source(s.irq_addr, auto, c["plan"].spec, **kw))
        self.assertIn("=REMAP", w.source(s.irq_addr, auto, dataclasses.replace(c["plan"].spec, style="platine"), **kw))

    def test_lr_on_the_command_page_keeps_the_bar(self):
        m = Machine("hg-cmd-sac")
        m.irq()
        m.mem.write(0x04000130, 0x0FF, 2)
        m.irq()
        m.mem.write(0x04000130, 0x3FF, 2)
        m.irq()
        self.assertEqual(m.mem.read(m.p_sym("G_MODE"), 4), 2)
        self.assertTrue(any(m.bar_map()))

    def test_outside_battle_the_command_page_is_left_alone(self):
        m = Machine("hg-cmd-fuite")
        m.mem.write(m.s.config["app_callback"], m.s.config["ov12_hi"] + 0x100, 4)
        before = m.tiles()
        m.irq()
        self.assertEqual(m.tiles(), before)
        self.assertEqual(m.mem.read(m.p_sym("G_MODE"), 4), 0)


SS_OUT = os.environ.get("OSC_SS_OUT", "")             # sortie SoulSilver 13faa035 (privee, labo)
SS_BAR_SHA = "e184ab2a6984b683671ff9cf3a382c3d74c9e93e1fdd04374e86e5a3e78e75a9"


class SoulSilverOption(unittest.TestCase):
    def test_the_option_cannot_be_combined_with_the_cursor_patch(self):
        from osc.adapters import hgss_ss_1screen as ss
        from osc.errors import Refusal
        for t in ({"theme": "soulsilver", "move_bar_set": "gen4-move-bar-ss", "hook_patch_set": "battle-cursor-shown"},
                  {"theme": "soulsilver", "move_bar_set": "inconnue"}):
            with self.assertRaises(Refusal) as e:
                ss.HgssSs1ScreenAdapter().preflight(t)
            self.assertEqual((e.exception.code, e.exception.details.get("field")),
                             ("PROFILE_OPTION_INVALID", "move_bar_set"))

    def test_the_hg_set_and_the_ss_set_are_distinct(self):
        self.assertNotIn(mb.GEN4_MOVE_BAR_SS, mb.PATCH_SETS)
        self.assertNotIn(mb.GEN4_MOVE_BAR, mb.SS_PATCH_SETS)
        self.assertNotEqual(mb.SS_PATCH_SETS[mb.GEN4_MOVE_BAR_SS].base_sha256, mb.PATCH_SETS[mb.GEN4_MOVE_BAR].base_sha256)

    @unittest.skipUnless(SS_OUT and os.path.exists(SS_OUT), "sortie SoulSilver absente (laboratoire prive)")
    def test_soulsilver_output_is_the_pinned_one(self):
        data = pathlib.Path(SS_OUT).read_bytes()
        out = mb.apply(data, mb.SS_PATCH_SETS[mb.GEN4_MOVE_BAR_SS])
        self.assertEqual(hashlib.sha256(out).hexdigest(), SS_BAR_SHA)
        with self.assertRaises(mb.MoveBarError):
            mb.apply(data, mb.PATCH_SETS[mb.GEN4_MOVE_BAR])                 # base HeartGold attendue

if __name__ == "__main__":
    unittest.main()
