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
        self.stack = []

    def read(self, addr, size):
        if addr in self.io:
            return self.io[addr]
        if addr < 0x01000000:                                       # pointeur nul suivi : faute
            raise AssertionError(f"lecture a {addr:#x}")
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
            if op == 0xE92D0010:                                    # stmdb sp!,{r4}
                self.stack.append(self.r[4]); pc += 4
                continue
            if op == 0xE8BD0010:                                    # ldmia sp!,{r4}
                self.r[4] = self.stack.pop(); pc += 4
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
                elif kind == 0x8:                                   # tst
                    self.z = (self.r[rn] & v) == 0
                elif kind == 0x2:                                   # subs
                    self.r[rd] = (self.r[rn] - v) & 0xFFFFFFFF
                    self.z = self.r[rd] == 0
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
            elif top == 0x04900000:                                 # ldr rd, [rn], #imm
                self.r[rd] = self.read(self.r[rn], 4)
                self.r[rn] = (self.r[rn] + (op & 0xFFF)) & 0xFFFFFFFF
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

    def test_a_nitrocode_footer_left_in_the_arm9_is_kept_at_the_end(self):
        """Romhacks (Black 2 Redux) : pied de 12 o (0xDEC00621, decalage des parametres, 0) colle a l'ARM9."""
        header, arm9, ovs = synthetic_arm9(after_list=struct.pack("<3I", 0xDEC00621, 0x100, 0))
        lay = swap.analyse(header, arm9, ovs)
        self.assertEqual(lay.trailer, struct.pack("<3I", 0xDEC00621, 0x100, 0))
        out = swap.patch_arm9(arm9, lay)
        self.assertEqual(out[-12:], lay.trailer)
        al, ale = struct.unpack_from("<2I", out, lay.modparams)
        self.assertEqual(ale - BASE, len(out) - 12)                      # la liste finit juste avant le pied
        plain = swap.patch_arm9(*(lambda h, a, o: (a[:-12], swap.analyse(h, a[:-12], o)))(header, arm9, ovs))
        self.assertEqual(out[:-12], plain)                               # meme resultat qu'un ARM9 sans pied
        for bad in (struct.pack("<3I", 0xDEC00622, 0x100, 0), struct.pack("<3I", 0xDEC00621, 0x100, 1),
                    struct.pack("<4I", 0xDEC00621, 0x100, 0, 0), bytes(8), bytes(16), bytes([1]) + bytes(11)):
            with self.subTest(bad.hex()), self.assertRaises(swap.Unsupported) as e:
                swap.analyse(header, arm9[:-12] + bad, ovs)
            self.assertEqual(e.exception.code, "AUTOLOAD_NOT_LAST")

    def test_a_zero_filled_footer_is_kept_at_the_end(self):
        """rc.5 (Moon Black 2 v4.2.3) : 12 octets nuls a la place du pied : conserves tels quels, comme le pied."""
        header, arm9, ovs = synthetic_arm9(after_list=bytes(12))
        lay = swap.analyse(header, arm9, ovs)
        self.assertEqual(lay.trailer, bytes(12))
        out = swap.patch_arm9(arm9, lay)
        self.assertEqual(out[-12:], bytes(12))
        plain = swap.patch_arm9(*(lambda h, a, o: (a[:-12], swap.analyse(h, a[:-12], o)))(header, arm9, ovs))
        self.assertEqual(out[:-12], plain)

    def test_battle_variable_is_kept_only_if_the_game_code_uses_it(self):
        """Variable du module de combat = pointeur + ecart de la variante, confirmee par un litteral du code."""
        import dataclasses
        from osc.universal import wide_d

        class Rom:
            def __init__(self, arm9):
                self.arm9 = arm9

            def loadArm9Overlays(self):
                return {}

        spec = wide_d.WideD(0, 0, wide_d.B2W2)
        auto = dataclasses.replace(swap.Auto("Black 2/White 2", 0, 28, (167, 168), 0x021418A0, 4, 0x100))
        g = 0x021418A0 - 0x770
        self.assertEqual(swap._actor_global(Rom(bytes(64) + struct.pack("<I", g) + bytes(60)), spec, auto), g)
        self.assertEqual(swap._actor_global(Rom(bytes(128)), spec, auto), 0)
        self.assertEqual(swap._actor_global(Rom(struct.pack("<I", g)), wide_d.WideD(0, 0, wide_d.BW), auto),
                         0)                                                     # ecart de Noire : autre adresse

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


