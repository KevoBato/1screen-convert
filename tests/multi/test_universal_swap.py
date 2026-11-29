# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Couche universelle L+R (osc.universal.swap) : ARM9 synthetique, aucun octet de jeu.

Le programme injecte est EXECUTE par un mini-interpreteur ARM (seulement les instructions qu'il emploie) :
appui L+R, relachement, reecriture de POWCNT1 par le jeu, retour au gestionnaire du SDK.
"""
import struct
import unittest

from osc.universal import route, swap

BASE = 0x02000000
KEYINPUT, POWCNT1 = 0x04000130, 0x04000304


def synthetic_arm9(twl=False, irq_in_itcm=True, after_list=b"", itcm_size=0x40, overlay_top=False):
    """ARM9 minimal : code, parametres de module, une image ITCM (le gestionnaire du SDK) et la liste."""
    code = bytearray(0x400)
    mp = 0x100
    itcm = bytearray(itcm_size)
    if irq_in_itcm:
        itcm[0:16] = swap.IRQ_SIGNATURE
    else:
        code[0x200:0x210] = swap.IRQ_SIGNATURE
    ast = BASE + len(code)
    images = bytes(itcm) + bytes(0x20)                         # ITCM puis DTCM
    al = ast + len(images)
    if twl:
        lst = struct.pack("<8I", 0x01FF8000, len(itcm), 0x01FF8000, 0, 0x027E0000, 0x20, 0x027E0000, 0)
        sdk = 0x0503757C
    else:
        lst = struct.pack("<6I", 0x01FF8000, len(itcm), 0, 0x027E0000, 0x20, 0)
        sdk = 0x04027531
    ale = al + len(lst)
    struct.pack_into("<7I", code, mp, al, ale, ast, ast, ast + 0x100, 0x1234, sdk)
    code[mp + 0x1C:mp + 0x24] = swap.NITROCODE
    arm9 = bytes(code) + images + lst + after_list
    header = bytearray(0x200)
    header[0:4], header[12:16] = b"TEST", b"ZZZE"
    struct.pack_into("<I", header, 0x28, BASE)
    overlays = {1: (0x01FFFF80, 0x40)} if overlay_top else {1: (0x021D0000, 0x1000)}
    return bytes(header), arm9, overlays


class Arm:
    """Interpreteur ARM minimal (mode ARM, conditions EQ/NE/AL), memoire en dictionnaire de mots."""

    def __init__(self, mem, io):
        self.r = [0] * 16
        self.mem, self.io, self.z = mem, io, False

    def read(self, addr, size):
        if addr in self.io:
            return self.io[addr]
        word = self.mem.get(addr & ~3, 0)
        return (word >> (8 * (addr & 3))) & (0xFFFF if size == 2 else 0xFFFFFFFF)

    def write(self, addr, value, size):
        if addr in self.io or addr == POWCNT1:
            self.io[addr] = value & 0xFFFF
            return
        self.mem[addr] = value & 0xFFFFFFFF

    @staticmethod
    def imm(op):
        rot, v = (op >> 8) & 0xF, op & 0xFF
        return ((v >> (2 * rot)) | (v << (32 - 2 * rot))) & 0xFFFFFFFF if rot else v

    def run(self, pc, stop, limit=200):
        for _ in range(limit):
            if pc == stop:
                return pc
            op = self.mem[pc]
            cond = op >> 28
            if (cond == 0 and not self.z) or (cond == 1 and self.z):
                pc += 4
                continue
            self.r[15] = pc + 8
            rn, rd = (op >> 16) & 0xF, (op >> 12) & 0xF
            if op & 0x0F000000 == 0x0A000000:                       # B
                off = op & 0xFFFFFF
                off = off - (1 << 24) if off & 0x800000 else off
                pc = pc + 8 + 4 * off
                continue
            if op == 0xE92D4000:                                    # stmdb sp!,{lr} : instruction remplacee
                pc += 4
                continue
            top = op & 0x0FF00000
            if op & 0x0E000000 == 0x02000000:                       # traitement de donnees, immediat
                v = self.imm(op)
                kind = (op >> 21) & 0xF
                if kind == 0xD:
                    self.r[rd] = v
                elif kind == 0x4:
                    self.r[rd] = (self.r[rn] + v) & 0xFFFFFFFF
                elif kind == 0x0:
                    self.r[rd] = self.r[rn] & v
                elif kind == 0x1:
                    self.r[rd] = self.r[rn] ^ v
                elif kind == 0xA:
                    self.z = self.r[rn] == v
                else:
                    raise AssertionError(hex(op))
            elif op & 0x0FF000F0 == 0x01500000:                     # cmp reg
                self.z = self.r[rn] == self.r[op & 0xF]
            elif top in (0x05900000, 0x05800000):                   # ldr / str imm
                addr = self.r[rn] + (op & 0xFFF)
                if top == 0x05900000:
                    self.r[rd] = self.read(addr, 4)
                else:
                    self.write(addr, self.r[rd], 4)
            elif op & 0x0E5000F0 in (0x005000B0, 0x004000B0):       # ldrh / strh imm
                addr = self.r[rn] + (((op >> 8) & 0xF) << 4 | (op & 0xF))
                if op & 0x00100000:
                    self.r[rd] = self.read(addr, 2)
                else:
                    self.write(addr, self.r[rd], 2)
            else:
                raise AssertionError(f"instruction non geree {op:#010x}")
            pc += 4
        raise AssertionError("boucle")


def load_stub(irq=0x01FF8000):
    stub = swap.build_stub(irq)
    return {swap.STUB_ADDR + 4 * i: w for i, w in enumerate(struct.unpack(f"<{len(stub) // 4}I", stub))}


class Encoding(unittest.TestCase):
    def test_known_words_from_the_sdk(self):
        self.assertEqual(swap.mov(12, 0x04000000), 0xE3A0C301)
        self.assertEqual(swap.add(12, 12, 0x210), 0xE28CCE21)
        self.assertEqual(swap.ldr_pc(1, 0, 16), 0xE59F1008)
        self.assertEqual(swap.arm_imm(0x8000), 0x902)
        with self.assertRaises(ValueError):
            swap.arm_imm(0x12345)

    def test_branch_range_and_alignment(self):
        self.assertEqual(swap.branch(0x1000, 0x1008), 0xEA000000)
        with self.assertRaises(ValueError):
            swap.branch(0x1000, 0x1006)

    def test_the_stub_fits_and_returns_after_the_replaced_instruction(self):
        stub = swap.build_stub(0x01FF80F0)
        self.assertLessEqual(len(stub), swap.STUB_SPACE)
        words = struct.unpack(f"<{len(stub) // 4}I", stub)
        self.assertIn(swap.IRQ_FIRST, words)


class Behaviour(unittest.TestCase):
    def setUp(self):
        self.io = {KEYINPUT: 0x3FF, POWCNT1: 0x820F}
        self.cpu = Arm(load_stub(), self.io)

    def irq(self, keys):
        self.io[KEYINPUT] = keys
        self.assertEqual(self.cpu.run(swap.STUB_ADDR, 0x01FF8004), 0x01FF8004)

    def test_nothing_happens_without_l_and_r(self):
        for keys in (0x3FF, 0x1FF, 0x2FF, 0x3FE):               # rien, L seul, R seul, A
            self.irq(keys)
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_l_plus_r_toggles_once_per_press(self):
        self.irq(0x0FF)
        self.assertEqual(self.io[POWCNT1], 0x020F)
        self.irq(0x0FF)                                         # toujours tenues : pas de second echange
        self.assertEqual(self.io[POWCNT1], 0x020F)
        self.irq(0x3FF)
        self.irq(0x0FF)                                         # nouvel appui : retour
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_a_game_rewrite_is_reapplied_while_swapped(self):
        self.irq(0x0FF)
        self.irq(0x3FF)
        self.io[POWCNT1] = 0x820F                               # le jeu reaffirme son choix
        self.irq(0x3FF)
        self.assertEqual(self.io[POWCNT1], 0x020F)

    def test_no_rewrite_once_swapped_back(self):
        self.irq(0x0FF); self.irq(0x3FF); self.irq(0x0FF); self.irq(0x3FF)
        self.io[POWCNT1] = 0x020F                               # le jeu choisit lui-meme l'autre ecran
        self.irq(0x3FF)
        self.assertEqual(self.io[POWCNT1], 0x020F)


class Layout(unittest.TestCase):
    def test_nitro_and_twl_layouts_are_read(self):
        for twl in (False, True):
            header, arm9, ovs = synthetic_arm9(twl=twl)
            lay = swap.analyse(header, arm9, ovs)
            self.assertEqual(lay.entry_size, 16 if twl else 12)
            self.assertEqual(lay.irq_addr, 0x01FF8000)

    def test_patch_adds_one_entry_and_branches_from_the_handler(self):
        for twl in (False, True):
            header, arm9, ovs = synthetic_arm9(twl=twl)
            lay = swap.analyse(header, arm9, ovs)
            out = swap.patch_arm9(arm9, lay)
            al, ale = struct.unpack_from("<2I", out, lay.modparams)
            self.assertEqual(ale - BASE, len(out))
            last = struct.unpack_from("<2I", out, ale - BASE - lay.entry_size)
            self.assertEqual(last, (swap.STUB_ADDR, len(swap.build_stub(lay.irq_addr))))
            if twl:                                            # 3e champ a 0 (Noire : ecran blanc sinon)
                self.assertEqual(struct.unpack_from("<I", out, ale - BASE - 8)[0], 0)
            word = struct.unpack_from("<I", out, lay.irq_offset)[0]
            self.assertEqual(word, swap.branch(lay.irq_addr, swap.STUB_ADDR))
            self.assertEqual(struct.unpack_from("<I", out, lay.modparams + 0x14)[0], 0)
            stub_at = al - BASE - len(swap.build_stub(lay.irq_addr))
            self.assertEqual(out[stub_at:al - BASE], swap.build_stub(lay.irq_addr))

    def test_refusals(self):
        header, arm9, ovs = synthetic_arm9()
        cases = {
            "NO_SDK_MODULE": (header, arm9.replace(swap.NITROCODE, bytes(8)), ovs),
            "IRQ_HANDLER_NOT_FOUND": (header, arm9.replace(swap.IRQ_SIGNATURE, bytes(16)), ovs),
            "AUTOLOAD_NOT_LAST": synthetic_arm9(after_list=b"\0" * 8),
            "ITCM_TOP_USED": synthetic_arm9(overlay_top=True),
        }
        for code, args in cases.items():
            with self.subTest(code), self.assertRaises(swap.Unsupported) as e:
                swap.analyse(*args)
            self.assertEqual(e.exception.code, code)

    def test_a_handler_in_main_ram_is_found_too(self):
        header, arm9, ovs = synthetic_arm9(irq_in_itcm=False)
        self.assertEqual(swap.analyse(header, arm9, ovs).irq_addr, BASE + 0x200)

    def test_apply_refuses_garbage_without_raising_anything_else(self):
        for data in (b"", b"\0" * 0x100, b"\xFF" * 0x4000):
            with self.assertRaises(swap.Unsupported):
                swap.apply(data)


class Route(unittest.TestCase):
    def test_names_and_plans_are_experimental_and_honest(self):
        self.assertEqual(set(route.NAMES), set(route.PLANS))
        for plan in route.PLANS.values():
            self.assertTrue(any("Experimental" in item for item in plan.limitations))

    def test_hgss_family_is_detected_by_code_or_title(self):
        h = bytearray(0x200)
        h[12:16] = b"IPKE"
        self.assertTrue(route.is_hgss_family(bytes(h)))
        h[12:16] = b"CPUF"
        self.assertFalse(route.is_hgss_family(bytes(h)))
        h[0:10] = b"POKEMON SS"
        self.assertTrue(route.is_hgss_family(bytes(h)))

    def test_short_or_unreadable_data_gets_no_plan(self):
        self.assertEqual(route.plans_for(b""), ())
        self.assertEqual(route.plans_for(b"\xFF" * 0x400), ())

    def test_generic_outputs_are_only_offered_for_unknown_files(self):
        self.assertNotIn("ROM_ALREADY_PATCHED", route.OFFERED_FOR)
        self.assertNotIn("ROM_INVALID", route.OFFERED_FOR)


if __name__ == "__main__":
    unittest.main()
