# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Petit assembleur ARM (ARMv5, mode ARM seulement) pour les programmes de la couche universelle.

Sous-ensemble : traitement de donnees (mov mvn add adc sub rsb and orr eor bic cmp cmn tst teq, suffixes S et
conditions, operande immediat ou registre decale par immediat ou registre), mul / mla, ldr / str / ldrb / strb
(decalage immediat ou registre decale, pre/post, ecriture en retour), ldrh / strh / ldrsh / ldrsb (immediat ou
registre), ldm / stm (ia ib da db, push / pop), b / bl / bx / blx registre, `ldr rd, =valeur` (reserve de
litteraux en fin de programme ou a `.pool`), `.word`, `.align`, etiquettes `nom:`. Commentaires : `@` ou `;`.

    words = assemble(texte, base=0x01FFF000, symbols={"IRQ": 0x01FF8000})
"""
from __future__ import annotations

import ast
import operator
import re
import struct

_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.LShift: operator.lshift,
           ast.RShift: operator.rshift, ast.BitOr: operator.or_, ast.BitAnd: operator.and_,
           ast.BitXor: operator.xor}
_UNOPS = {ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Invert: operator.invert}


def _eval_expr(node, symbols):
    """Evalue une expression d'operande : entiers, symboles, + - * / // % << >> | & ^ ~ et parentheses (pas d'eval)."""
    if isinstance(node, ast.Expression):
        return _eval_expr(node.body, symbols)
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.Name):
        return symbols[node.id]                     # KeyError si inconnu (ou __missing__ en passe 1)
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        return _BINOPS[type(node.op)](_eval_expr(node.left, symbols), _eval_expr(node.right, symbols))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNOPS:
        return _UNOPS[type(node.op)](_eval_expr(node.operand, symbols))
    raise AsmError(f"expression non prise en charge : {ast.dump(node)[:60]}")

CONDS = {"eq": 0, "ne": 1, "cs": 2, "hs": 2, "cc": 3, "lo": 3, "mi": 4, "pl": 5, "vs": 6, "vc": 7, "hi": 8, "ls": 9,
         "ge": 10, "lt": 11, "gt": 12, "le": 13, "al": 14}
DP = {"and": 0, "eor": 1, "sub": 2, "rsb": 3, "add": 4, "adc": 5, "sbc": 6, "rsc": 7, "tst": 8, "teq": 9, "cmp": 10,
      "cmn": 11, "orr": 12, "mov": 13, "bic": 14, "mvn": 15}
SHIFTS = {"lsl": 0, "lsr": 1, "asr": 2, "ror": 3}
REGS = {f"r{i}": i for i in range(16)} | {"sb": 9, "sl": 10, "fp": 11, "ip": 12, "sp": 13, "lr": 14, "pc": 15}


class AsmError(ValueError):
    pass


def encode_imm(value: int):
    value &= 0xFFFFFFFF
    for rot in range(16):
        v = ((value << (2 * rot)) | (value >> (32 - 2 * rot))) & 0xFFFFFFFF if rot else value
        if v < 0x100:
            return (rot << 8) | v
    return None


def _reg(tok: str) -> int:
    tok = tok.strip().lower()
    if tok not in REGS:
        raise AsmError(f"registre attendu : {tok!r}")
    return REGS[tok]


def _split(ops: str) -> list:
    """Separe les operandes par virgule, sans couper l'interieur des [] et {}."""
    out, depth, cur = [], 0, ""
    for ch in ops:
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip()); cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