TABLE = 0x021BF550
AUTO = swap.Auto("Platinum", TABLE, 24, (13, 14))


def load_auto_stub(irq=0x01FF8000):
    stub = swap.build_auto_stub(irq, AUTO)
    return {swap.STUB_ADDR + 4 * i: w for i, w in enumerate(struct.unpack(f"<{len(stub) // 4}I", stub))}


class AutoSwap(unittest.TestCase):
    """Bascule automatique (Platine) : overlays 13/14 charges -> ecran du bas en haut ; XOR avec L+R."""

    def setUp(self):
        self.io = {KEYINPUT: 0x3FF, POWCNT1: 0x820F}
        self.mem = load_auto_stub()
        for i in range(24):                                     # terrain : 5, 6, 7, 24 actifs
            self.mem[TABLE + 8 * i] = (5, 6, 7, 24)[i] if i < 4 else 0
            self.mem[TABLE + 8 * i + 4] = 1 if i < 4 else 0
        self.cpu = Arm(self.mem, self.io)

    def load(self, slot, ovid, active=1):
        self.mem[TABLE + 8 * slot], self.mem[TABLE + 8 * slot + 4] = ovid, active

    def irq(self, keys=0x3FF):
        self.io[KEYINPUT] = keys
        self.assertEqual(self.cpu.run(swap.STUB_ADDR, 0x01FF8004, limit=600), 0x01FF8004)
        self.assertEqual(self.cpu.stack, [])

    def test_the_auto_stub_fits(self):
        self.assertLessEqual(len(swap.build_auto_stub(0x01FF80F0, AUTO)), swap.STUB_SPACE)

    def test_field_overlays_change_nothing(self):
        for _ in range(3):
            self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_battle_input_brings_the_bottom_screen_up_and_back(self):
        for slot, phases in ((3, (12, 14, 12, 13, 12)), (20, (14, 0))):
            for ovid in phases:
                self.load(slot, ovid)
                self.irq()
                self.assertEqual(self.io[POWCNT1], 0x020F if ovid in (13, 14) else 0x820F, (slot, ovid))
            self.load(slot, 0, 0)

    def test_an_inactive_slot_is_ignored(self):
        self.load(3, 14, active=0)
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_l_plus_r_is_xored_with_auto(self):
        self.load(3, 14)
        self.irq()
        self.irq(0x0FF)                                         # L+R pendant la saisie : retour au combat
        self.assertEqual(self.io[POWCNT1], 0x820F)
        self.irq()
        self.load(3, 12)                                        # animation : la bascule manuelle reste
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x020F)
        self.irq(0x0FF); self.irq()                             # second L+R : etat du jeu
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_a_game_rewrite_is_followed(self):
        self.load(3, 14)
        self.irq()
        self.io[POWCNT1] = 0x820F                               # le jeu reaffirme son choix
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x020F)
        self.load(3, 12)                                        # fin de saisie : choix du jeu rendu
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)
        self.io[POWCNT1] = 0x020F                               # le jeu choisit lui-meme l'autre ecran
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x020F)
        self.load(3, 14)                                        # saisie : l'autre ecran du jeu vient en haut
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_known_limit_a_game_write_equal_to_the_shown_value_is_taken_as_ours(self):
        self.load(3, 14)
        self.irq()                                              # affiche 0x020F
        self.load(3, 12)
        self.io[POWCNT1] = 0x020F                               # indiscernable de notre propre ecriture
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_other_bits_of_powcnt1_are_kept(self):
        self.io[POWCNT1] = 0x8203
        self.load(3, 13)
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x0203)


