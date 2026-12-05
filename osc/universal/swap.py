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
* bascule automatique (familles connues, `AUTO_FAMILIES`) : le programme lit aussi la table des overlays charges
  du jeu (retrouvee par signature) et montre l'ecran du bas en haut tant qu'un overlay « ecran du bas utile »
  est charge (Platine : saisie et menus du combat) ; echange affiche = automatique XOR L+R.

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
STUB_MAX = 0x400                           # programme de bascule automatique : au plus 1 Ko en haut de l'ITCM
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


def cond(word: int, name: str) -> int:
    """Meme instruction, executee seulement si la condition `name` est vraie."""
    return (word & 0x0FFFFFFF) | COND[name] << 28


def mov(rd, imm): return 0xE3A00000 | rd << 12 | arm_imm(imm)
def tst(rn, imm): return 0xE3100000 | rn << 16 | arm_imm(imm)
def subs(rd, rn, imm): return 0xE2500000 | rn << 16 | rd << 12 | arm_imm(imm)
def ldr_post(rd, rn, step): return 0xE4900000 | rn << 16 | rd << 12 | step      # ldr rd, [rn], #step
def push_r4(): return 0xE92D0010                                                # stmdb sp!, {r4}
def pop_r4(): return 0xE8BD0010                                                 # ldmia sp!, {r4}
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


# ---------------------------------------------------------------------------------- bascule automatique
@dataclasses.dataclass(frozen=True)
class Auto:
    """Bascule automatique : l'ecran du bas vient en haut tant qu'un des overlays `ids` est charge.

    `table` : adresse de la table des overlays charges du jeu (`entries` paires {id, actif} de 2 mots) ; ou, si
    `ptr` : la table est a l'adresse lue en `[[ptr] + ptr_off]` (structure allouee par le jeu, Noire/Blanche).
    `need_b` : en plus, au moins un de ces bits de DISPCNT du moteur du bas doit etre actif (0 = sans condition).
    `menu_ids` : overlays qui basculent sans condition sur DISPCNT (menus hors combat).
    `flip` : overlays dont le choix d'ecran est inverse dans la ROM (sites POWCNT1 de 1ScreenHGSS, `onescreen.sites`) :
    le jeu y met lui-meme l'ecran interactif en haut.
    `a9_patches` : retouches de l'ARM9 (signature unique, decalage dans la signature, nouveaux octets).
    `wide_d` : menu de commandes D elargi de HGSS, transparent (`wide_d.WideD`, Noire / Blanche), ou None."""
    family: str
    table: int
    entries: int
    ids: tuple
    ptr: int = 0
    ptr_off: int = 0
    need_b: int = 0
    menu_ids: tuple = ()
    flip: tuple = ()
    a9_patches: tuple = ()
    wide_d: object = None


@dataclasses.dataclass(frozen=True)
class AutoFamily:
    name: str
    signature: bytes                       # code suivi du ou des litteraux qui menent a la table
    regions: int
    slots: int
    ids: tuple                             # overlays qui autorisent la bascule
    kind: str = "table"                    # "table" : litteraux = regions ; "ptr" : litteral = pointeur global
    ptr_off: int = 0
    need_b: int = 0
    menu_ids: tuple = ()
    flip: tuple = ()
    a9_patches: tuple = ()


