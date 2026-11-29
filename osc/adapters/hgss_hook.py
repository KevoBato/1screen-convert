# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Correctifs de la CHARGE UTILE du hook 1ScreenHGSS (avant injection), sur empreinte exacte.

`battle-cursor-shown` (AN-04, laboratoire osc-macro07-soulsilver/an04-root-cause et an04-fix) :
au premier tour d'un combat, le jeu ouvre le menu avec son curseur INACTIF (`BattleInput.menuCursor.enabled == 0`)
et la premiere touche ne fait que l'activer. Le hook amont dessine pourtant la bande de selection d'apres
menuY/menuX, sans lire `enabled` : ATTAQUE parait choisi et le premier appui parait perdu. Le correctif montre
sur l'ecran du haut ce que montre l'ecran tactile d'origine : pas de bande tant que le jeu n'a pas de curseur.

40 octets, rien d'autre :
  1. le seul BL vers `OneScreen_BandRect` (0x01FF8C12, dans `OneScreen_BattleMenu`) vise une routine ;
  2. la routine (36 octets a 0x01FFF84C : les derniers de la zone des etiquettes, a zero apres leur remplissage)
     rend sans bande si `OneScreen_BattleInput()` existe et que son octet `enabled` (+0x6DC) vaut 0 ; sinon elle
     appelle `OneScreen_BandRect` avec les memes arguments. Hors combat `OneScreen_BattleInput()` rend 0 : amont.