class FindAuto(unittest.TestCase):
    SIG = swap.AUTO_FAMILIES["CPU"].signature

    def arm9(self, pointers=(TABLE, TABLE + 0x40, TABLE + 0x80), copies=1):
        body = bytearray(0x400)
        for k in range(copies):
            at = 0x100 + 0x80 * k
            body[at:at + len(self.SIG)] = self.SIG
            struct.pack_into("<3I", body, at + len(self.SIG), *pointers)
        return bytes(body)

    def test_platinum_of_any_language(self):
        for code in ("CPUF", "CPUE", "CPUJ", "CPUD"):
            auto = swap.find_auto(code, self.arm9(), BASE)
            self.assertEqual((auto.table, auto.entries, auto.ids), (TABLE, 24, (13, 14)), code)

    def test_no_auto_when_unsure(self):
        self.assertIsNone(swap.find_auto("IRBO", self.arm9(), BASE))           # famille sans table connue
        self.assertIsNone(swap.find_auto("CPUF", bytes(0x400), BASE))          # signature absente
        self.assertIsNone(swap.find_auto("CPUF", self.arm9(copies=2), BASE))   # ambigue
        self.assertIsNone(swap.find_auto("CPUF", self.arm9((TABLE, TABLE + 0x48, TABLE + 0x80)), BASE))
        self.assertIsNone(swap.find_auto("CPUF", self.arm9((0x01FF0000, 0x01FF0040, 0x01FF0080)), BASE))

    def with_screen_helper(self, copies=1):
        body = bytearray(self.arm9())
        for k in range(copies):
            body[0x200 + 0x40 * k:0x200 + 0x40 * k + len(swap._PT_SCREEN)] = swap._PT_SCREEN
        return bytes(body)

    def test_platinum_screen_helper_puts_engine_a_on_top(self):
        """Clavier des noms et ecrans « moteur A en bas » : le saut vers la branche CLR devient un nop (PT-T8-4)."""
        auto = swap.find_auto("CPUF", self.with_screen_helper(), BASE)
        self.assertEqual(auto.a9_patches, ((0x208, bytes.fromhex("c046")),))
        self.assertEqual(swap._PT_SCREEN[8:10], bytes.fromhex("04d1"))                 # bne vers CLR
        header, arm9, ovs = synthetic_arm9()
        header = bytearray(header); header[12:16] = b"CPUF"
        arm9 = bytearray(arm9); arm9[0x300:0x340] = self.arm9()[0x100:0x140]
        arm9[0x340:0x340 + len(swap._PT_SCREEN)] = swap._PT_SCREEN
        lay = swap.analyse(bytes(header), bytes(arm9), ovs)
        out = swap.patch_arm9(bytes(arm9), lay)
        self.assertEqual(out[0x340:0x340 + 30], swap._PT_SCREEN[:8] + bytes.fromhex("c046") + swap._PT_SCREEN[10:])

    def test_screen_helper_left_alone_when_absent_or_ambiguous(self):
        self.assertEqual(swap.find_auto("CPUF", self.arm9(), BASE).a9_patches, ())
        self.assertEqual(swap.find_auto("CPUF", self.with_screen_helper(copies=2), BASE).a9_patches, ())
        self.assertEqual(swap.find_auto("IREF", self.with_screen_helper(), BASE), None)

    def test_analyse_and_patch_use_the_auto_stub_for_platinum(self):
        header, arm9, ovs = synthetic_arm9()
        header = bytearray(header); header[12:16] = b"CPUF"
        arm9 = bytearray(arm9); arm9[0x300:0x300 + len(self.SIG)] = self.SIG
        struct.pack_into("<3I", arm9, 0x300 + len(self.SIG), TABLE, TABLE + 0x40, TABLE + 0x80)
        lay = swap.analyse(bytes(header), bytes(arm9), ovs)
        self.assertEqual(lay.auto, AUTO)
        out = swap.patch_arm9(bytes(arm9), lay)
        self.assertIn(swap.build_auto_stub(lay.irq_addr, AUTO), out)
        self.assertEqual(swap.build_auto_stub(0, AUTO)[:16], swap.build_stub(0)[:16])   # relecture (route)


DISPCNT_B = 0x04001000
GLOBAL, STRUCT, BW_TABLE = 0x02146938, 0x0221605C, 0x0221606C
BW = swap.Auto("Black/White", 0, 24, (93, 94), GLOBAL, 4, 0x100, flip=(70, 91))


