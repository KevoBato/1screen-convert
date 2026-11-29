"""Micro-simulateur Thumb (ARMv5TE) pour les tests du code resident : aucun emulateur, aucune donnee de jeu.

Il execute les OCTETS REELS d'un bloc resident (x8, modules de laboratoire) et des routines du hook amont
(`OneScreen_SetSwap`, `OneScreen_MainRamRange`, lues dans `hook.bin`) sur une memoire synthetique :

- ITCM 0x01FF8000-0x01FFFFFF, RAM principale 0x02000000-0x023FFFFF ;
- une seule entree/sortie modelisee : POWCNT1 (0x04000304, demi-mot) ;
- tout autre acces leve `Fault` : un pointeur non verifie qui part vers les E/S fait echouer le test.

Les acces non alignes levent aussi `Fault` (l'ARM946E-S ferait une rotation silencieuse : on refuse).
Les fonctions de haut niveau (`hle`) remplacent du code qu'on ne veut pas executer (OneScreen_Frame amont).
Seul le sous-ensemble Thumb utilise par ces blocs est decode ; une instruction inconnue leve `Unsupported`.
Ce n'est pas un emulateur de la DS : ni video, ni interruptions, ni temps. Un PASS ici est un PASS de routine.
"""

from __future__ import annotations

import dataclasses
import struct

ITCM = (0x01FF8000, 0x8000)
MAIN_RAM = (0x02000000, 0x400000)
POWCNT1 = 0x04000304
RETURN = 0xFFFFFFF1                     # adresse de retour sentinelle (bit 0 : Thumb)


class Fault(Exception):
    """Acces memoire hors des zones modelisees, ou non aligne."""


class Unsupported(Exception):
    """Instruction hors du sous-ensemble decode."""


@dataclasses.dataclass
class Write:
    pc: int
    value: int


