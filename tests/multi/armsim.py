# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Simulateur ARM (ARMv5, mode ARM) pour tester les programmes de la couche universelle hors emulateur.

Memoire en regions (bytearray) ; tout acces hors region leve une erreur (pointeur faux = test rouge).
Instructions : traitement de donnees (drapeaux NZCV), mul/mla, ldr/str(b), ldrh/strh/ldrsh/ldrsb, ldm/stm,
b/bl/bx. Pas de Thumb, pas de coprocesseur.
"""
import struct


class Fault(AssertionError):
    pass


class Mem:
    def __init__(self):
        self.regions = []                         # (debut, bytearray, nom)
        self.writes = []                          # journal (adresse, taille, valeur) pour les registres

    def add(self, start, size_or_data, name=""):
        data = bytearray(size_or_data) if isinstance(size_or_data, int) else bytearray(size_or_data)
        self.regions.append((start, data, name))
        return data

    def _find(self, addr, size):
        for start, data, _ in self.regions:
            if start <= addr and addr + size <= start + len(data):
                return data, addr - start
        raise Fault(f"acces hors memoire a {addr:#010x} ({size} o)")

    def read(self, addr, size):
        data, off = self._find(addr, size)
        return int.from_bytes(data[off:off + size], "little")

    def write(self, addr, value, size):
        data, off = self._find(addr, size)
        data[off:off + size] = (value & ((1 << (8 * size)) - 1)).to_bytes(size, "little")
        if addr >= 0x04000000:
            self.writes.append((addr, size, value & ((1 << (8 * size)) - 1)))


def ror(v, n):
    n &= 31
    return ((v >> n) | (v << (32 - n))) & 0xFFFFFFFF if n else v


class Cpu:
    def __init__(self, mem):
        self.mem = mem
        self.r = [0] * 16
        self.n = self.z = self.c = self.v = False
        self.steps = 0

    def cond(self, c):
        n, z, cf, v = self.n, self.z, self.c, self.v
        return [z, not z, cf, not cf, n, not n, v, not v, cf and not z, not cf or z, n == v, n != v,
                not z and n == v, z or n != v, True, False][c]

    def shifter(self, op):
        """Operande 2 -> (valeur, retenue)."""
        if op & (1 << 25):
            rot = ((op >> 8) & 0xF) * 2
            v = ror(op & 0xFF, rot)
            return v, (v >> 31) & 1 if rot else self.c
        rm = self.reg(op & 0xF)
        kind = (op >> 5) & 3
        if op & 0x10:
            amount = self.r[(op >> 8) & 0xF] & 0xFF
            if amount == 0:
                return rm, self.c
        else:
            amount = (op >> 7) & 0x1F
            if amount == 0:
                if kind == 0:
                    return rm, self.c
                if kind in (1, 2):
                    amount = 32
                else:                                   # rrx
                    return (rm >> 1) | (int(self.c) << 31), rm & 1
        if kind == 0:
            if amount >= 33:
                return 0, 0
            return (rm << amount) & 0xFFFFFFFF, (rm >> (32 - amount)) & 1
        if kind == 1:
            if amount >= 33:
                return 0, 0
            return (rm >> amount) if amount < 32 else 0, (rm >> (amount - 1)) & 1
        if kind == 2:
            s = rm - (1 << 32) if rm & 0x80000000 else rm
            if amount >= 32:
                return (0xFFFFFFFF if s < 0 else 0), (rm >> 31) & 1
            return (s >> amount) & 0xFFFFFFFF, (rm >> (amount - 1)) & 1
        return ror(rm, amount), (ror(rm, amount) >> 31) & 1

    def reg(self, i):
        return (self.pc + 8) & 0xFFFFFFFF if i == 15 else self.r[i]

    def run(self, pc, stop, limit=1_000_000):
        self.pc = pc
        while self.pc != stop:
            self.steps += 1
            if self.steps > limit:
                raise Fault("trop d'instructions (boucle ?)")
            op = self.mem.read(self.pc, 4)
            if not self.cond(op >> 28):
                self.pc += 4
                continue
            self.exec(op)
        return self.pc

    def exec(self, op):
        pc = self.pc
        nxt = pc + 4
        if op & 0x0FFFFFD0 == 0x012FFF10:                      # bx / blx registre
            nxt = self.r[op & 0xF]
            if op & 0x20:
                self.r[14] = pc + 4
            if nxt & 1:
                raise Fault("passage en Thumb non simule")
        elif op & 0x0E000000 == 0x0A000000:                    # b / bl
            off = op & 0xFFFFFF
            off -= (1 << 24) if off & 0x800000 else 0
            if op & 0x01000000:
                self.r[14] = pc + 4
            nxt = pc + 8 + 4 * off
        elif op & 0x0FC000F0 == 0x00000090:                    # mul / mla
            rd, rn, rs, rm = (op >> 16) & 0xF, (op >> 12) & 0xF, (op >> 8) & 0xF, op & 0xF
            v = self.r[rm] * self.r[rs] + (self.r[rn] if op & (1 << 21) else 0)
            v &= 0xFFFFFFFF
            self.r[rd] = v
            if op & (1 << 20):
                self.n, self.z = bool(v >> 31), v == 0
        elif op & 0x0E000090 == 0x00000090 and op & 0x60:      # ldrh/strh/ldrsb/ldrsh
            p, u, i, w, l = (op >> 24) & 1, (op >> 23) & 1, (op >> 22) & 1, (op >> 21) & 1, (op >> 20) & 1
            rn, rd, sh = (op >> 16) & 0xF, (op >> 12) & 0xF, (op >> 5) & 3
            off = ((op >> 4) & 0xF0 | op & 0xF) if i else self.r[op & 0xF]
            base = self.reg(rn)
            addr = (base + off if u else base - off) & 0xFFFFFFFF
            ea = addr if p else base
            if l:
                if sh == 1:
                    v = self.mem.read(ea, 2)
                elif sh == 2:
                    v = self.mem.read(ea, 1); v = v - 0x100 if v & 0x80 else v
                else:
                    v = self.mem.read(ea, 2); v = v - 0x10000 if v & 0x8000 else v
                if not p or w:
                    self.r[rn] = addr
                self.r[rd] = v & 0xFFFFFFFF
            else:
                self.mem.write(ea, self.r[rd], 2)
                if not p or w:
                    self.r[rn] = addr
        elif op & 0x0C000000 == 0x00000000:                    # traitement de donnees
            kind, s = (op >> 21) & 0xF, (op >> 20) & 1
            rn, rd = (op >> 16) & 0xF, (op >> 12) & 0xF
            b, carry = self.shifter(op)
            a = self.reg(rn)
            c_in = int(self.c)
            res, logical = 0, False
            arith = {2: (a, (~b) & 0xFFFFFFFF, 1), 3: (b, (~a) & 0xFFFFFFFF, 1), 4: (a, b, 0), 5: (a, b, c_in),
                     6: (a, (~b) & 0xFFFFFFFF, c_in), 7: (b, (~a) & 0xFFFFFFFF, c_in), 10: (a, (~b) & 0xFFFFFFFF, 1),
                     11: (a, b, 0)}
            if kind in arith:
                x, y, cin = arith[kind]
                full = x + y + cin
                res = full & 0xFFFFFFFF
                cflag = full >> 32
                vflag = ((x ^ res) & (y ^ res)) >> 31
            else:
                logical = True
                res = {0: a & b, 1: a ^ b, 8: a & b, 9: a ^ b, 12: a | b, 13: b, 14: a & ~b & 0xFFFFFFFF,
                       15: (~b) & 0xFFFFFFFF}[kind]
            if kind not in (8, 9, 10, 11):
                if rd == 15:
                    nxt = res
                else:
                    self.r[rd] = res
            if s or kind in (8, 9, 10, 11):
                self.n, self.z = bool(res >> 31), res == 0
                if logical:
                    self.c = bool(carry)
                else:
                    self.c, self.v = bool(cflag), bool(vflag)
        elif op & 0x0C000000 == 0x04000000:                    # ldr/str(b)
            i, p, u, bb, w, l = ((op >> k) & 1 for k in (25, 24, 23, 22, 21, 20))
            rn, rd = (op >> 16) & 0xF, (op >> 12) & 0xF
            if i:                                               # registre decale par immediat
                off, _ = self.shifter(op & ~(1 << 25))
            else:
                off = op & 0xFFF
            base = self.reg(rn)
            addr = (base + off if u else base - off) & 0xFFFFFFFF
            ea = addr if p else base
            size = 1 if bb else 4
            if l:
                v = self.mem.read(ea, size)
                if not p or w:
                    self.r[rn] = addr
                if rd == 15:
                    nxt = v
                else:
                    self.r[rd] = v
            else:
                self.mem.write(ea, self.reg(rd), size)
                if not p or w:
                    self.r[rn] = addr
        elif op & 0x0E000000 == 0x08000000:                    # ldm/stm
            p, u, w, l = (op >> 24) & 1, (op >> 23) & 1, (op >> 21) & 1, (op >> 20) & 1
            rn, regs = (op >> 16) & 0xF, op & 0xFFFF
            count = bin(regs).count("1")
            base = self.r[rn]
            addr = {(0, 1): base, (1, 1): base + 4, (0, 0): base - 4 * count + 4, (1, 0): base - 4 * count}[(p, u)]
            for k in range(16):
                if regs >> k & 1:
                    if l:
                        v = self.mem.read(addr, 4)
                        if k == 15:
                            nxt = v
                        else:
                            self.r[k] = v
                    else:
                        self.mem.write(addr, self.reg(k), 4)
                    addr += 4
            if w and not (l and regs >> rn & 1):
                self.r[rn] = (base + 4 * count if u else base - 4 * count) & 0xFFFFFFFF
        else:
            raise Fault(f"instruction non simulee {op:#010x} a {pc:#010x}")
        self.pc = nxt & 0xFFFFFFFF


def load(mem, base, blob):
    mem.add(base, blob, "programme")
    return struct.unpack(f"<{len(blob) // 4}I", blob)
