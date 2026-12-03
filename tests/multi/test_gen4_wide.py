# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Compositeur Gen 4 (Platine) : programme ARM execute par le simulateur sur de VRAIES copies de la memoire du jeu
(releves PT-C2-1 : page de commandes ; pt-att : page des attaques), compare au modele gen4_bar au pixel pres.

Les copies et la ROM sont privees (laboratoire) : sans elles, ces tests sont sautes. Les tests synthetiques
(sans ROM) couvrent les transitions, l'echange manuel et le refus quand la VRAM n'est pas libre."""
import os
import pathlib
import struct
import unittest

from osc.universal import gen4_bar as g, gen4_names as gn, gen4_wide as w, swap
from tests.multi import armsim

ROM = os.environ.get("OSC_PT_ROM", "")                                # ROM privee (labo) : test saute sans elle
DUMPS = os.environ.get("OSC_PT_DUMPS", "")                            # copies memoire privees (labo)
IRQ = 0x01FF80F0


def _have():
    return bool(ROM and DUMPS) and os.path.exists(ROM) and os.path.exists(os.path.join(DUMPS, "c13", "pt-att.ram"))


_CACHE = {}


def setup_rom(style: str = "osc"):
    """ROM, bascule, table des noms et Gen4Spec du dessin `style` (« osc » : dessin teste ici ; « platine » :
    test_platine_da)."""
    if "rom" not in _CACHE:
        import ndspy.codeCompression
        import ndspy.rom
        rom = ndspy.rom.NintendoDSRom.fromFile(ROM)
        arm9 = bytes(ndspy.codeCompression.decompress(rom.arm9))
        auto = swap.find_auto("CPU", arm9, rom.arm9RamAddress)
        table = {e.hash: e for e in gn.entries(rom)}
        _CACHE.update(rom=rom, auto=auto, table=table)
    if ("spec", style) not in _CACHE:
        _CACHE[("spec", style)] = w.prepare(_CACHE["rom"], _CACHE["auto"], style=style)
    return dict(_CACHE, spec=_CACHE[("spec", style)])


class Machine:
    def __init__(self, dump, keys=0x3FF, dispcnt_b=0x00010010, spec=None, style="osc"):
        c = setup_rom(spec.style if spec is not None else style)
        self.auto, self.spec = c["auto"], spec or c["spec"]
        if spec is not None:
            w._LAYOUT_CACHE.setdefault((spec.data, len(spec.blob)), w.layout_of(c["spec"]))
        self.base = 0x02000000 - (-(-len(w.build(IRQ, self.auto, self.spec, 0x01FF8000)[0]) // 0x100) * 0x100)
        self.blob, self.syms = w.build(IRQ, self.auto, self.spec, self.base)
        ram = pathlib.Path(f"{DUMPS}/{dump}.ram").read_bytes()
        vram = pathlib.Path(f"{DUMPS}/{dump}.vram").read_bytes()
        pal = pathlib.Path(f"{DUMPS}/{dump}.pal").read_bytes()
        self.mem = armsim.Mem()
        self.mem.add(self.base, self.blob, "itcm")
        self.mem.add(0x01FF8000, 0x100, "irq")
        self.ram = self.mem.add(0x02000000, ram, "ram")
        self.ram[self.spec.data - 0x02000000:self.spec.data - 0x02000000 + len(self.spec.blob)] = self.spec.blob
        if self.spec.ddata:
            a = self.spec.ddata - 0x02000000
            self.ram[a:a + len(self.spec.dblob)] = self.spec.dblob
        self.io = self.mem.add(0x04000000, 0x2000, "io")
        self.pal = self.mem.add(0x05000000, pal[:0x800], "pal")
        self.vram = self.mem.add(0x06000000, vram[:0x20000], "bg-a")
        self.obj = self.mem.add(0x06600000, vram[640 * 1024:656 * 1024], "obj-b")
        self.oam = self.mem.add(0x07000000, pal[0x800:0x1000], "oam")
        if dump.startswith("c3/"):                                       # copie prise barre affichee : etat d'avant
            self.vram[0x1000:0x1800] = bytes(0x800)
            self.vram[0xC000:0xC000 + 257 * 32] = bytes(257 * 32)
        self.pal0 = bytes(pal[:0x800])
        self.w32(0x04000000, 0x00111F18)
        self.w16(0x0400000C, 0xC20D)
        self.w16(0x04000004, 0x0008)
        self.w32(0x04000210, 0x00000001)
        self.w32(0x04001000, dispcnt_b)
        self.w16(0x04000130, keys)
        self.w16(0x04000304, 0x820F)
        self.w16(0x04000006, 192)                                        # VCOUNT : VBlank

    def w32(self, a, v):
        self.mem.write(a, v, 4)

    def w16(self, a, v):
        self.mem.write(a, v, 2)

    def r16(self, a):
        return self.mem.read(a, 2)

    def irq(self, flags=1):
        self.w32(0x04000214, flags)
        cpu = armsim.Cpu(self.mem)
        cpu.r[13], cpu.r[14] = 0x02300000, 0x01FF8000
        cpu.run(self.base, IRQ + 4, limit=20_000_000)
        return cpu

    def set_loaded(self, ovid, on):
        for i in range(self.auto.entries):
            a = self.auto.table + 8 * i
            if self.mem.read(a, 4) == ovid:
                self.w32(a + 4, 1 if on else 0)

    def tiles(self):
        a = w.CHAR_ADDR - 0x06000000 + 32
        return bytes(self.vram[a:a + 256 * 32])

    def bar_map(self):
        a = w.MAP_ADDR - 0x06000000 + w.ROW0 * 64
        return list(struct.unpack("<256H", self.vram[a:a + 512]))

    def row(self, r):
        return list(struct.unpack("<16H", self.pal[r * 32:r * 32 + 32]))

    def sprites(self):
        return g.parse(bytes(self.oam[0x400:0x800]))


def expected_map(slots):
    return [0 if e == 0 else (e >> 12) << 12 | (1 + s) for s, e in enumerate(slots)]


@unittest.skipUnless(_have(), "ROM / copies Platine absentes (laboratoire prive)")
class RealDumps(unittest.TestCase):
    def test_moves_page_matches_model(self):
        m = Machine("c13/pt-att")
        m.irq()
        c = setup_rom()
        buf, slots, rows = g.render_moves(m.sprites(), bytes(m.obj), bytes(m.pal0[0x600:0x800]), table=c["table"])
        self.assertEqual(m.tiles(), bytes(buf))
        self.assertEqual(m.bar_map(), expected_map(slots))
        for r, colours in rows.items():
            self.assertEqual(m.row(r), list(colours), f"palette {r}")
        self.assertEqual(m.r16(0x0400000C), w.BG2CNT)
        self.assertEqual(m.mem.read(0x04000000, 4) & 0x6000, 0x6000)     # fenetres 0 (languette) et 1 (barre)
        self.assertEqual((m.r16(0x04000040), m.r16(0x04000044), m.r16(0x04000048)),
                         (g.TAB_WINDOW[0], g.TAB_WINDOW[1], w.WININ_MOVES))
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0x8000)            # pas d'echange

    def test_moves_names_are_osc_font(self):
        m = Machine("c13/pt-att")
        m.irq()
        c = setup_rom()
        legacy, _, _ = g.render_moves(m.sprites(), bytes(m.obj), bytes(m.pal0[0x600:0x800]))
        self.assertNotEqual(m.tiles(), bytes(legacy))                    # noms redessines, pas recopies

    def test_commands_page_matches_model(self):
        m = Machine("c2/pt-cmd")
        m.irq()
        buf, slots, rows = g.render_commands(m.sprites(), bytes(m.obj))
        self.assertEqual(m.tiles(), bytes(buf))
        self.assertEqual(m.bar_map(), expected_map(slots))
        for r, colours in rows.items():
            self.assertEqual(m.row(r), list(colours), f"palette {r}")
        for r in (8, 13, 14, 15):
            self.assertEqual(m.row(r), list(struct.unpack("<16H", m.pal0[r * 32:r * 32 + 32])))
        self.assertEqual(m.mem.read(0x04000000, 4) & 0x6000, 0x6000)
        self.assertEqual(m.r16(0x04000040), w.WIN_CMD[0])
        self.assertEqual(m.r16(0x04000048), w.WININ)

    def test_commands_page_in_other_languages_matches_model(self):
        """Libelles de la langue demandee (labels.py) : le programme montre l'art du modele de cette langue."""
        c = setup_rom()
        for lang in ("en", "it"):
            spec = w.prepare(c["rom"], c["auto"], lang=lang, style="osc")
            m = Machine("c2/pt-cmd", spec=spec)
            m.irq()
            buf, slots, rows = g.render_commands(m.sprites(), bytes(m.obj), lang)
            self.assertEqual(m.tiles(), bytes(buf), lang)
            self.assertEqual(m.bar_map(), expected_map(slots), lang)
            self.assertNotEqual(bytes(buf), bytes(g.render_commands(m.sprites(), bytes(m.obj))[0]), lang)

    def test_leave_restores_everything(self):
        m = Machine("c13/pt-att")
        before = (bytes(m.pal[:0x200]), m.r16(0x0400000C), m.mem.read(0x04000000, 4), m.r16(0x04000004),
                  m.mem.read(0x04000210, 4))
        m.irq()
        m.set_loaded(14, False)
        m.irq()
        after = (bytes(m.pal[:0x200]), m.r16(0x0400000C), m.mem.read(0x04000000, 4), m.r16(0x04000004),
                 m.mem.read(0x04000210, 4))
        self.assertEqual(after, before)
        self.assertFalse(any(m.vram[0x1000:0x1800]))
        c0 = w.CHAR_ADDR - 0x06000000
        self.assertFalse(any(m.vram[c0:c0 + w.TILES_USED * 32]))

    def test_manual_swap_hides_bar(self):
        m = Machine("c13/pt-att")
        m.irq()
        m.w16(0x04000130, 0x3FF & ~0x300)                                # L+R appuyes
        m.irq()
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0)                  # ecran du bas en haut
        self.assertFalse(any(m.vram[0x1000:0x1800]))

    def test_refuses_when_vram_busy(self):
        m = Machine("c13/pt-att")
        m.vram[0x1000 + 10] = 1                                          # carte de BG2 deja employee
        m.irq()
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0)                  # echange plein ecran, comme avant
        self.assertEqual(m.r16(0x0400000C), 0xC20D)

    def test_unknown_page_holds_then_swaps(self):
        m = Machine("c13/pt-att")
        m.irq()
        for i in range(128):                                             # plus aucun sprite : page inconnue
            m.w16(0x07000400 + 8 * i, 0x0200)
        for _ in range(w.HOLD - 1):
            m.irq()
            self.assertEqual(m.r16(0x04000304) & 0x8000, 0x8000)
        m.irq()
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0)

    def test_palettes_rewritten_once_before_panel_line(self):
        """Premiere interruption (VCount, HBlank...) avant la ligne 44 : palettes reecrites, une fois par image."""
        m = Machine("c13/pt-att")
        m.irq()
        good = bytes(m.pal[0x100:0x140])
        for line, flags, want in ((60, 2, False), (12, 2, True), (20, 4, False)):
            m.pal[0x100:0x140] = bytes(0x40)                             # le jeu recopie son tampon
            m.w16(0x04000006, line)
            m.irq(flags=flags)
            self.assertEqual(bytes(m.pal[0x100:0x140]) == good, want, (line, flags))
        m.w16(0x04000006, 192)
        m.irq()                                                          # VBlank : nouvelle image
        m.pal[0x100:0x140] = bytes(0x40)
        m.w16(0x04000006, w.VCOUNT_LINE)
        m.irq(flags=4)                                                   # VCount de la ligne 36
        self.assertEqual(bytes(m.pal[0x100:0x140]), good)

    def test_obj_boundary_guard(self):
        m = Machine("c13/pt-att", dispcnt_b=0x00110010)                  # limite 1D de 64 o : pas reconnue
        m.irq()
        self.assertEqual(m.r16(0x04000304) & 0x8000, 0)

    def _model_check(self, m):
        c = setup_rom()
        buf, slots, rows = g.render_moves(m.sprites(), bytes(m.obj), bytes(m.pal0[0x600:0x800]), table=c["table"])
        self.assertEqual(m.tiles(), bytes(buf))
        for r, colours in rows.items():
            self.assertEqual(m.row(r), list(colours), f"palette {r}")
        return buf

    def test_empty_slot_selected(self):
        m = Machine("c3/pt-annuler")                                     # releve PT-G4-2 : curseur sur la case vide
        m.irq()
        self.assertEqual(g.classify(m.sprites())[2], 2)
        buf = self._model_check(m)
        from osc.universal import attack_bar as ab
        for s in ab.badge_slots():                                       # boite pleine, plus de trou
            self.assertEqual(buf[s * 32:s * 32 + 32], bytes([0x66]) * 32)

    def test_cancel_selected_shows_label(self):
        m = Machine("c3/pt-annuler")
        for i, (x, y) in enumerate(((-1, 146), (113, 146), (-1, 176), (113, 176))):   # curseur sur ANNULER
            a = 0x07000400 + 8 * i
            m.w16(a, (m.r16(a) & ~0xFF) | y)
        m.irq()
        self.assertEqual(g.classify(m.sprites())[2], 4)
        before = Machine("c3/pt-annuler")
        before.irq()
        buf = self._model_check(m)
        self.assertNotEqual(buf, before.tiles())                         # libelle dans la boite

    def test_details_panel_with_l(self):
        from osc.universal import attack_bar as ab
        m = Machine("c13/pt-att")
        m.w32(m.syms["G_KEYS"], w.KEY_L)                                 # L maintenue (lue par l'accroche)
        m.irq()
        c = setup_rom()
        d = w.dlayout_of(m.spec)
        oscd = m.spec.dblob[:d.psrc - m.spec.ddata]
        lay = w.layout_of(m.spec)
        scr = bytes(m.ram[lay.scratch - 0x02000000:lay.scratch - 0x02000000 + 256 * 32])
        badge = b"".join(scr[s * 32:s * 32 + 32] for s in ab.badge_slots())
        e = c["table"][g.name_hash(g.classify(m.sprites())[1][0], bytes(m.obj))]
        buf, cols = g.render_details(oscd, e.move, badge, e.osc_type)
        a = w.CHAR_ADDR - 0x06000000 + w.PANEL_TILE0 * 32
        self.assertEqual(bytes(m.vram[a:a + ab.PANEL_SLOTS * 32]), buf)
        frame = m.row(9)
        for i, col in cols.items():
            self.assertEqual(frame[i], col, f"index {i}")
        mp = w.MAP_ADDR - 0x06000000 + ab.PANEL_ROW0 * 64
        self.assertEqual(list(struct.unpack(f"<{ab.PANEL_SLOTS}H", m.vram[mp:mp + ab.PANEL_SLOTS * 2])),
                         [(e2 >> 12) << 12 | (w.PANEL_TILE0 + k) for k, e2 in enumerate(g.panel_map())])
        self.assertEqual(m.mem.read(0x04000000, 4) & 0x6000, 0x6000)
        self.assertEqual(m.r16(0x04000040), w.WIN_PANEL[0])
        m.w32(m.syms["G_KEYS"], 0)                                       # L relachee : panneau efface
        m.irq()
        self.assertFalse(any(m.vram[mp:mp + ab.PANEL_SLOTS * 2]))
        self.assertEqual(m.mem.read(0x04000000, 4) & 0x6000, 0x6000)
        self.assertEqual(m.r16(0x04000040), g.TAB_WINDOW[0])             # fenetre 0 rendue a la languette

    def test_key_site_found(self):
        import ndspy.codeCompression
        rom = setup_rom()["rom"]
        site = w.find_key_site(bytes(ndspy.codeCompression.decompress(rom.arm9)), rom.arm9RamAddress)
        self.assertEqual((site[0] + 0x02000000, site[1]), (0x02017C7E, 0x02017D11))

    def test_key_hook_translates_dpad(self):
        import dataclasses
        stub = 0x02380000
        c = setup_rom()
        spec = dataclasses.replace(c["spec"], key_orig=stub)                 # fonction d'origine : « bx lr » (ARM)
        m = Machine("c13/pt-att", spec=spec)
        m.w32(stub, 0xE12FFF1E)
        gsys = 0x021BF85C
        for mode, sel in [(2, s) for s in range(4)] + [(3, 0), (2, 0xFF), (0, 1)]:
            for bit in (0x10, 0x20, 0x40, 0x80):
                m.w32(m.syms["G_MODE"], mode)
                m.w32(m.syms["G_SEL"], sel)
                for off in w.KEY_FIELDS:
                    m.w32(gsys + off, bit | 0x301)
                cpu = armsim.Cpu(m.mem)
                cpu.r[13], cpu.r[14], cpu.r[1] = 0x02300000, 0x02000004, gsys
                cpu.run(m.syms["key_hook"], 0x02000004)
                want = g.remap_keys(sel if mode == 2 else None, bit | 0x301)
                if mode == 3:
                    want &= ~w.KEY_L                                     # page des attaques : L retiree au jeu
                for off in w.KEY_FIELDS:
                    self.assertEqual(m.mem.read(gsys + off, 4), want, (mode, sel, bit, off))

    def test_static_hash_matches_real_sprites(self):
        m = Machine("c13/pt-att")
        page, cells, sel = g.classify(m.sprites())
        names = [setup_rom()["table"][g.name_hash(c, bytes(m.obj))].name for c in cells]
        self.assertEqual(names, ["Charge", "Repli"])