class Machine:
    def __init__(self):
        self.mem = {ITCM[0]: bytearray(ITCM[1]), MAIN_RAM[0]: bytearray(MAIN_RAM[1])}
        self.powcnt1 = 0x820F
        self.powcnt_writes: list[Write] = []
        self.reads: list[int] = []
        self.r = [0] * 16
        self.n = self.z = self.c = self.v = False
        self.hle = {}
        self.steps = 0
        self.cur = 0
        self.r[13] = 0x023FF000           # pile synthetique en RAM principale

    # ---------------------------------------------------------------- memoire
    def _region(self, addr, size):
        for base, buf in self.mem.items():
            if base <= addr and addr + size <= base + len(buf):
                return buf, addr - base
        return None, 0

    def load(self, addr, data):
        buf, off = self._region(addr, len(data))
        if buf is None:
            raise Fault(f"chargement hors zone {addr:#x}")
        buf[off:off + len(data)] = data

    def read(self, addr, size):
        if addr % size:
            raise Fault(f"lecture non alignee {addr:#x}/{size}")
        self.reads.append(addr)
        if addr == POWCNT1 and size == 2:
            return self.powcnt1
        buf, off = self._region(addr, size)
        if buf is None:
            raise Fault(f"lecture hors zone {addr:#010x}/{size} (pc {self.r[15]:#x})")
        return int.from_bytes(buf[off:off + size], "little")

    def _fetch(self, addr):
        buf, off = self._region(addr, 2)
        if buf is None or addr & 1:
            raise Fault(f"execution hors zone {addr:#x}")
        return buf[off] | buf[off + 1] << 8

    def write(self, addr, size, value):
        if addr % size:
            raise Fault(f"ecriture non alignee {addr:#x}/{size}")
        value &= (1 << (8 * size)) - 1
        if addr == POWCNT1 and size == 2:
            self.powcnt1 = value
            self.powcnt_writes.append(Write(self.cur, value))
            return
        buf, off = self._region(addr, size)
        if buf is None:
            raise Fault(f"ecriture hors zone {addr:#010x}/{size} (pc {self.r[15]:#x})")
        buf[off:off + size] = value.to_bytes(size, "little")

    def w32(self, addr, value):
        self.write(addr, 4, value)

    def r32(self, addr):
        return self.read(addr, 4)

    # --------------------------------------------------------------- drapeaux
    def _nz(self, value):
        value &= 0xFFFFFFFF
        self.n, self.z = bool(value >> 31), value == 0
        return value

    def _add(self, a, b, carry=0):
        res = a + b + carry
        self.c = res > 0xFFFFFFFF
        sa, sb, sr = a >> 31, b >> 31, (res >> 31) & 1
        self.v = sa == sb and sr != sa
        return self._nz(res)

    def _sub(self, a, b, carry=1):
        return self._add(a, (~b) & 0xFFFFFFFF, carry)

    def _cond(self, cond):
        n, z, c, v = self.n, self.z, self.c, self.v
        return (z, not z, c, not c, n, not n, v, not v, c and not z, not c or z, n == v, n != v,
                not z and n == v, z or n != v, True)[cond]

    # -------------------------------------------------------------- execution
    def call(self, addr, *args, max_steps=100000):
        """Appelle une routine Thumb (adresse impaire ou paire) et rend r0."""
        for i, a in enumerate(args):
            self.r[i] = a & 0xFFFFFFFF
        self.r[14] = RETURN
        self.r[15] = addr & ~1
        start = self.steps
        while self.r[15] != RETURN & ~1:
            if self.steps - start > max_steps:
                raise Fault("boucle sans fin")
            self.step()
        return self.r[0]

    def _branch(self, target):
        if target == RETURN or target == RETURN & ~1:
            self.r[15] = RETURN & ~1
            return
        if not target & 1:
            raise Unsupported(f"passage en ARM vers {target:#x}")
        self.r[15] = target & ~1

    def step(self):
        pc = self.r[15]
        self.cur = pc
        if pc in self.hle:
            self.hle[pc](self)
            self._branch(self.r[14])
            self.steps += 1
            return
        ins = self._fetch(pc)
        self.steps += 1
        self.r[15] = pc + 2
        rv = pc + 4                       # valeur de PC lue par l'instruction
        r = self.r
        op = ins >> 11
        if op <= 2:                       # decalage immediat
            imm, rs, rd = (ins >> 6) & 31, (ins >> 3) & 7, ins & 7
            val = r[rs]
            if op == 0:
                if imm:
                    self.c = bool((val >> (32 - imm)) & 1)
                    val = (val << imm) & 0xFFFFFFFF
            elif op == 1:
                imm = imm or 32
                self.c = bool((val >> (imm - 1)) & 1)
                val = val >> imm if imm < 32 else 0
            else:
                imm = imm or 32
                self.c = bool((val >> (imm - 1)) & 1) if imm < 32 else bool(val >> 31)
                sval = val - (1 << 32) if val >> 31 else val
                val = (sval >> min(imm, 31)) & 0xFFFFFFFF
            r[rd] = self._nz(val)
        elif op == 3:                     # add/sub registre ou imm3
            rn_or_imm, rs, rd = (ins >> 6) & 7, (ins >> 3) & 7, ins & 7
            b = rn_or_imm if ins & 0x400 else r[rn_or_imm]
            r[rd] = self._sub(r[rs], b) if ins & 0x200 else self._add(r[rs], b)
        elif op <= 7:                     # mov/cmp/add/sub imm8
            rd, imm = (ins >> 8) & 7, ins & 0xFF
            kind = op - 4
            if kind == 0:
                r[rd] = self._nz(imm)
            elif kind == 1:
                self._sub(r[rd], imm)
            elif kind == 2:
                r[rd] = self._add(r[rd], imm)
            else:
                r[rd] = self._sub(r[rd], imm)
        elif ins >> 10 == 0b010000:       # ALU
            alu, rs, rd = (ins >> 6) & 15, (ins >> 3) & 7, ins & 7
            a, b = r[rd], r[rs]
            if alu == 0x0:
                r[rd] = self._nz(a & b)
            elif alu == 0x1:
                r[rd] = self._nz(a ^ b)
            elif alu in (0x2, 0x3):
                s = b & 0xFF
                if s:
                    if alu == 0x2:
                        self.c = bool((a >> (32 - s)) & 1) if s <= 32 else False
                        a = (a << s) & 0xFFFFFFFF if s < 32 else 0
                    else:
                        self.c = bool((a >> (s - 1)) & 1) if s <= 32 else False
                        a = a >> s if s < 32 else 0
                r[rd] = self._nz(a)
            elif alu == 0x5:
                r[rd] = self._add(a, b, int(self.c))
            elif alu == 0x6:
                r[rd] = self._sub(a, b, int(self.c))
            elif alu == 0x8:
                self._nz(a & b)
            elif alu == 0x9:
                r[rd] = self._sub(0, b)
            elif alu == 0xA:
                self._sub(a, b)
            elif alu == 0xB:
                self._add(a, b)
            elif alu == 0xC:
                r[rd] = self._nz(a | b)
            elif alu == 0xD:
                r[rd] = self._nz(a * b)
            elif alu == 0xE:
                r[rd] = self._nz(a & ~b)
            elif alu == 0xF:
                r[rd] = self._nz(~b)
            else:
                raise Unsupported(f"ALU {alu:#x} a {pc:#x}")
        elif ins >> 10 == 0b010001:       # registres hauts, bx/blx
            sub, h1, h2 = (ins >> 8) & 3, (ins >> 7) & 1, (ins >> 6) & 1
            rs, rd = ((ins >> 3) & 7) | (h2 << 3), (ins & 7) | (h1 << 3)
            val = rv if rs == 15 else r[rs]
            if sub == 0:
                if rd == 15:
                    raise Unsupported("add pc")
                r[rd] = (r[rd] + val) & 0xFFFFFFFF
            elif sub == 1:
                self._sub(rv if rd == 15 else r[rd], val)
            elif sub == 2:
                if rd == 15:
                    raise Unsupported("mov pc")
                r[rd] = val
            else:
                if h1:
                    r[14] = (pc + 2) | 1
                self._branch(val)
        elif op == 9:                     # ldr pc-relatif
            rd = (ins >> 8) & 7
            r[rd] = self.r32((rv & ~3) + (ins & 0xFF) * 4)
        elif ins >> 12 == 0b0101:         # registre de decalage
            opc, ro, rb, rd = (ins >> 9) & 7, (ins >> 6) & 7, (ins >> 3) & 7, ins & 7
            addr = (r[rb] + r[ro]) & 0xFFFFFFFF
            if opc == 0:
                self.write(addr, 4, r[rd])
            elif opc == 1:
                self.write(addr, 2, r[rd])
            elif opc == 2:
                self.write(addr, 1, r[rd])
            elif opc == 4:
                r[rd] = self.read(addr, 4)
            elif opc == 5:
                r[rd] = self.read(addr, 2)
            elif opc == 6:
                r[rd] = self.read(addr, 1)
            else:
                raise Unsupported(f"ldrs a {pc:#x}")
        elif ins >> 13 == 0b011:          # ldr/str imm5 mot ou octet
            byte, load = (ins >> 12) & 1, (ins >> 11) & 1
            imm, rb, rd = (ins >> 6) & 31, (ins >> 3) & 7, ins & 7
            size = 1 if byte else 4
            addr = (r[rb] + imm * size) & 0xFFFFFFFF
            if load:
                r[rd] = self.read(addr, size)
            else:
                self.write(addr, size, r[rd])
        elif ins >> 12 == 0b1000:         # ldrh/strh imm5
            imm, rb, rd = (ins >> 6) & 31, (ins >> 3) & 7, ins & 7
            addr = (r[rb] + imm * 2) & 0xFFFFFFFF
            if ins & 0x800:
                r[rd] = self.read(addr, 2)
            else:
                self.write(addr, 2, r[rd])
        elif ins >> 12 == 0b1001:         # ldr/str sp-relatif
            rd, addr = (ins >> 8) & 7, (r[13] + (ins & 0xFF) * 4) & 0xFFFFFFFF
            if ins & 0x800:
                r[rd] = self.r32(addr)
            else:
                self.w32(addr, r[rd])
        elif ins >> 12 == 0b1010:         # add rd, pc|sp, imm8
            rd = (ins >> 8) & 7
            r[rd] = (((r[13]) if ins & 0x800 else (rv & ~3)) + (ins & 0xFF) * 4) & 0xFFFFFFFF
        elif ins >> 8 == 0b10110000:      # add/sub sp
            imm = (ins & 0x7F) * 4
            r[13] = (r[13] - imm if ins & 0x80 else r[13] + imm) & 0xFFFFFFFF
        elif ins & 0xF600 == 0xB400:      # push/pop
            regs = [i for i in range(8) if ins & (1 << i)]
            if ins & 0x800:
                target = None
                for i in regs:
                    r[i] = self.r32(r[13])
                    r[13] += 4
                if ins & 0x100:
                    target = self.r32(r[13])
                    r[13] += 4
                    self._branch(target)
            else:
                if ins & 0x100:
                    regs = regs + [14]
                r[13] -= 4 * len(regs)
                for k, i in enumerate(regs):
                    self.w32(r[13] + 4 * k, r[i])
        elif ins >> 12 == 0b1100:         # ldmia/stmia
            rb, regs = (ins >> 8) & 7, [i for i in range(8) if ins & (1 << i)]
            addr = r[rb]
            for i in regs:
                if ins & 0x800:
                    r[i] = self.r32(addr)
                else:
                    self.w32(addr, r[i])
                addr += 4
            if not (ins & 0x800 and rb in regs):
                r[rb] = addr
        elif ins >> 12 == 0b1101:         # branchement conditionnel
            cond = (ins >> 8) & 15
            if cond >= 14:
                raise Unsupported(f"swi/indefini a {pc:#x}")
            if self._cond(cond):
                off = ins & 0xFF
                off = off - 256 if off & 0x80 else off
                self.r[15] = rv + off * 2
        elif op == 0b11100:               # b
            off = ins & 0x7FF
            off = off - 2048 if off & 0x400 else off
            self.r[15] = rv + off * 2
        elif op == 0b11110:               # bl/blx, premiere moitie
            lo = self._fetch(pc + 2)
            if lo >> 11 not in (0b11111, 0b11101):
                raise Unsupported(f"bl incomplet a {pc:#x}")
            off = ((ins & 0x7FF) << 12) | ((lo & 0x7FF) << 1)
            if off & (1 << 22):
                off -= 1 << 23
            r[14] = (pc + 4) | 1
            target = pc + 4 + off
            if lo >> 11 == 0b11101:
                raise Unsupported(f"blx vers ARM a {pc:#x}")
            self.r[15] = target & ~1
        else:
            raise Unsupported(f"instruction {ins:#06x} a {pc:#x}")


def thumb_words(code: bytes):
    return struct.unpack(f"<{len(code) // 2}H", code[: len(code) // 2 * 2])