# Platine (CPU*, toutes langues) : verifie en jeu (sessions PT-EXP-3) : combat, saisie des commandes = 14, sac et
# equipe du combat = 13 ; animations et messages = 12 (rien a faire). Equipe, resume, sac hors combat : deja en haut.
# Hors combat, les ecrans choisissent la place du moteur A par un octet du systeme (+5 de la structure globale) qu'
# applique une fonction commune de l'ARM9 (ldr r0,=sys ; ldr r2,=POWCNT1 ; ldrb r0,[r0,#5] ; cmp r0,#0 ; bne CLR ;
# SET... ; CLR...). 1 = moteur A (l'interface) en bas : clavier des noms (ARM9, aucun overlay propre, releve PT-T8-3)
# et une vingtaine d'autres ecrans. Le saut vers CLR est neutralise : l'interface vient en haut, comme l'inversion
# des sites de 1ScreenHGSS ; les ecrans a 0 (terrain, combat, menus) ne changent pas.
_PT_SCREEN = bytes.fromhex("0748084a4079002804d11188d00a08431080704711880448084010807047")
_GEN4_TABLE = bytes.fromhex("002803d0012803d0022803d0024870470248704702487047")
AUTO_FAMILIES = {
    "CPU": AutoFamily("Platinum", _GEN4_TABLE, 3, 8, (13, 14), a9_patches=((_PT_SCREEN, 8, bytes.fromhex("c046")),)),
}
# Diamant / Perle (ADA*, APA*) : meme gestionnaire d'overlays que Platine (signature et table de 3 x 8 paires
# identiques, releve DP-SONDE-1 sur les dumps US Rev 5) et meme fonction commune d'ecran (_PT_SCREEN, un seul
# exemplaire : clavier des noms en haut, verifie en jeu DP-EXP-1). Combat (code compare a Platine) : 11 = moteur
# (Platine 16) ; 8 = affichage du combat (Platine 12, saisie des commandes comprise : Platine l'a separee en 14) ;
# 9 = sac et equipe du combat (Platine 13). L'overlay 8 reste charge pendant les animations (DP-EXP-1, melonDS 1.1,
# Diamant US) : l'ecran du bas n'est utile que si son calque BG0 est actif (DISPCNT B 0x11510 au menu, 0x11410
# pendant l'animation, releve dans les etats sauvegardes), d'ou need_b = 0x100 comme Noire / Blanche.
_DP = AutoFamily("Diamond/Pearl", _GEN4_TABLE, 3, 8, (8, 9), need_b=0x100,
                 a9_patches=((_PT_SCREEN, 8, bytes.fromhex("c046")),))
AUTO_FAMILIES.update({"ADA": _DP, "APA": _DP})
# Noire / Blanche (IRB*, IRA*) : gestionnaire GFL (gfl_overlay.c), structure allouee : +0 tailles (16, 4, 4), +4/+8/+C
# regions contigues de paires {id, actif} ; le litteral apres `ldr r0,=g ; ldr r0,[r0] ; ldr r0,[r0,#0xC] ; bx lr`
# est l'adresse du pointeur global. Combat = 93 (moteur) / 94 ; l'ecran du bas est utile (saisie, attaques, sac,
# equipe) quand son calque BG0 est actif ; pendant les animations il n'affiche que BG2/BG3 (fond Poke Ball).
# Verifie en jeu sur Noire FR (NR-EXP-1..3, NR-SONDE-1) ; Blanche : meme code, non essayee.
# Hors combat : sac 70 et equipe 91 mettent eux-memes leur liste (moteur A) en bas (un site CLR chacun) : inverses
# dans la ROM, comme Noire 2.
_BW = AutoFamily("Black/White", bytes.fromhex("08009fe5000090e50c0090e51eff2fe1"), 3, 8, (93, 94), "ptr", 4, 0x100,
                 flip=(70, 91))