class Synthetic(unittest.TestCase):
    def test_pixel_hash_translation_invariant(self):
        pts = {(1, 2), (3, 4), (5, 2)}
        self.assertEqual(gn.pixel_hash(pts), gn.pixel_hash({(x + 40, y + 7) for x, y in pts}))
        self.assertNotEqual(gn.pixel_hash(pts), gn.pixel_hash(pts | {(6, 6)}))
        self.assertEqual(gn.pixel_hash(set()), 0)

    def test_osc_type_mapping(self):
        self.assertEqual([gn.osc_type(t) for t in (0, 8, 9, 10, 17, 18)], [0, 8, 19, 9, 16, 19])

    def test_bytes_words(self):
        self.assertEqual(w._bytes_words([1, 2, 3, 4, 5]), "0x4030201, 0x5")


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(ROM and os.path.exists(ROM), "ROM Platine absente (laboratoire prive)")
class DetailsData(unittest.TestCase):
    def test_descriptions_fit_three_lines(self):
        from osc.universal import details, gen4_details as gd
        d = details.Blob(gd.build(setup_rom()["rom"]))
        for move in range(1, d.n):
            lines, cur = [], []
            for gl in d.desc(move) + [details.NEWLINE]:
                if gl == details.NEWLINE:
                    lines.append(sum(d.glyph(x)[2] for x in cur))
                    cur = []
                else:
                    cur.append(gl)
            self.assertLessEqual(len(lines), 3, move)
            self.assertLessEqual(max(lines), gd.DESC_WIDTH, move)
        self.assertTrue(d.name(33))                                      # noms presents (titre du panneau)

    def test_vcount_before_panel(self):
        from osc.universal import attack_bar as ab
        self.assertLess(w.VCOUNT_LINE, ab.PANEL[1])


