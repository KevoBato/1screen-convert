# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Assembleur ARM de la couche universelle : encodages connus (SDK, ARM ARM) et equivalence avec swap.py."""
import struct
import unittest

from osc.universal import armasm, swap


def one(text, base=0x01FF0000, **symbols):
    return struct.unpack("<I", armasm.assemble(text, base, symbols)[:4])[0]


class KnownWords(unittest.TestCase):
    def test_sdk_irq_handler_words(self):
        sig = struct.unpack("<4I", swap.IRQ_SIGNATURE)
        self.assertEqual(one("push {lr}"), sig[0])
        self.assertEqual(one("mov ip, #0x04000000"), sig[1])
        self.assertEqual(one("add ip, ip, #0x210"), sig[2])
        self.assertEqual(one("ldr r1, [ip, #-8]"), sig[3])

    def test_reference_encodings(self):
        cases = {
            "bx lr": 0xE12FFF1E,
            "mul r0, r1, r2": 0xE0000291,
            "mla r0, r1, r2, r3": 0xE0203291,
            "ldrb r0, [r1, r2, lsl #2]": 0xE7D10102,
            "strb r0, [r1], #1": 0xE4C10001,
            "ldmia r0!, {r1-r3}": 0xE8B0000E,
            "pop {r4-r11, pc}": 0xE8BD8FF0,
            "orr r0, r0, r1, lsl #4": 0xE1800201,
            "mov r0, r1, lsr r2": 0xE1A00231,
            "lsr r0, r1, #3": 0xE1A001A1,
            "cmp r0, #0": 0xE3500000,
            "subs r4, r4, #1": 0xE2544001,
            "ldrsh r0, [r1, #2]": 0xE1D100F2,
            "strh r0, [r1, r2]": 0xE18100B2,
            "ldrh r0, [r1], #2": 0xE0D100B2,
            "movne r0, #1": 0x13A00001,
            "andeqs r0, r0, #0xF": 0x0210000F,
            "mov r0, #-1": 0xE3E00000,
            "add r0, r0, #-4": 0xE2400004,
            "tst r0, #0x8000": 0xE3100902,
            "str r0, [r1, #4]!": 0xE5A10004,
            "ldr r0, [r1, -r2]": 0xE7110002,
        }
        for text, word in cases.items():
            self.assertEqual(one(text), word, text)

    def test_same_words_as_the_swap_helpers(self):
        self.assertEqual(one("ldrh r0, [r3, #0x30]"), swap.ldrh(0, 3, 0x30))
        self.assertEqual(one("strh r0, [r3, #4]"), swap.strh(0, 3, 4))
        self.assertEqual(one("eor r0, r0, #0x8000"), swap.eor(0, 0, 0x8000))
        self.assertEqual(one("ldr r2, [r1, #4]"), swap.ldr(2, 1, 4))
        self.assertEqual(one("cmp r2, ip"), swap.cmp_reg(2, 12))

    def test_branches_and_literals(self):
        code = armasm.assemble("""
        start:  ldr r0, =0x12345678
                beq start
                bl far
                blt start
        far:    bx lr
        """, 0x01FF0000)
        words = struct.unpack(f"<{len(code) // 4}I", code)
        self.assertEqual(words[0], 0xE59F000C)                      # litteral apres le programme (5e mot)
        self.assertEqual(words[5], 0x12345678)
        self.assertEqual(words[1], 0x0AFFFFFD)
        self.assertEqual(words[2], swap.branch(0x01FF0008, 0x01FF0010) | 0x01000000)
        self.assertEqual(words[3] >> 28, 0xB)

    def test_unencodable_immediate_is_refused(self):
        with self.assertRaises(armasm.AsmError):
            one("orr r0, r0, #0x12345")
        with self.assertRaises(armasm.AsmError):
            one("frob r0")

    def test_operand_expressions_are_arithmetic_only(self):
        """Pas d'eval : symboles, entiers et operateurs arithmetiques seulement ; tout le reste est refuse."""
        asm = armasm.Assembler(0x01FFF000, {"BASE": 0x100})
        self.assertEqual(asm.value("#(BASE + 4) << 2 | 1"), 0x411)
        self.assertEqual(asm.value("-4"), 0xFFFFFFFC)
        self.assertEqual(asm.value("~0 & 0xFF"), 0xFF)
        for bad in ("__import__('os')", "BASE.__class__", "[1][0]", "'a'", "1 if 1 else 2", "1.5", "MISSING", "1 +"):
            with self.assertRaises(armasm.AsmError, msg=bad):
                asm.value(bad)



class Simulated(unittest.TestCase):
    """Programmes assembles puis executes par tests/multi/armsim.py."""

    def run_prog(self, text, setup=None):
        from tests.multi import armsim
        base = 0x01FF0000
        blob = armasm.assemble(text + "\nend: b end\n", base)
        mem = armsim.Mem()
        armsim.load(mem, base, blob)
        ram = mem.add(0x02000000, 0x1000, "ram")
        cpu = armsim.Cpu(mem)
        cpu.r[13] = 0x02000F00
        if setup:
            setup(cpu, ram)
        words = struct.unpack(f"<{len(blob) // 4}I", blob)
        end = base + 4 * next(i for i, w in enumerate(words) if w == 0xEAFFFFFE)
        cpu.run(base, end)
        return cpu, ram

    def test_blx_register_calls_and_returns(self):
        cpu, _ = self.run_prog("""
            mov r0, #1
            ldr ip, =fn
            blx ip
            add r0, r0, #100
            b end
        fn: add r0, r0, #10
            bx lr
        """)
        self.assertEqual(cpu.r[0], 111)

    def test_copy_loop_with_post_increment_and_flags(self):
        cpu, ram = self.run_prog("""
            ldr r0, =0x02000000
            ldr r1, =0x02000100
            mov r2, #8
        loop: ldrb r3, [r0], #1
            add r3, r3, #1
            strb r3, [r1], #1
            subs r2, r2, #1
            bne loop
        """, lambda c, m: m.__setitem__(slice(0, 8), bytes(range(8))))
        self.assertEqual(bytes(ram[0x100:0x108]), bytes(range(1, 9)))
        self.assertTrue(cpu.z)

    def test_push_pop_shifts_and_signed_loads(self):
        def setup(c, m):
            m[0:2] = b"\xFE\xFF"
        cpu, _ = self.run_prog("""
            mov r4, #5
            push {r4-r6, lr}
            mov r4, #9
            pop {r4-r6, lr}
            ldr r0, =0x02000000
            ldrsh r1, [r0]
            ldrh r2, [r0]
            mov r3, r2, lsl #4
            mov r5, #3
            mov r6, r3, lsr r5
            cmp r1, #0
            movlt r7, #1
            movge r7, #2
        """, setup)
        self.assertEqual((cpu.r[4], cpu.r[1], cpu.r[2], cpu.r[3], cpu.r[6], cpu.r[7]),
                         (5, 0xFFFFFFFE, 0xFFFE, 0xFFFE0, 0x1FFFC, 1))
        self.assertEqual(cpu.r[13], 0x02000F00)


if __name__ == "__main__":
    unittest.main()