class Assembler:
    def __init__(self, base: int, symbols: dict | None = None):
        self.base = base
        self.symbols = dict(symbols or {})

    # -------------------------------------------------------------------------------------------- valeurs
    def value(self, expr: str) -> int:
        expr = expr.strip().lstrip("#")
        try:
            return int(_eval_expr(ast.parse(expr, mode="eval"), self.symbols)) & 0xFFFFFFFF
        except KeyError as exc:
            raise AsmError(f"symbole inconnu dans {expr!r}") from exc
        except SyntaxError as exc:
            raise AsmError(f"expression invalide : {expr!r}") from exc

    def _shift(self, toks: list) -> int:
        """Operande 2 registre : rm[, lsl #n | lsl rs]."""
        rm = _reg(toks[0])
        if len(toks) == 1:
            return rm
        kind, _, amount = toks[1].strip().partition(" ")
        kind = kind.lower()
        amount = amount.strip()
        if kind == "rrx":
            return rm | 3 << 5
        if kind not in SHIFTS:
            raise AsmError(f"decalage inconnu {toks[1]!r}")
        if amount.startswith("#"):
            n = self.value(amount)
            if kind in ("lsr", "asr") and n == 32:
                n = 0
            if not 0 <= n < 32:
                raise AsmError(f"decalage hors limites {n}")
            return rm | SHIFTS[kind] << 5 | n << 7
        return rm | SHIFTS[kind] << 5 | 1 << 4 | _reg(amount) << 8

    # -------------------------------------------------------------------------------------------- instructions
    def encode(self, mnem: str, ops: str, at: int, pool) -> int:
        m = mnem.lower()
        toks = _split(ops)
        # branchements (bx / blx registre, puis b / bl : « blt » = b + lt, « bleq » = bl + eq)
        for base_op in ("bx", "blx"):
            mm = re.fullmatch(base_op + r"(" + "|".join(CONDS) + r")?", m)
            if mm:
                c = CONDS[mm.group(1) or "al"]
                return c << 28 | (0x012FFF10 if base_op == "bx" else 0x012FFF30) | _reg(toks[0])
        br = self._branch(m)
        if br is not None:
            link, c = br
            target = self.value(toks[0])
            delta = target - (at + 8)
            if delta % 4 or not -(1 << 25) <= delta < (1 << 25):
                raise AsmError(f"saut impossible vers {target:#x}")
            return c << 28 | 0xA << 24 | link << 24 | ((delta >> 2) & 0xFFFFFF)
        # multiplications
        mm = re.fullmatch(r"(mul|mla)(s?)(" + "|".join(CONDS) + r")?(s?)", m)
        if mm:
            s = 1 if (mm.group(2) or mm.group(4)) else 0
            c = CONDS[mm.group(3) or "al"]
            rd, rm, rs = _reg(toks[0]), _reg(toks[1]), _reg(toks[2])
            word = c << 28 | s << 20 | rd << 16 | rs << 8 | 0x90 | rm
            if mm.group(1) == "mla":
                word |= 1 << 21 | _reg(toks[3]) << 12
            return word
        # ldm / stm / push / pop
        mm = re.fullmatch(r"(push|pop)(" + "|".join(CONDS) + r")?", m)
        if mm:
            c = CONDS[mm.group(2) or "al"]
            regs = self._reglist(ops)
            return c << 28 | (0x092D0000 if mm.group(1) == "push" else 0x08BD0000) | regs
        mm = re.fullmatch(r"(ldm|stm)(" + "|".join(CONDS) + r")?(ia|ib|da|db|fd|ed|fa|ea)?(" + "|".join(CONDS) + r")?", m)
        if mm and m[:3] in ("ldm", "stm"):
            load = mm.group(1) == "ldm"
            c = CONDS[mm.group(2) or mm.group(4) or "al"]
            mode = mm.group(3) or "ia"
            mode = {"fd": "ia" if load else "db", "ea": "db" if load else "ia",
                    "ed": "ib" if load else "da", "fa": "da" if load else "ib"}.get(mode, mode)
            p = 1 if mode in ("ib", "db") else 0
            u = 1 if mode in ("ia", "ib") else 0
            rn_tok = toks[0]
            w = 1 if rn_tok.endswith("!") else 0
            rn = _reg(rn_tok.rstrip("!"))
            regs = self._reglist(ops[ops.index("{"):])
            return c << 28 | 0x08000000 | p << 24 | u << 23 | w << 21 | load << 20 | rn << 16 | regs
        # memoire
        mm = re.fullmatch(r"(ldr|str)(" + "|".join(CONDS) + r")?(b|h|sh|sb)?(" + "|".join(CONDS) + r")?", m)
        if mm:
            c = CONDS[mm.group(2) or mm.group(4) or "al"]
            return self._mem(mm.group(1) == "ldr", mm.group(3) or "", c, toks, at, pool)
        # traitement de donnees
        mm = re.fullmatch(r"(" + "|".join(DP) + r")(" + "|".join(CONDS) + r")?(s?)", m)
        if not mm:
            mm2 = re.fullmatch(r"(" + "|".join(DP) + r")(s)(" + "|".join(CONDS) + r")", m)
            if mm2:
                mm = mm2
                op, s, c = mm2.group(1), 1, CONDS[mm2.group(3)]
            else:
                # alias de decalage : lsl rd, rm, #n  -> mov rd, rm, lsl #n
                ms = re.fullmatch(r"(lsl|lsr|asr|ror)(s?)(" + "|".join(CONDS) + r")?", m)
                if ms:
                    s = "s" if ms.group(2) else ""
                    rest = toks[2] if len(toks) == 3 else toks[1]
                    src = toks[1] if len(toks) == 3 else toks[0]
                    return self.encode("mov" + s + (ms.group(3) or ""), f"{toks[0]}, {src}, {ms.group(1)} {rest}",
                                       at, pool)
                raise AsmError(f"instruction inconnue {mnem!r}")
        else:
            op, s, c = mm.group(1), 1 if mm.group(3) else 0, CONDS[mm.group(2) or "al"]
        code = DP[op]
        if code in (8, 9, 10, 11):
            s, rd, rn, rest = 1, 0, _reg(toks[0]), toks[1:]
        elif code in (13, 15):
            rd, rn, rest = _reg(toks[0]), 0, toks[1:]
        else:
            rd, rn, rest = _reg(toks[0]), _reg(toks[1]), toks[2:]
        word = c << 28 | code << 21 | s << 20 | rn << 16 | rd << 12
        if rest[0].strip().startswith("#") or rest[0].strip()[0].isdigit() or rest[0].strip().startswith("("):
            v = self.value(rest[0])
            imm = encode_imm(v)
            if imm is None:                     # mov/mvn, add/sub, cmp/cmn, and/bic : forme complementaire
                alt = {"mov": ("mvn", ~v), "mvn": ("mov", ~v), "add": ("sub", -v), "sub": ("add", -v),
                       "cmp": ("cmn", -v), "cmn": ("cmp", -v), "and": ("bic", ~v), "bic": ("and", ~v)}.get(op)
                if alt is None or encode_imm(alt[1]) is None:
                    raise AsmError(f"immediat non encodable {v:#x}")
                word = (word & ~(0xF << 21)) | DP[alt[0]] << 21
                imm = encode_imm(alt[1])
            return word | 1 << 25 | imm
        return word | self._shift(rest)

    def _branch(self, m: str):
        for link, name in ((1, "bl"), (0, "b")):
            if m.startswith(name):
                rest = m[len(name):]
                if rest == "":
                    return link, 14
                if rest in CONDS:
                    return link, CONDS[rest]
        return None

    def _reglist(self, text: str) -> int:
        inner = text[text.index("{") + 1:text.index("}")]
        mask = 0
        for part in inner.split(","):
            part = part.strip()
            if "-" in part:
                a, b = (_reg(x) for x in part.split("-"))
                for r in range(a, b + 1):
                    mask |= 1 << r
            elif part:
                mask |= 1 << _reg(part)
        return mask

    def _mem(self, load: bool, kind: str, c: int, toks: list, at: int, pool) -> int:
        rd = _reg(toks[0])
        addr = ",".join(toks[1:]).strip()
        if addr.startswith("="):
            if not load or kind:
                raise AsmError("ldr rd, =valeur seulement")
            lit_at = pool(None, addr[1:].strip())
            off = lit_at - (at + 8)
            if not -0xFFF <= off <= 0xFFF:
                raise AsmError("litteral hors de portee")
            u = 1 if off >= 0 else 0
            return c << 28 | 0x05100000 | u << 23 | load << 20 | 15 << 16 | rd << 12 | abs(off)
        mpost = re.fullmatch(r"\[\s*(\w+)\s*\]\s*,\s*(.+)", addr)
        mpre = re.fullmatch(r"\[\s*(\w+)\s*(?:,\s*(.+?))?\s*\](!?)", addr)
        if mpost:
            rn, off_tok, p, w = _reg(mpost.group(1)), mpost.group(2), 0, 0
        elif mpre:
            rn, off_tok, p, w = _reg(mpre.group(1)), mpre.group(2), 1, 1 if mpre.group(3) else 0
        else:
            raise AsmError(f"adresse illisible {addr!r}")
        if kind in ("", "b"):
            word = c << 28 | 0x04000000 | p << 24 | w << 21 | load << 20 | rn << 16 | rd << 12 | (kind == "b") << 22
            if off_tok is None:
                return word | 1 << 23
            off_tok = off_tok.strip()
            if off_tok.startswith("#"):
                v = self.value(off_tok)
                v = v - (1 << 32) if v & 0x80000000 else v
                if not -0xFFF <= v <= 0xFFF:
                    raise AsmError(f"decalage hors limites {v}")
                return word | (1 if v >= 0 else 0) << 23 | abs(v)
            neg = off_tok.startswith("-")
            parts = _split(off_tok.lstrip("-+"))
            return word | 1 << 25 | (0 if neg else 1) << 23 | self._shift(parts)
        sh = {"h": 0xB0, "sb": 0xD0, "sh": 0xF0}[kind]
        if not load and kind != "h":
            raise AsmError("strsb/strsh inexistants")
        word = c << 28 | p << 24 | w << 21 | load << 20 | rn << 16 | rd << 12 | sh
        if off_tok is None:
            return word | 1 << 23 | 1 << 22
        off_tok = off_tok.strip()
        if off_tok.startswith("#"):
            v = self.value(off_tok)
            v = v - (1 << 32) if v & 0x80000000 else v
            if not -0xFF <= v <= 0xFF:
                raise AsmError(f"decalage hors limites {v}")
            a = abs(v)
            return word | (1 if v >= 0 else 0) << 23 | 1 << 22 | (a >> 4) << 8 | (a & 0xF)
        neg = off_tok.startswith("-")
        return word | (0 if neg else 1) << 23 | _reg(off_tok.lstrip("-+"))