class AutoSwapBlack(unittest.TestCase):
    """Noire : table atteinte par le pointeur global du jeu ; bascule si combat (93/94) ET BG0 du bas actif."""

    def setUp(self):
        stub = swap.build_auto_stub(0x01FF8000, BW)
        self.mem = {swap.STUB_ADDR + 4 * i: w for i, w in enumerate(struct.unpack(f"<{len(stub) // 4}I", stub))}
        self.mem[GLOBAL], self.mem[STRUCT + 4] = STRUCT, BW_TABLE
        for i, ovid in enumerate((10, 11, 20, 21, 18, 24)):          # terrain
            self.mem[BW_TABLE + 8 * i], self.mem[BW_TABLE + 8 * i + 4] = ovid, 1
        self.io = {KEYINPUT: 0x3FF, POWCNT1: 0x820F, DISPCNT_B: 0x00011510}
        self.cpu = Arm(self.mem, self.io)

    def battle(self):
        for i, ovid in enumerate((93, 94, 95, 96)):
            self.mem[BW_TABLE + 8 * (2 + i)], self.mem[BW_TABLE + 8 * (2 + i) + 4] = ovid, 1

    def irq(self, keys=0x3FF):
        self.io[KEYINPUT] = keys
        self.assertEqual(self.cpu.run(swap.STUB_ADDR, 0x01FF8004, limit=600), 0x01FF8004)
        self.assertEqual(self.cpu.stack, [])

    def test_fits(self):
        self.assertLessEqual(len(swap.build_auto_stub(0x01FF80F0, BW)), swap.STUB_SPACE)

    def test_field_with_bg0_on_bottom_is_left_alone(self):
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_battle_phases_follow_bg0_of_the_bottom_engine(self):
        self.battle()
        for dispcnt_b, swapped in ((0x00011C13, False), (0x00011713, True), (0x00011F10, True), (0x00011C13, False)):
            self.io[DISPCNT_B] = dispcnt_b
            self.irq()
            self.assertEqual(self.io[POWCNT1], 0x020F if swapped else 0x820F, hex(dispcnt_b))

    def test_l_plus_r_still_xors(self):
        self.battle()
        self.io[DISPCNT_B] = 0x00011713
        self.irq(); self.irq(0x0FF); self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_null_pointers_mean_no_auto(self):
        self.battle()
        self.io[DISPCNT_B] = 0x00011713
        self.mem[STRUCT + 4] = 0
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)
        self.mem[GLOBAL] = 0
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)
        self.irq(0x0FF)                                          # L+R marche toujours
        self.assertEqual(self.io[POWCNT1], 0x020F)

    def test_find_auto_for_black_and_white(self):
        sig = swap.AUTO_FAMILIES["IRB"].signature
        body = bytearray(0x400)
        body[0x100:0x100 + len(sig)] = sig
        struct.pack_into("<I", body, 0x100 + len(sig), GLOBAL)
        for code in ("IRBO", "IRBF", "IRAO"):
            self.assertEqual(swap.find_auto(code, bytes(body), 0x02004000), BW, code)
        struct.pack_into("<I", body, 0x100 + len(sig), 0x01FF0000)
        self.assertIsNone(swap.find_auto("IRBF", bytes(body), 0x02004000))


B2_GLOBAL, B2_STRUCT, B2_TABLE = 0x021418A0, 0x021FFAD0, 0x021FFAE0
B2 = swap.Auto("Black 2/White 2", 0, 28, (167, 168), B2_GLOBAL, 4, 0x100, flip=(142, 165))