AUTO_FAMILIES.update({"IRB": _BW, "IRA": _BW})
# Noire 2 / Blanche 2 (IRE*, IRD*) : meme gestionnaire GFL, accesseurs compiles en Thumb (`cmp r0,#0/1/2 ; beq` puis
# trois `ldr r0,=g ; ldr r0,[r0] ; ldr r0,[r0,#4/8/0xC] ; bx lr`, litteral juste apres) ; g = 0x021418A0 en Noire 2 FR.
# Regions de 20, 4 et 4 paires contigues (releve N2-AUTO-1), soit 28 paires lues d'un bloc depuis la region 0.
# Combat = 167 (serveur) / 168 (vue et saisie, ecran du bas). Hors combat (releve N2-MENUS-1) : sac 142 et equipe 165
# mettent eux-memes le moteur A (leur liste) en bas (un site CLR chacun) : ces sites sont inverses dans la ROM, ce qui
# evite l'angle mort du suivi (le jeu reecrit la valeur que nous venons d'ecrire). Le resume (207) montre deja ses
# pages (memo, stats, capacites) en haut : rien a faire (et une bascule par le programme y est inoperante : la
# fonction commune de l'ARM9 qui fixe l'ecran recree l'angle mort, essai N2-MENUS-4). Menu X (bas, pas d'overlay
# propre : 65 reste charge apres fermeture) : L+R. Verifie en jeu : N2-MENUS-3.
_B2W2 = AutoFamily("Black 2/White 2", bytes.fromhex(
    "002803d0012805d0022807d00548006840687047034800688068704701480068c0687047"), 1, 28, (167, 168), "ptr", 4, 0x100,
    flip=(142, 165))
AUTO_FAMILIES.update({"IRE": _B2W2, "IRD": _B2W2})
STATE_AUTO = (0x300, 0, 1, 0)              # touches precedentes, bascule manuelle, dernier bit ecrit (1 = aucun), bit du jeu


def _a9_patches(fam: AutoFamily, arm9: bytes) -> tuple:
    """Retouches de la famille dont la signature est unique dans cet ARM9 : ((decalage, octets), ...) ; une
    signature absente ou ambigue (romhack, autre version) est ignoree, le reste de la conversion ne change pas."""
    out = []
    for sig, off, new in fam.a9_patches:
        if arm9.count(sig) == 1:
            out.append((arm9.find(sig) + off, new))
    return tuple(out)


def find_auto(code: str, arm9: bytes, base: int):
    """Auto pour ce jeu, ou None (famille inconnue, signature absente ou ambigue, table non contigue)."""
    fam = AUTO_FAMILIES.get(code[:3])
    if fam is None or arm9.count(fam.signature) != 1:
        return None
    at = arm9.find(fam.signature) + len(fam.signature)
    if fam.kind == "ptr":
        ptr = struct.unpack_from("<I", arm9, at)[0]
        if not base <= ptr < 0x02400000 or ptr % 4:
            return None
        return Auto(fam.name, 0, fam.regions * fam.slots, fam.ids, ptr, fam.ptr_off, fam.need_b, fam.menu_ids,
                    fam.flip, _a9_patches(fam, arm9))
    pointers = struct.unpack_from(f"<{fam.regions}I", arm9, at)
    step = fam.slots * 8
    if any(p != pointers[0] + step * i for i, p in enumerate(pointers)) or not base <= pointers[0] < 0x02400000:
        return None
    return Auto(fam.name, pointers[0], fam.regions * fam.slots, fam.ids, need_b=fam.need_b, menu_ids=fam.menu_ids,
                flip=fam.flip, a9_patches=_a9_patches(fam, arm9))


