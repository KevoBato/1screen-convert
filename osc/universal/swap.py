# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Couche universelle : L+R echange les deux ecrans, pour toute ROM DS construite avec le SDK Nintendo (Nitro ou TWL).

Principe (aucune donnee propre a un jeu) :

* le gestionnaire d'interruptions du SDK, `OS_IrqHandler`, a la meme forme dans tous les jeux du SDK ; il est
  retrouve par sa signature (`stmdb sp!,{lr} ; mov ip,#0x4000000 ; add ip,ip,#0x210 ; ldr r1,[ip,#-8]`) ;
* sa premiere instruction devient un saut vers un petit programme ARM place tout en haut de l'ITCM
  (`STUB_ADDR`), charge par une entree d'autochargement ajoutee a la liste du module ;
* a chaque interruption, ce programme lit KEYINPUT ; a l'appui simultane de L et R, il inverse le bit 15 de
  POWCNT1 (quel moteur graphique va sur quel ecran) ; si le jeu reecrit POWCNT1 pendant que l'echange est
  actif, il le reapplique ; puis il execute l'instruction remplacee et rend la main au gestionnaire.

L'image du jeu n'est modifiee qu'en trois endroits : un mot du gestionnaire, la liste d'autochargement (une
entree et l'image du programme) et `compressed_static_end` (ARM9 stocke decompresse). Une ROM DSi-enhanced est
produite en mode DS seulement (zone DSi retiree, unitcode 0).
"""

from __future__ import annotations

import dataclasses
import struct

NITROCODE = struct.pack("<II", 0xDEC00621, 0x2106C0DE)
IRQ_SIGNATURE = bytes.fromhex("00402DE901C3A0E321CE8CE208101CE5")
IRQ_FIRST = 0xE92D4000                     # stmdb sp!, {lr}
ITCM_START, ITCM_END = 0x01FF8000, 0x02000000
STUB_ADDR = 0x01FFFF00                     # 256 derniers octets de l'ITCM
STUB_SPACE = ITCM_END - STUB_ADDR
TWL_SDK = 0x05000000                       # SDK TWL : entrees d'autochargement de 16 octets


class Unsupported(Exception):
    """La ROM ne peut pas recevoir la couche universelle ; `code` dit pourquoi."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


# --------------------------------------------------------------------------------------- assembleur ARM minimal
def arm_imm(value: int) -> int:
    """Encode une valeur immediate ARM (8 bits tournes) ; ValueError si impossible."""
    for rot in range(16):
        v = ((value << (2 * rot)) | (value >> (32 - 2 * rot))) & 0xFFFFFFFF if rot else value
        if v < 0x100:
            return (rot << 8) | v
    raise ValueError(f"immediat non encodable : {value:#x}")


COND = {"al": 0xE, "eq": 0x0, "ne": 0x1}


def mov(rd, imm): return 0xE3A00000 | rd << 12 | arm_imm(imm)
def add(rd, rn, imm): return 0xE2800000 | rn << 16 | rd << 12 | arm_imm(imm)
def and_(rd, rn, imm): return 0xE2000000 | rn << 16 | rd << 12 | arm_imm(imm)
def eor(rd, rn, imm): return 0xE2200000 | rn << 16 | rd << 12 | arm_imm(imm)
def cmp_imm(rn, imm): return 0xE3500000 | rn << 16 | arm_imm(imm)
def cmp_reg(rn, rm): return 0xE1500000 | rn << 16 | rm
def ldr(rd, rn, off=0): return 0xE5900000 | rn << 16 | rd << 12 | off
def str_(rd, rn, off=0): return 0xE5800000 | rn << 16 | rd << 12 | off
def ldrh(rd, rn, off=0): return 0xE1D000B0 | rn << 16 | rd << 12 | (off >> 4) << 8 | (off & 0xF)
def strh(rd, rn, off=0): return 0xE1C000B0 | rn << 16 | rd << 12 | (off >> 4) << 8 | (off & 0xF)


def branch(at: int, target: int, cond: str = "al") -> int:
    delta = target - (at + 8)
    if delta % 4 or not -(1 << 25) <= delta < (1 << 25):
        raise ValueError(f"saut impossible {at:#x} -> {target:#x}")
    return COND[cond] << 28 | 0xA << 24 | ((delta >> 2) & 0xFFFFFF)


def ldr_pc(rd: int, at: int, target: int) -> int:
    off = target - (at + 8)
    if not 0 <= off < 0x1000:
        raise ValueError("litteral hors de portee")
    return 0xE59F0000 | rd << 12 | off


IP = 12
STATE_WORDS = (0x300, 0, 0)                # touches precedentes (L,R relachees), echange actif, dernier bit ecrit


def build_stub(irq_addr: int, base: int = STUB_ADDR) -> bytes:
    """Programme ARM de la couche universelle, a charger a `base`, qui rend la main a `irq_addr + 4`."""
    code: list = []
    labels: dict = {}
    fix: list = []

    def emit(word): code.append(word)

    def emit_b(label, cond="al"):
        fix.append((len(code), label, cond)); code.append(None)

    emit(mov(IP, 0x04000000))
    emit(add(3, IP, 0x100))
    emit(ldrh(0, 3, 0x30))                 # KEYINPUT
    emit(and_(0, 0, 0x300))                # R (bit 8), L (bit 9) ; 0 = appuye
    fix.append((len(code), "pool", "ldr1")); code.append(None)
    emit(ldr(2, 1, 0))
    emit(str_(0, 1, 0))
    emit(add(3, IP, 0x300))                # POWCNT1 = 0x04000304
    emit(cmp_imm(0, 0)); emit_b("check", "ne")
    emit(cmp_imm(2, 0)); emit_b("check", "eq")
    emit(ldr(2, 1, 4)); emit(eor(2, 2, 1)); emit(str_(2, 1, 4))
    emit(ldrh(0, 3, 4)); emit(eor(0, 0, 0x8000)); emit(strh(0, 3, 4))
    emit(and_(0, 0, 0x8000)); emit(str_(0, 1, 8))
    emit_b("done")
    labels["check"] = len(code)
    emit(ldr(2, 1, 4)); emit(cmp_imm(2, 0)); emit_b("done", "eq")
    emit(ldrh(0, 3, 4)); emit(and_(2, 0, 0x8000)); emit(ldr(IP, 1, 8)); emit(cmp_reg(2, IP)); emit_b("done", "eq")
    emit(eor(0, 0, 0x8000)); emit(strh(0, 3, 4)); emit(and_(0, 0, 0x8000)); emit(str_(0, 1, 8))
    labels["done"] = len(code)
    emit(IRQ_FIRST)
    fix.append((len(code), "ret", "al")); code.append(None)
    labels["pool"] = len(code)
    code.append(None)                      # adresse de l'etat
    labels["state"] = len(code)
    code.extend(STATE_WORDS)
    for index, label, kind in fix:
        at = base + 4 * index
        if kind == "ldr1":
            code[index] = ldr_pc(1, at, base + 4 * labels["pool"])
        elif label == "ret":
            code[index] = branch(at, irq_addr + 4)
        else:
            code[index] = branch(at, base + 4 * labels[label], kind)
    code[labels["pool"]] = base + 4 * labels["state"]
    blob = struct.pack(f"<{len(code)}I", *code)
    if len(blob) > STUB_SPACE:
        raise AssertionError("programme trop long")
    return blob


# ------------------------------------------------------------------------------------------------ analyse
@dataclasses.dataclass
class Layout:
    code: str
    title: str
    base: int                              # adresse de chargement de l'ARM9
    modparams: int                         # decalage dans l'ARM9 decompresse
    entry_size: int
    autoload: list                         # (ram, taille, bss, decalage de l'image)
    irq_offset: int
    irq_addr: int
    twl: bool


def _crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def analyse(header: bytes, arm9: bytes, overlays: dict) -> Layout:
    code = header[12:16].decode("ascii", "replace")
    title = header[:12].rstrip(b"\0").decode("ascii", "replace")
    base = struct.unpack_from("<I", header, 0x28)[0]
    hit = arm9.find(NITROCODE)
    if hit < 0x1C:
        raise Unsupported("NO_SDK_MODULE", "parametres de module du SDK introuvables (jeu hors SDK Nintendo ?)")
    mp = hit - 0x1C
    al, ale, ast, bss0, bss1, cse, sdk = struct.unpack_from("<7I", arm9, mp)
    esz = 16 if sdk >= TWL_SDK and (ale - al) % 16 == 0 else 12
    if (ale - al) % esz or not base <= al <= ale <= base + len(arm9):
        raise Unsupported("AUTOLOAD_UNREADABLE", "liste d'autochargement illisible")
    if ale - base != len(arm9):
        raise Unsupported("AUTOLOAD_NOT_LAST", "des donnees suivent la liste d'autochargement")
    entries, off = [], ast - base
    for i in range((ale - al) // esz):
        words = struct.unpack_from("<4I" if esz == 16 else "<3I", arm9, al - base + esz * i)
        ram, size = words[0], words[1]
        bss = words[3] if esz == 16 else words[2]
        entries.append((ram, size, bss, off))
        off += size
    if off != al - base:
        raise Unsupported("AUTOLOAD_UNREADABLE", "images d'autochargement incoherentes")
    hits = []
    i = arm9.find(IRQ_SIGNATURE)
    while i >= 0:
        hits.append(i)
        i = arm9.find(IRQ_SIGNATURE, i + 4)
    if len(hits) != 1:
        raise Unsupported("IRQ_HANDLER_NOT_FOUND", f"gestionnaire d'interruptions du SDK : {len(hits)} candidat(s)")
    irq_off = hits[0]
    irq_addr = None
    for ram, size, bss, img in entries:
        if img <= irq_off < img + size:
            irq_addr = ram + irq_off - img
    if irq_addr is None:
        irq_addr = base + irq_off if irq_off < ast - base else None
    if irq_addr is None:
        raise Unsupported("IRQ_HANDLER_NOT_FOUND", "gestionnaire hors d'une zone chargee")
    for ram, size, bss, _ in entries:
        if ram < ITCM_END and ram + size + bss > STUB_ADDR:
            raise Unsupported("ITCM_TOP_USED", "le haut de l'ITCM est deja charge par le jeu")
    for ovid, (ram, size) in overlays.items():
        if ram < ITCM_END and ram + size > STUB_ADDR:
            raise Unsupported("ITCM_TOP_USED", f"l'overlay {ovid} occupe le haut de l'ITCM")
    if struct.unpack_from("<I", arm9, irq_off)[0] != IRQ_FIRST:
        raise Unsupported("IRQ_HANDLER_NOT_FOUND", "premiere instruction inattendue")
    return Layout(code, title, base, mp, esz, entries, irq_off, irq_addr, header[0x12] != 0)


def patch_arm9(arm9: bytes, layout: Layout) -> bytes:
    """ARM9 decompresse -> ARM9 avec la couche universelle (toujours stocke decompresse)."""
    a9 = bytearray(arm9)
    stub = build_stub(layout.irq_addr)
    struct.pack_into("<I", a9, layout.irq_offset, branch(layout.irq_addr, STUB_ADDR))
    al, ale = struct.unpack_from("<2I", a9, layout.modparams)
    insert_at = al - layout.base
    a9[insert_at:insert_at] = stub
    # SDK TWL : 3e champ a 0 (avec l'adresse de chargement, Noire reste sur un ecran blanc, essai NOIRE-SWAP-1)
    entry = (struct.pack("<4I", STUB_ADDR, len(stub), 0, 0) if layout.entry_size == 16
             else struct.pack("<3I", STUB_ADDR, len(stub), 0))
    a9 += entry
    struct.pack_into("<2I", a9, layout.modparams, al + len(stub), ale + len(stub) + len(entry))
    struct.pack_into("<I", a9, layout.modparams + 0x14, 0)          # compressed_static_end : decompresse
    return bytes(a9)


def apply(rom_bytes: bytes, log=lambda *_: None) -> tuple:
    """ROM complete -> (ROM avec la couche universelle, Layout). Unsupported si la ROM ne s'y prete pas."""
    import ndspy.codeCompression
    import ndspy.rom

    if len(rom_bytes) < 0x200:
        raise Unsupported("NOT_A_DS_ROM", "fichier trop court")
    try:
        rom = ndspy.rom.NintendoDSRom(rom_bytes)
        arm9 = bytes(ndspy.codeCompression.decompress(rom.arm9))
        overlays = {i: (o.ramAddress, len(o.data) + o.bssSize) for i, o in rom.loadArm9Overlays().items()}
    except Unsupported:
        raise
    except Exception as exc:                                       # ROM illisible : refus, jamais une exception brute
        raise Unsupported("NOT_A_DS_ROM", f"ROM illisible ({type(exc).__name__})") from exc
    layout = analyse(rom_bytes[:0x200], arm9, overlays)
    log(f"{layout.code} {layout.title} : gestionnaire {layout.irq_addr:#010x}, couche a {STUB_ADDR:#010x}")
    rom.arm9 = patch_arm9(arm9, layout)
    out = bytearray(rom.save())
    if layout.twl:                                                 # zone DSi retiree par la reecriture : mode DS
        out[0x12] = 0
        struct.pack_into("<H", out, 0x15E, _crc16(bytes(out[:0x15E])))
    return bytes(out), layout