class AutoSwapBlack2(unittest.TestCase):
    """Noire 2 : meme mecanisme que Noire, regions 20/4/4 (28 paires) ; releve N2-AUTO-1 (combat 167-170)."""

    def setUp(self):
        self.base = swap.stub_base(B2)
        stub = swap.build_auto_stub(0x01FF8000, B2, self.base)
        self.mem = {self.base + 4 * i: w for i, w in enumerate(struct.unpack(f"<{len(stub) // 4}I", stub))}
        self.mem[B2_GLOBAL], self.mem[B2_STRUCT + 4] = B2_STRUCT, B2_TABLE
        self.load((12, 27, 35, 36, 33, 74, 112, 66, 80))             # terrain releve en jeu
        self.io = {KEYINPUT: 0x3FF, POWCNT1: 0x820F, DISPCNT_B: 0x00011713}
        self.cpu = Arm(self.mem, self.io)

    def load(self, ids, first=0):
        for slot in range(28):
            self.mem[B2_TABLE + 8 * slot], self.mem[B2_TABLE + 8 * slot + 4] = 0, 0
        for i, ovid in enumerate(ids):
            self.mem[B2_TABLE + 8 * (first + i)], self.mem[B2_TABLE + 8 * (first + i) + 4] = ovid, 1

    def irq(self, keys=0x3FF):
        self.io[KEYINPUT] = keys
        self.assertEqual(self.cpu.run(self.base, 0x01FF8004, limit=700), 0x01FF8004)
        self.assertEqual(self.cpu.stack, [])

    def test_fits(self):
        self.assertLessEqual(len(swap.build_auto_stub(0x01FF80F0, B2, self.base)), swap.ITCM_END - self.base)

    def test_bag_and_party_are_flipped_in_the_rom_not_at_run_time(self):
        self.assertEqual(B2.flip, (142, 165))
        self.assertFalse(set(B2.flip) & set(B2.menu_ids))            # sinon le XOR annulerait l'inversion
        for ovid, swapped in ((142, False), (165, False), (207, False)):  # resume : deja en haut
            self.load((12, 27, ovid))
            self.io[DISPCNT_B] = 0x00011C13
            self.irq()
            self.assertEqual(self.io[POWCNT1], 0x020F if swapped else 0x820F, ovid)


    def test_field_is_left_alone_even_with_bg0(self):
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_battle_input_up_animation_down(self):
        self.load((12, 27, 167, 168, 169, 170))
        for dispcnt_b, swapped in ((0x00011C13, False), (0x00011713, True), (0x00011C13, False)):
            self.io[DISPCNT_B] = dispcnt_b
            self.irq()
            self.assertEqual(self.io[POWCNT1], 0x020F if swapped else 0x820F, hex(dispcnt_b))

    def test_the_last_regions_are_read_too(self):
        self.load((168,), first=27)                                  # derniere paire de la region 2
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x020F)

    def test_l_plus_r_still_xors(self):
        self.load((12, 27, 167, 168, 169, 170))
        self.irq(); self.irq(0x0FF); self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_find_auto_for_black2_and_white2(self):
        sig = swap.AUTO_FAMILIES["IRE"].signature
        body = bytearray(0x400)
        body[0x100:0x100 + len(sig)] = sig
        struct.pack_into("<I", body, 0x100 + len(sig), B2_GLOBAL)
        for code in ("IREO", "IREF", "IRDO", "IRDJ"):
            self.assertEqual(swap.find_auto(code, bytes(body), 0x02004000), B2, code)
        self.assertIsNone(swap.find_auto("IRBF", bytes(body), 0x02004000))   # signature de Noire absente
        body[0x200:0x200 + len(sig)] = sig                                   # ambigue : rien
        self.assertIsNone(swap.find_auto("IREF", bytes(body), 0x02004000))


def clr_overlay():
    """Overlay Thumb synthetique : `POWCNT1 &= ~0x8000` (famille CLR de onescreen.sites)."""
    code = struct.pack("<8H", 0x4803, 0x4904, 0x8802, 0x4011, 0x8001, 0x4770, 0x46C0, 0x46C0)
    return code + struct.pack("<2I", 0x04000304, 0xFFFF7FFF)


class FlipOverlays(unittest.TestCase):
    """Inversion des sites dans la ROM (Noire 2 : sac, equipe) : un overlay modifie, les autres intacts."""

    class Ov:
        def __init__(self, data, file_id):
            self.data, self.ramAddress, self.fileID, self.compressed = data, 0x02199000, file_id, True

        def save(self, compress=False):
            return b"SAVED" + self.data

    class Rom:
        def __init__(self, ovs):
            self.ovs, self.files, self.arm9OverlayTable = ovs, {}, b""

        def loadArm9Overlays(self):
            return self.ovs

    def test_the_clr_site_becomes_a_set(self):
        from unittest import mock
        rom = self.Rom({142: self.Ov(clr_overlay(), 7), 165: self.Ov(b"\0" * 32, 8), 300: self.Ov(clr_overlay(), 9)})
        with mock.patch("ndspy.code.saveOverlayTable", return_value=b"TABLE"):
            self.assertEqual(swap.flip_overlays(rom, (142, 165)), (142,))         # 165 : aucun site, intact
        data = rom.ovs[142].data
        self.assertEqual(struct.unpack_from("<I", data, 0x14)[0], 0x8000)         # masque -> bit 15
        self.assertEqual(struct.unpack_from("<H", data, 6)[0] & 0xFFC0, 0x4300)  # ANDS -> ORRS
        self.assertFalse(rom.ovs[142].compressed)
        self.assertEqual(rom.files, {7: b"SAVED" + data})
        self.assertEqual(rom.ovs[300].data, clr_overlay())                       # hors liste : intact
        self.assertEqual(rom.arm9OverlayTable, b"TABLE")

    def test_nothing_to_flip_leaves_the_table_alone(self):
        rom = self.Rom({142: self.Ov(b"\0" * 32, 7)})
        self.assertEqual(swap.flip_overlays(rom, (142, 999)), ())
        self.assertEqual((rom.files, rom.arm9OverlayTable), ({}, b""))