La regle du jeu n'est pas modifiee ; aucun appui n'est ajoute ni retire. L'amont n'est pas modifie sur disque :
la charge utile corrigee n'existe que le temps d'une conversion (`applied`).
"""
from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import struct

from .hgss_code import CodePatchError

HASH_MISMATCH = "HOOK_HASH_MISMATCH"
CONTENT_MISMATCH = "HOOK_CONTENT_MISMATCH"
LABELS_OVERLAP = "HOOK_LABELS_OVERLAP"
NOT_APPLIED = "HOOK_NOT_APPLIED"


class HookPatchError(CodePatchError):
    """Une empreinte ou un octet n'est pas celui attendu : rien n'est produit."""


@dataclasses.dataclass(frozen=True)
class HookPatchSet:
    payload_sha256: str
    payload_version: int
    load_addr: int
    labels_addr: int
    site: int
    site_target: int
    routine_addr: int
    routine: bytes


def thumb_bl(site: int, target: int) -> bytes:
    off = (target & ~1) - (site + 4)
    if not -(1 << 22) <= off < (1 << 22):
        raise HookPatchError(CONTENT_MISMATCH, f"BL hors de portee {site:#x} -> {target:#x}.")
    return struct.pack("<HH", 0xF000 | ((off >> 12) & 0x7FF), 0xF800 | ((off >> 1) & 0x7FF))


def bl_target(code: bytes, site: int, base: int):
    hi, lo = struct.unpack_from("<HH", code, site - base)
    if hi & 0xF800 != 0xF000 or lo & 0xF800 != 0xF800:
        return None
    off = ((hi & 0x7FF) << 12) | ((lo & 0x7FF) << 1)
    if off & 0x400000:
        off -= 0x800000
    return site + 4 + off


_BATTLE_INPUT = 0x01FF8A04         # OneScreen_BattleInput  (charge utile v36)
_BAND_RECT = 0x01FF8C74            # OneScreen_BandRect
_ROUTINE = 0x01FFF84C
_ENABLED_OFF = 0x6DC               # BattleInput.menuCursor.enabled


def _battle_cursor_routine() -> bytes:
    r = _ROUTINE
    h = lambda *ws: b"".join(struct.pack("<H", w) for w in ws)  # noqa: E731
    code = (h(0xB513)                                   # +00 push {r0, r1, r4, lr}
            + thumb_bl(r + 0x02, _BATTLE_INPUT)         # +02 bl OneScreen_BattleInput
            + h(0x2800,                                 # +06 cmp r0, #0
                0xD003,                                 # +08 beq +12 : pas de combat, bande comme l'amont
                0x4905,                                 # +0A ldr r1, =0x6DC
                0x5C40,                                 # +0C ldrb r0, [r0, r1]  @ menuCursor.enabled
                0x2800,                                 # +0E cmp r0, #0
                0xD003,                                 # +10 beq +1A : curseur inactif, pas de bande
                0xBC03)                                 # +12 pop {r0, r1}
            + thumb_bl(r + 0x14, _BAND_RECT)            # +14 bl OneScreen_BandRect
            + h(0xBD10,                                 # +18 pop {r4, pc}
                0xB002,                                 # +1A add sp, #8
                0xBD10,                                 # +1C pop {r4, pc}
                0x46C0)                                 # +1E nop (alignement)
            + struct.pack("<I", _ENABLED_OFF))          # +20 .word 0x6DC
    assert len(code) == 0x24
    return code


BATTLE_CURSOR = "battle-cursor-shown"
PATCH_SETS = {
    BATTLE_CURSOR: HookPatchSet(
        payload_sha256="6eda569b1f091694d9a55ad1bbfdaccdcb677f954917ac5fbb30faf248b88cae",
        payload_version=36,
        load_addr=0x01FF8620,
        labels_addr=0x01FFA6F0,
        site=0x01FF8C12,
        site_target=_BAND_RECT,
        routine_addr=_ROUTINE,
        routine=_battle_cursor_routine(),
    ),
}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _edits(chosen: HookPatchSet):
    """(adresse, apres, avant) ; avant = zeros pour la routine."""
    return ((chosen.site, thumb_bl(chosen.site, chosen.routine_addr), thumb_bl(chosen.site, chosen.site_target)),
            (chosen.routine_addr, chosen.routine, bytes(len(chosen.routine))))


def _apply(code: bytearray, chosen: HookPatchSet) -> None:
    for addr, after, before in _edits(chosen):
        off = addr - chosen.load_addr
        if bytes(code[off:off + len(after)]) != before:
            raise HookPatchError(CONTENT_MISMATCH, f"Charge utile : contenu inattendu a {addr:#x}.")
        code[off:off + len(after)] = after


def patched_payload(payload: bytes, chosen: HookPatchSet) -> bytes:
    if _sha256(payload) != chosen.payload_sha256:
        raise HookPatchError(HASH_MISMATCH, "Charge utile : empreinte inattendue.")
    out = bytearray(payload)
    _apply(out, chosen)
    return bytes(out)


def check_label_room(blob_len: int, chosen: HookPatchSet) -> None:
    if chosen.labels_addr + blob_len > chosen.routine_addr:
        raise HookPatchError(LABELS_OVERLAP, f"Etiquettes de {blob_len} octets : elles atteindraient la routine.")


def verify(out: bytes, chosen: HookPatchSet) -> None:
    """Relit la ROM produite : la copie du hook dans l'ARM9 (stocke non compresse par l'amont) porte le correctif."""
    try:
        arm9_off, arm9_size = struct.unpack_from("<I", out, 0x20)[0], struct.unpack_from("<I", out, 0x2C)[0]
    except struct.error as exc:
        raise HookPatchError(NOT_APPLIED, "Sortie illisible.") from exc
    arm9 = out[arm9_off:arm9_off + arm9_size]
    routine = arm9.find(chosen.routine)
    if routine < 0 or arm9.find(chosen.routine, routine + 1) >= 0:
        raise HookPatchError(NOT_APPLIED, "Routine du correctif absente (ou en double) dans la sortie.")
    start = routine - (chosen.routine_addr - chosen.load_addr)
    site = start + chosen.site - chosen.load_addr
    if start < 0 or arm9[site:site + 4] != thumb_bl(chosen.site, chosen.routine_addr):
        raise HookPatchError(NOT_APPLIED, "Site du correctif absent de la sortie.")


@contextlib.contextmanager
def applied(rom, chosen: HookPatchSet):
    """Le correctif, le temps d'une conversion : l'amont retrouve toujours son etat."""
    upstream_payload, upstream_fill = rom.load_payload, rom.inject.fill_labels

    def load_payload():
        payload, meta = upstream_payload()
        if meta.get("payload_version") != chosen.payload_version:
            raise HookPatchError(HASH_MISMATCH, "Charge utile : version inattendue.")
        return patched_payload(payload, chosen), meta

    def fill_labels(payload, blob_addr, load_addr, blob):
        if blob_addr != chosen.labels_addr or load_addr != chosen.load_addr:
            raise HookPatchError(CONTENT_MISMATCH, "Zone des etiquettes inattendue.")
        check_label_room(len(blob), chosen)
        return upstream_fill(payload, blob_addr, load_addr, blob)

    rom.load_payload, rom.inject.fill_labels = load_payload, fill_labels
    try:
        yield
    finally:
        rom.load_payload, rom.inject.fill_labels = upstream_payload, upstream_fill