def _lines(text: str):
    for raw in text.splitlines():
        line = re.split(r"[@;]", raw, maxsplit=1)[0].strip()
        while line:
            mlab = re.match(r"^([A-Za-z_.][\w.]*):\s*", line)
            if mlab:
                yield ("label", mlab.group(1))
                line = line[mlab.end():]
                continue
            yield ("ins", line)
            break


def assemble(text: str, base: int, symbols: dict | None = None) -> bytes:
    """Deux passes : adresses des etiquettes (litteraux comptes), puis encodage. Rend les octets."""
    return assemble_symbols(text, base, symbols)[0]


def assemble_symbols(text: str, base: int, symbols: dict | None = None):
    """Comme `assemble`, et rend aussi la table des symboles (etiquettes -> adresses)."""
    items = list(_lines(text))

    def layout(asm):
        pc = base
        out = []
        pools = []                              # [(debut, [valeurs/expressions])]
        pending = []                            # litteraux en attente : [expr]
        for kind, val in items:
            if kind == "label":
                asm.symbols[val] = pc
                continue
            mnem, _, ops = val.partition(" ")
            mnem = mnem.lower()
            if mnem == ".word":
                for tok in _split(ops):
                    out.append((pc, "word", tok)); pc += 4
                continue
            if mnem == ".align":
                while pc % 4:
                    pc += 1
                continue
            if mnem == ".pool":
                pools.append((pc, list(pending)))
                pc += 4 * len(pending); pending.clear()
                continue
            if mnem == ".space":
                n = asm.value(ops)
                out.append((pc, "space", n)); pc += n
                continue
            if mnem == ".equ" or mnem == ".set":
                name, expr = _split(ops)
                asm.symbols[name] = asm.value(expr)
                continue
            out.append((pc, "ins", (mnem, ops)))
            if "=" in ops and mnem.startswith("ldr"):
                pending.append(ops.split("=", 1)[1].strip())
            pc += 4
        if pending:
            pools.append((pc, list(pending)))
            pc += 4 * len(pending)
        return out, pools, pc

    class Lazy(dict):                           # passe 1 : etiquettes en avant encore inconnues = 0
        def __missing__(self, key):
            return 0

    probe = Assembler(base)
    probe.symbols = Lazy(symbols or {})
    layout(probe)
    asm = Assembler(base, symbols)
    asm.symbols.update({k: v for k, v in probe.symbols.items() if k not in asm.symbols})
    out, pools, end = layout(asm)
    buf = bytearray(end - base)
    slots = [(start + 4 * i, e) for start, exprs in pools for i, e in enumerate(exprs)]
    consumed = set()
    for at, kind, payload in out:
        if kind == "word":
            struct.pack_into("<I", buf, at - base, asm.value(payload))
        elif kind == "ins":
            mnem, ops = payload
            slot = None
            if "=" in ops and mnem.startswith("ldr"):     # chaque ldr= prend le premier litteral libre qui le suit
                expr = ops.split("=", 1)[1].strip()
                slot = next(s for s, e in slots if s > at and e == expr and s not in consumed)
                consumed.add(slot)
            struct.pack_into("<I", buf, at - base, asm.encode(mnem, ops, at, lambda _v, _e, s=slot: s))
    for slot, expr in slots:
        struct.pack_into("<I", buf, slot - base, asm.value(expr))
    return bytes(buf), dict(asm.symbols)