MENUS = (142, 165, 207, 101, 102, 103, 104, 105, 106, 107, 108, 109)          # liste longue : programme > 256 o
B2M = swap.Auto("Black 2/White 2", 0, 28, (167, 168), B2_GLOBAL, 4, 0x100, MENUS)


class MenuSwap(unittest.TestCase):
    """Menus hors combat : bascule sans condition sur DISPCNT ; programme long place plus bas dans l'ITCM."""

    def setUp(self):
        self.base = swap.stub_base(B2M)
        stub = swap.build_auto_stub(0x01FF8000, B2M, self.base)
        self.mem = {self.base + 4 * i: w for i, w in enumerate(struct.unpack(f"<{len(stub) // 4}I", stub))}
        self.mem[B2_GLOBAL], self.mem[B2_STRUCT + 4] = B2_STRUCT, B2_TABLE
        self.io = {KEYINPUT: 0x3FF, POWCNT1: 0x820F, DISPCNT_B: 0x00011C13}   # BG0 du bas eteint
        self.cpu = Arm(self.mem, self.io)
        self.load(())

    def load(self, ids):
        for slot in range(28):
            self.mem[B2_TABLE + 8 * slot], self.mem[B2_TABLE + 8 * slot + 4] = 0, 0
        for i, ovid in enumerate((12, 27) + tuple(ids)):
            self.mem[B2_TABLE + 8 * i], self.mem[B2_TABLE + 8 * i + 4] = ovid, 1

    def irq(self, keys=0x3FF):
        self.io[KEYINPUT] = keys
        self.assertEqual(self.cpu.run(self.base, 0x01FF8004, limit=900), 0x01FF8004)
        self.assertEqual(self.cpu.stack, [])

    def test_the_long_program_goes_lower_but_stays_in_the_last_kilobyte(self):
        self.assertLess(self.base, swap.STUB_ADDR)
        self.assertGreaterEqual(self.base, swap.ITCM_END - swap.STUB_MAX)
        self.assertEqual(self.base % 0x100, 0)
        self.assertEqual(swap.stub_base(BW), swap.STUB_ADDR)                      # court : inchange
        self.assertEqual(swap.stub_base(None), swap.STUB_ADDR)

    def test_a_menu_comes_up_without_bg0_and_goes_back(self):
        for ids, swapped in (((), False), ((MENUS[0],), True), ((MENUS[-1],), True), ((), False)):
            self.load(ids)
            self.irq()
            self.assertEqual(self.io[POWCNT1], 0x020F if swapped else 0x820F, ids)

    def test_battle_keeps_its_bg0_rule(self):
        self.load((167, 168))
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)
        self.io[DISPCNT_B] = 0x00011713
        self.irq()
        self.assertEqual(self.io[POWCNT1], 0x020F)

    def test_l_plus_r_xors_with_a_menu(self):
        self.load((MENUS[1],))
        self.irq(); self.irq(0x0FF); self.irq()
        self.assertEqual(self.io[POWCNT1], 0x820F)

    def test_no_room_for_the_long_program_means_plain_lr(self):
        from unittest import mock
        header, arm9, ovs = synthetic_arm9()
        sig = bytes.fromhex("0bad0bad5eed5eed")
        body = bytearray(arm9)
        body[0x300:0x300 + len(sig)] = sig
        struct.pack_into("<I", body, 0x300 + len(sig), B2_GLOBAL)
        fam = swap.AutoFamily("Test", sig, 1, 28, (167, 168), "ptr", 4, 0x100, MENUS)
        with mock.patch.dict(swap.AUTO_FAMILIES, {"ZZZ": fam}):
            lay = swap.analyse(header, bytes(body), {1: (0x021D0000, 0x1000)})
            self.assertEqual(lay.auto.menu_ids, MENUS)
            self.assertLess(swap.stub_base(lay), swap.STUB_ADDR)
            lay = swap.analyse(header, bytes(body), {1: (swap.STUB_ADDR - 0x80, 0x40)})   # zone prise : L+R seul
            self.assertIsNone(lay.auto)
            self.assertEqual(swap.stub_base(lay), swap.STUB_ADDR)