# deplacements natifs du curseur de la page de commandes de Platine, releves en jeu (PT-G4-1/2, curseur du bas) ;
# grille affichee : 0 ATTAQUE (haut gauche), 1 SAC (haut droite), 2 POKeMON (bas gauche), 3 FUITE (bas droite)
NATIVE = {0: {g.LEFT: 1, g.RIGHT: 2, g.DOWN: 2}, 1: {g.UP: 0, g.RIGHT: 3}, 3: {g.LEFT: 1, g.RIGHT: 2, g.UP: 0},
          2: {g.LEFT: 3, g.UP: 0}}
GRID = {0: {g.RIGHT: 1, g.DOWN: 2}, 1: {g.LEFT: 0, g.DOWN: 3}, 2: {g.UP: 0, g.RIGHT: 3}, 3: {g.UP: 1, g.LEFT: 2}}


class Navigation(unittest.TestCase):
    def test_remap_reaches_the_grid_neighbour_with_native_moves(self):
        for sel in range(4):
            for d in (g.RIGHT, g.LEFT, g.UP, g.DOWN):
                sent = g.remap_keys(sel, d)
                got = NATIVE[sel].get(sent, sel) if sent else sel
                self.assertEqual(got, GRID[sel].get(d, sel), (sel, d, sent))