def build_auto_stub(irq_addr: int, auto: Auto, base: int = STUB_ADDR) -> bytes:
    """Programme ARM « bascule automatique XOR bascule manuelle ».

    A chaque interruption : L+R (front d'appui) inverse la bascule manuelle ; la table des overlays charges dit si
    l'ecran du bas est l'ecran utile ; l'echange voulu = manuel XOR auto. Le bit 15 de POWCNT1 voulu par le JEU
    est suivi (toute valeur differente de la derniere que nous avons ecrite vient du jeu) et l'ecran affiche
    vaut toujours `bit du jeu XOR echange voulu`. Avec `auto.wide_d` : programme du menu D elargi (`wide_d.build`)."""
    if auto.wide_d:
        blob = _wide_program(irq_addr, auto, base)
        if len(blob) > ITCM_END - base:
            raise AssertionError("programme trop long")
        return blob
    code: list = []
    labels: dict = {}
    fix: list = []

    def emit(word): code.append(word)

    def emit_b(label, c="al"):
        fix.append((len(code), label, c)); code.append(None)

    def emit_lit(rd, label):
        fix.append((len(code), label, ("lit", rd))); code.append(None)

    emit(mov(IP, 0x04000000))
    emit(add(3, IP, 0x100))
    emit(ldrh(0, 3, 0x30))                 # KEYINPUT
    emit(and_(0, 0, 0x300))
    emit_lit(1, "p_state")
    emit(ldr(2, 1, 0)); emit(str_(0, 1, 0))
    emit(cmp_imm(0, 0)); emit_b("manual_done", "ne")
    emit(cmp_imm(2, 0))                    # front d'appui : inverse la bascule manuelle
    emit(cond(ldr(2, 1, 4), "ne")); emit(cond(eor(2, 2, 1), "ne")); emit(cond(str_(2, 1, 4), "ne"))
    labels["manual_done"] = len(code)
    emit(ldr(2, 1, 4))                     # r2 = echange voulu (manuel)
    emit(push_r4())
    emit_lit(3, "p_table")
    if auto.ptr:                           # table allouee par le jeu : [[ptr] + ptr_off], rien tant qu'elle est nulle
        emit(ldr(3, 3, 0)); emit(cmp_imm(3, 0)); emit_b("found", "eq")
        emit(ldr(3, 3, auto.ptr_off)); emit(cmp_imm(3, 0)); emit_b("found", "eq")
    emit(mov(4, auto.entries))
    labels["loop"] = len(code)
    emit(ldr(IP, 3, 4)); emit(ldr_post(0, 3, 8))
    emit(cmp_imm(IP, 0)); emit_b("next", "eq")
    if auto.menu_ids:                      # menus : bascule sans condition sur l'affichage du bas
        emit(cmp_imm(0, auto.menu_ids[0]))
        for ovid in auto.menu_ids[1:]:
            emit(cond(cmp_imm(0, ovid), "ne"))
        emit_b("menu_hit", "eq")
    emit(cmp_imm(0, auto.ids[0]))
    for ovid in auto.ids[1:]:
        emit(cond(cmp_imm(0, ovid), "ne"))
    if auto.need_b:
        emit_b("hit", "eq")
    else:
        emit(cond(eor(2, 2, 1), "eq")); emit_b("found", "eq")
    labels["next"] = len(code)
    emit(subs(4, 4, 1)); emit_b("loop", "ne")
    if auto.need_b or auto.menu_ids:
        emit_b("found")
    if auto.menu_ids:
        labels["menu_hit"] = len(code)
        emit(eor(2, 2, 1))
        if auto.need_b:
            emit_b("found")
    if auto.need_b:                        # overlay present : il faut aussi l'ecran du bas en mode « saisie »
        labels["hit"] = len(code)
        emit(mov(IP, 0x04000000)); emit(add(IP, IP, 0x1000)); emit(ldr(IP, IP, 0))
        emit(tst(IP, auto.need_b)); emit(cond(eor(2, 2, 1), "ne"))
    labels["found"] = len(code)
    emit(mov(IP, 0x04000000)); emit(add(3, IP, 0x300))
    emit(ldrh(0, 3, 4)); emit(and_(IP, 0, 0x8000))
    emit(ldr(4, 1, 8)); emit(cmp_reg(IP, 4)); emit(cond(str_(IP, 1, 12), "ne"))   # le jeu a ecrit : son choix
    emit(ldr(4, 1, 12)); emit(cmp_imm(2, 0)); emit(cond(eor(4, 4, 0x8000), "ne"))
    emit(str_(4, 1, 8)); emit(cmp_reg(IP, 4))
    emit(cond(eor(0, 0, 0x8000), "ne")); emit(cond(strh(0, 3, 4), "ne"))
    emit(pop_r4())
    emit(IRQ_FIRST)
    emit_b("ret")
    labels["p_state"] = len(code); code.append(None)
    labels["p_table"] = len(code); code.append(auto.ptr or auto.table)
    labels["state"] = len(code)
    code.extend(STATE_AUTO)
    code[labels["p_state"]] = base + 4 * labels["state"]
    for index, label, kind in fix:
        at = base + 4 * index
        if isinstance(kind, tuple):
            code[index] = ldr_pc(kind[1], at, base + 4 * labels[label])
        elif label == "ret":
            code[index] = branch(at, irq_addr + 4)
        else:
            code[index] = branch(at, base + 4 * labels[label], kind)
    blob = struct.pack(f"<{len(code)}I", *code)
    if len(blob) > ITCM_END - base:
        raise AssertionError("programme trop long")
    return blob