class GenericFeatures(unittest.TestCase):
    """Fenetre : la ligne « bascule en combat » n'apparait que pour les familles qui l'ont."""

    def test_auto_families_get_the_battle_line(self):
        from osc.app import romconvert_model as m
        from osc.universal import swap
        for code in ("CPUF", "CPUE"):
            want = m.FEATURES_PLATINUM if swap.GEN4_BAR else m.FEATURES_LR_AUTO
            self.assertIs(m.generic_features("lr-swap", code), want, code)
        self.assertLessEqual(len(m.FEATURES_PLATINUM), 3)                  # tient dans la carte a 1366 x 768
        for code in ("IRBF", "IRAO", "IREF", "IRDJ", "IREO"):
            self.assertIs(m.generic_features("lr-swap", code), m.FEATURES_GEN5, code)

    def test_after_caption_follows_the_family(self):
        from types import SimpleNamespace as N
        from osc.app import romconvert_model as m
        swap_choice = N(name="lr-swap")
        self.assertEqual(m.after_caption(swap_choice, N(game_code="IREF")), m.AFTER_CAPTION_GEN5)
        self.assertEqual(m.after_caption(swap_choice, N(game_code="CPUF")), m.AFTER_CAPTION_SWAP)
        self.assertEqual(m.after_caption(N(name="crossover-x7"), N(game_code="IPKF")), m.AFTER_CAPTION)
        self.assertEqual(m.after_caption(None, None), m.AFTER_CAPTION)

    def test_gen5_points_say_what_is_not_tested(self):
        from osc.app import romconvert_model as m
        text = " ".join(t for _, t in m.FEATURES_GEN5)
        self.assertIn("Triple and rotation battles not tested", text)
        self.assertTrue(all(len(t) <= 60 for _, t in m.FEATURES_GEN5))          # tient dans la carte « Support »
        self.assertNotIn("all battles", text.lower())

    def test_diamond_pearl_say_the_battle_switch_is_untested(self):
        from osc.app import romconvert_model as m
        for code in ("ADAE", "APAE", "ADAF"):
            self.assertIs(m.generic_features("lr-swap", code), m.FEATURES_DP, code)
        text = " ".join(t for _, t in m.FEATURES_DP)
        self.assertIn("untested", text)
        self.assertTrue(all(len(t) <= 60 for _, t in m.FEATURES_DP))

    def test_diamond_pearl_switch_only_while_the_menu_layer_is_shown(self):
        # DP-EXP-1 : l'overlay 8 reste charge pendant les animations ; BG0 du moteur du bas = menu affiche
        from osc.universal import swap
        for code in ("ADA", "APA"):
            fam = swap.AUTO_FAMILIES[code]
            self.assertEqual((fam.ids, fam.need_b, fam.signature), ((8, 9), 0x100, swap.AUTO_FAMILIES["CPU"].signature))
        self.assertEqual(swap.AUTO_FAMILIES["CPU"].need_b, 0)                     # Platine : inchange

    def test_other_games_keep_plain_lr(self):
        from osc.app import romconvert_model as m
        for code in ("ZZZE", "", None):
            self.assertIs(m.generic_features("lr-swap", code), m.FEATURES_GENERIC["lr-swap"], code)
        self.assertIs(m.generic_features("1screenhgss-generic", "IPKE"), m.FEATURES_GENERIC["1screenhgss-generic"])


if __name__ == "__main__":
    unittest.main()