@unittest.skipUnless(_have(), "ROM / copies Platine absentes (laboratoire prive)")
class MoreReal(unittest.TestCase):
    def test_cedilla_name_bottom_shadow_row(self):
        from osc.universal import attack_bar as ab
        m = Machine("c13/pt-att")
        c = setup_rom()
        lay = w.layout_of(m.spec)
        e = next(e for e in c["table"].values() if e.name == "Façade")
        n = m.mem.read(lay.ntab, 4)
        k = sorted(c["table"]).index(e.hash)
        off = m.mem.read(lay.ntab + 4 + 12 * k + 4, 2)
        a = lay.scratch - 0x02000000
        m.ram[a:a + 256 * 32] = bytes(256 * 32)
        cpu = armsim.Cpu(m.mem)
        cpu.r[13], cpu.r[14], cpu.r[0], cpu.r[1] = 0x02300000, 0x02000004, 0, lay.ntab + 4 + 12 * n + off
        cpu.run(m.syms["draw_osc"], 0x02000004)
        want = bytearray(256 * 32)
        x0, py0 = ab.PILLS[0]
        self.assertTrue(g.draw_name(want, e.name, (x0, ab.Y0 + py0, ab.PW, ab.PH)))
        self.assertEqual(bytes(m.ram[a:a + 256 * 32]), bytes(want))

    def test_key_hook_records_held_keys(self):
        import dataclasses
        stub = 0x02380000
        spec = dataclasses.replace(setup_rom()["spec"], key_orig=stub)
        m = Machine("c13/pt-att", spec=spec)
        m.w32(stub, 0xE12FFF1E)
        gsys = 0x021BF85C
        m.w32(gsys + 0x44, 0xA00)
        cpu = armsim.Cpu(m.mem)
        cpu.r[13], cpu.r[14], cpu.r[1] = 0x02300000, 0x02000004, gsys
        cpu.run(m.syms["key_hook"], 0x02000004)
        self.assertEqual(m.mem.read(m.syms["G_KEYS"], 4), 0xA00)

    def test_panel_erased_when_page_changes(self):
        from osc.universal import attack_bar as ab
        m = Machine("c13/pt-att")
        m.w32(m.syms["G_KEYS"], w.KEY_L)
        m.irq()
        mp = w.MAP_ADDR - 0x06000000 + ab.PANEL_ROW0 * 64
        self.assertTrue(any(m.vram[mp:mp + ab.PANEL_SLOTS * 2]))
        cmd_pal = pathlib.Path(f"{DUMPS}/c2/pt-cmd.pal").read_bytes()
        cmd_vram = pathlib.Path(f"{DUMPS}/c2/pt-cmd.vram").read_bytes()
        m.oam[:] = cmd_pal[0x800:0x1000]                                 # le bas passe a la page de commandes
        m.obj[:] = cmd_vram[640 * 1024:656 * 1024]
        m.irq()
        self.assertFalse(any(m.vram[mp:mp + ab.PANEL_SLOTS * 2]))
        self.assertEqual(m.mem.read(m.syms["DSTATE"], 4), 0)