def stub_base(layout_or_auto) -> int:
    """Adresse du programme : les 256 derniers octets de l'ITCM, ou plus bas par pas de 256 si la bascule
    automatique (listes d'overlays plus longues) ne tient pas ; au plus STUB_MAX octets."""
    auto = getattr(layout_or_auto, "auto", layout_or_auto)
    if not auto:
        return STUB_ADDR
    if auto.wide_d:
        size = len(_wide_program(0x01FF8000, auto, ITCM_START))
    else:
        size = len(build_auto_stub(0x01FF8000, auto, ITCM_END - STUB_MAX))
    return ITCM_END - max(STUB_SPACE, -(-size // 0x100) * 0x100)


def is_gen4(spec) -> bool:
    return getattr(spec, "kind", "") == "gen4"


def _wide_program(irq_addr: int, auto, base: int) -> bytes:
    """Programme d'interface : menu D (Gen 5, wide_d) ou barre Gen 4 (gen4_wide)."""
    if is_gen4(auto.wide_d):
        from . import gen4_wide
        return gen4_wide.build(irq_addr, auto, auto.wide_d, base)[0]
    from . import wide_d as wd
    return wd.build(irq_addr, auto, auto.wide_d, base)[0]


def stub_for(layout) -> bytes:
    if not layout.auto:
        return build_stub(layout.irq_addr)
    return build_auto_stub(layout.irq_addr, layout.auto, stub_base(layout))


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
    auto: object = None                    # Auto, ou None : L+R seul
    trailer: bytes = b""                   # pied « nitrocode » de 12 o laisse dans l'ARM9 par un outil de romhack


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
    trailer = arm9[ale - base:]
    # pied du SDK (0xDEC00621, decalage des parametres, 0) recopie dans l'ARM9 par un outil de romhack (Black 2
    # Redux : decalage perime, ARM9 non compresse) ou 12 octets nuls a sa place (Moon Black 2, rc.5) : conserve tel
    # quel a la fin ; toute autre donnee : refus
    if trailer and not (len(trailer) == 12 and (trailer[:4] == NITROCODE[:4] and trailer[8:] == bytes(4)
                                                or trailer == bytes(12))):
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
    if struct.unpack_from("<I", arm9, irq_off)[0] != IRQ_FIRST:
        raise Unsupported("IRQ_HANDLER_NOT_FOUND", "premiere instruction inattendue")
    auto = find_auto(code, arm9, base)
    start = stub_base(auto)

    def free(at):
        return (all(not (ram < ITCM_END and ram + size + bss > at) for ram, size, bss, _ in entries)
                and all(not (ram < ITCM_END and ram + size > at) for ram, size in overlays.values()))
    if auto and start != STUB_ADDR and not free(start):
        auto, start = None, STUB_ADDR                              # programme long sans place : L+R seul
    for ram, size, bss, _ in entries:
        if ram < ITCM_END and ram + size + bss > start:
            raise Unsupported("ITCM_TOP_USED", "le haut de l'ITCM est deja charge par le jeu")
    for ovid, (ram, size) in overlays.items():
        if ram < ITCM_END and ram + size > start:
            raise Unsupported("ITCM_TOP_USED", f"l'overlay {ovid} occupe le haut de l'ITCM")
    return Layout(code, title, base, mp, esz, entries, irq_off, irq_addr, header[0x12] != 0, auto, trailer)


def patch_arm9(arm9: bytes, layout: Layout) -> bytes:
    """ARM9 decompresse -> ARM9 avec la couche universelle (toujours stocke decompresse)."""
    a9 = bytearray(arm9[:len(arm9) - len(layout.trailer)])
    for off, new in (layout.auto.a9_patches if layout.auto else ()):
        a9[off:off + len(new)] = new
    stub = stub_for(layout)
    at = stub_base(layout)
    if layout.auto and layout.auto.wide_d and not is_gen4(layout.auto.wide_d):  # touches -> remappage de la croix
        from . import wide_d as wd
        hook = wd.build(layout.irq_addr, layout.auto, layout.auto.wide_d, at)[1]
        site = layout.auto.wide_d.key_site
        a9[site:site + 4] = wd.hook_word(layout.auto.wide_d, layout.base + site, hook)
    if layout.auto and is_gen4(layout.auto.wide_d) and layout.auto.wide_d.key_site >= 0:   # croix 2 x 2 (Platine)
        from . import gen4_wide
        spec = layout.auto.wide_d
        hook = gen4_wide.build(layout.irq_addr, layout.auto, spec, at)[1]["key_hook"]
        a9[spec.key_site:spec.key_site + 4] = gen4_wide.hook_word(layout.base + spec.key_site, hook)
    struct.pack_into("<I", a9, layout.irq_offset, branch(layout.irq_addr, at))
    al, ale = struct.unpack_from("<2I", a9, layout.modparams)
    insert_at = al - layout.base
    a9[insert_at:insert_at] = stub
    # SDK TWL : 3e champ a 0 (avec l'adresse de chargement, Noire reste sur un ecran blanc, essai NOIRE-SWAP-1)
    entry = (struct.pack("<4I", at, len(stub), 0, 0) if layout.entry_size == 16
             else struct.pack("<3I", at, len(stub), 0))
    a9 += entry
    struct.pack_into("<2I", a9, layout.modparams, al + len(stub), ale + len(stub) + len(entry))
    struct.pack_into("<I", a9, layout.modparams + 0x14, 0)          # compressed_static_end : decompresse
    return bytes(a9) + layout.trailer                              # pied remis a la fin (son decalage ne change pas)


def _sites():
    import sys
    from .. import vendor
    root = str(vendor.VENDOR_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    from onescreen import sites
    return sites


def flip_overlays(rom, ids) -> tuple:
    """Inverse les sites POWCNT1 des overlays `ids` (stockes ensuite decompresses) ; rend les overlays modifies.
    Un overlay sans site reconnu est laisse tel quel."""
    import ndspy.code
    sites = _sites()
    overlays = rom.loadArm9Overlays()
    done = []
    for ovid in ids:
        ov = overlays.get(ovid)
        if ov is None:
            continue
        buf = bytearray(ov.data)
        found = sites.find([(f"ov{ovid:03d}", ov.ramAddress, bytes(buf))])
        if not found:
            continue
        sites.apply(buf, found)
        ov.data = bytes(buf)
        ov.compressed = False
        rom.files[ov.fileID] = ov.save(compress=False)
        done.append(ovid)
    if done:
        rom.arm9OverlayTable = ndspy.code.saveOverlayTable(overlays)
    return tuple(done)


def _details_place(rom, spec):
    """Etat 2 de la barre des attaques : (bloc details, adresse, tampon) a la fin de l'overlay hote, ou None si
    la variante n'en a pas, si la ROM n'a pas les donnees attendues ou si la place n'est pas libre en combat."""
    from . import attack_bar, details
    v = spec.variant
    if v.host < 0 or not v.moves or not v.texts:
        return None
    try:
        blob = details.build(rom, v.texts)
    except Exception:                                              # textes, police ou donnees absents
        return None
    ovs = rom.loadArm9Overlays()
    host = ovs.get(v.host)
    if host is None:
        return None
    base = (host.ramAddress + len(host.data) + host.bssSize + 3) & ~3
    scratch = (base + len(blob) + 31) & ~31
    top = scratch + attack_bar.PANEL_SLOTS * 32
    for i in v.battle:
        o = ovs.get(i)
        if i != v.host and o is not None and o.ramAddress < top and o.ramAddress + len(o.data) + o.bssSize > base:
            return None
    return blob, base, scratch


def _actor_global(rom, spec, auto) -> int:
    """Adresse de la variable du module de combat : pointeur de la table d'overlays (trouve par signature) plus
    l'ecart de la variante ; gardee seulement si le code du jeu l'emploie (litteral present dans l'ARM9 ou les
    overlays). 0 sinon : pas de details ni de couleurs des types (la barre reste)."""
    import ndspy.codeCompression
    if not spec.variant.moves or not getattr(auto, "ptr", 0):
        return 0
    g = auto.ptr + spec.variant.moves[0]
    lit = struct.pack("<I", g)
    blobs = [bytes(ndspy.codeCompression.decompress(rom.arm9))] + [bytes(o.data) for o in rom.loadArm9Overlays().values()]
    return g if any(lit in b for b in blobs) else 0


def _extend_host(rom, spec, blob):
    """Ajoute le bloc details a la fin de l'overlay hote (son bss devient des zeros explicites) ; le tampon du
    panneau devient le nouveau bss (mis a zero au chargement)."""
    import ndspy.code
    from . import attack_bar
    ovs = rom.loadArm9Overlays()
    o = ovs[spec.variant.host]
    pad = spec.details - (o.ramAddress + len(o.data))
    o.data = bytes(o.data) + bytes(pad) + blob
    o.data += bytes(spec.scratch - (o.ramAddress + len(o.data)))
    o.bssSize = attack_bar.PANEL_SLOTS * 32
    o.compressed = False
    rom.files[o.fileID] = o.save(compress=False)
    rom.arm9OverlayTable = ndspy.code.saveOverlayTable(ovs)


def _attach_wide_d(arm9, layout, overlays, log, rom=None):
    """Menu D elargi (Noire / Blanche) si tout est reconnu et si le programme tient dans l'ITCM libre ; avec la
    ROM, Etat 2 de la barre des attaques (details, touche L) si sa variante le permet."""
    from . import wide_d as wd
    spec = wd.prepare(arm9, layout.base, layout.auto.family)
    if spec is None:
        log("menu D elargi : non reconnu, echange plein ecran")
        return
    from . import labels
    spec = dataclasses.replace(spec, lang=labels.lang_of(layout.code))
    used = [(ram, size + bss) for ram, size, bss, _ in layout.autoload] + list(overlays.values())
    placed = _details_place(rom, spec) if rom is not None else None
    actor = _actor_global(rom, spec, layout.auto) if placed else 0
    if placed and not actor:
        log("barre des attaques : variable du combat non confirmee, details (L) et couleurs des types desactives")
        placed = None
    specs = ([dataclasses.replace(spec, details=placed[1], scratch=placed[2], actor_global=actor)] if placed else []) + [spec]
    for s in specs:
        candidate = dataclasses.replace(layout.auto, wide_d=s)
        start = stub_base(candidate)
        if not any(ram < ITCM_END and ram + size > start for ram, size in used):
            break
    else:
        log("menu D elargi : ITCM occupee, echange plein ecran")
        return
    layout.auto = candidate
    log(f"menu D elargi : calque BG2 transparent, lecture des touches a {layout.base + spec.key_site:#010x}, "
        f"libelles {spec.lang}")
    if s.details:
        log(f"barre des attaques, details (L) : {len(placed[0])} o a {s.details:#010x} (fin de l'overlay "
            f"{s.variant.host}), tampon {s.scratch:#010x}")


GEN4_BAR = __import__("os").environ.get("OSC_GEN4_BAR", "1") != "0"   # labo : barre Gen 4 (Platine), 0 = echange


def _attach_gen4(layout, overlays, log, rom):
    """Barre Gen 4 (Platine) si la ROM fournit police, noms et types, si les donnees tiennent apres l'overlay 14 et
    si le programme tient dans l'ITCM libre ; sinon l'echange plein ecran reste."""
    from . import gen4_wide, labels
    if not GEN4_BAR:
        log("barre Gen 4 : desactivee (OSC_GEN4_BAR=0), echange plein ecran")
        return
    spec = gen4_wide.prepare(rom, layout.auto)
    if spec is None:
        log("barre Gen 4 : donnees de la ROM non reconnues ou place insuffisante, echange plein ecran")
        return
    candidate = dataclasses.replace(layout.auto, wide_d=spec)
    start = stub_base(candidate)
    used = [(ram, size + bss) for ram, size, bss, _ in layout.autoload] + list(overlays.values())
    if any(ram < ITCM_END and ram + size > start for ram, size in used):
        log("barre Gen 4 : ITCM occupee, echange plein ecran")
        return
    layout.auto = candidate
    lay = gen4_wide.layout_of(spec)
    log(f"barre Gen 4 : programme {ITCM_END - start} o a {start:#010x}, donnees {len(spec.blob)} o a "
        f"{spec.data:#010x} (fin de l'overlay {spec.host}, jusqu'a {lay.end:#010x}), libelles "
        f"{labels.lang_of(layout.code)}")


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
    if layout.auto and layout.auto.family in ("Black/White", "Black 2/White 2"):
        _attach_wide_d(arm9, layout, overlays, log, rom)
    elif layout.auto and layout.auto.family == "Platinum":
        _attach_gen4(layout, overlays, log, rom)
    log(f"{layout.code} {layout.title} : gestionnaire {layout.irq_addr:#010x}, couche a {stub_base(layout):#010x}")
    if layout.auto:
        log(f"bascule automatique {layout.auto.family} : "
            + (f"pointeur {layout.auto.ptr:#010x}" if layout.auto.ptr else f"table {layout.auto.table:#010x}")
            + f", overlays {layout.auto.ids}" + (f", menus {layout.auto.menu_ids}" if layout.auto.menu_ids else ""))
        for off, new in layout.auto.a9_patches:
            log(f"ARM9 retouche a {layout.base + off:#010x} : {new.hex()} (interface du moteur A en haut)")
    rom.arm9 = patch_arm9(arm9, layout)
    if layout.auto and is_gen4(layout.auto.wide_d):
        from . import gen4_wide
        gen4_wide.extend_host(rom, layout.auto.wide_d)
    elif layout.auto and layout.auto.wide_d:
        from . import wide_d as wd
        wd.patch_prompts(rom, layout.auto.wide_d, log)
        if layout.auto.wide_d.details:
            from . import details
            _extend_host(rom, layout.auto.wide_d, details.build(rom, layout.auto.wide_d.variant.texts))
    if layout.auto and layout.auto.flip:
        flipped = flip_overlays(rom, layout.auto.flip)
        log(f"ecran interactif en haut (sites inverses) : overlays {flipped}")
    out = bytearray(rom.save())
    if layout.twl:                                                 # zone DSi retiree par la reecriture : mode DS
        out[0x12] = 0
        struct.pack_into("<H", out, 0x15E, _crc16(bytes(out[:0x15E])))
    return bytes(out), layout
