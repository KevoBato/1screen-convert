# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Correctif « barre des attaques » (EXPERIMENTAL) : la barre Gen 4 de Platine, ajoutee a une sortie x7 EXACTE.

Le programme et ses donnees (osc.universal.gen4_hgss) sont construits a la conversion depuis la ROM elle-meme
(police n 4 des sprites du combat, noms 750, descriptions 749, ecran Resume 747, donnees a/0/1/1) : rien du jeu
n'est livre. Ils vont dans le haut de l'arene principale du SDK (zone jamais distribuee par le jeu), copies au
demarrage par une entree d'autochargement ; le haut de l'arene est abaisse d'autant. Le crochet 1ScreenHGSS
n'est pas modifie : seuls changent l'ARM9 (un mot d'OS_IrqHandler, le `bl` de la boucle principale, un litteral,
la liste d'autochargement) ; fichiers, overlays et ARM7 restent identiques (verifie a la relecture).
"""
from __future__ import annotations

import dataclasses
import hashlib

BASE_MISMATCH = "MOVE_BAR_BASE_MISMATCH"
NOT_APPLIED = "MOVE_BAR_NOT_APPLIED"
UNSUPPORTED = "MOVE_BAR_UNSUPPORTED"

GEN4_MOVE_BAR = "gen4-move-bar"
GEN4_MOVE_BAR_SS = "gen4-move-bar-ss"


class MoveBarError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclasses.dataclass(frozen=True)
class MoveBarSet:
    requires: tuple[tuple[str, str], ...]   # options de la variante de base, a l'identique
    base_sha256: str                        # la sortie de base, exacte
    result_sha256: str | None               # la sortie attendue ; None dans les essais synthetiques


X7_OPTIONS = (("ui_layer", "gba-compact-grid"), ("resource_set", "xmenu-no-band"),
              ("code_patch_set", "battle-grid-2x2"))

PATCH_SETS = {
    GEN4_MOVE_BAR: MoveBarSet(
        requires=X7_OPTIONS,
        base_sha256="a558ec7e74e691a3609db9425d276aedecc7a809e9030dde8561a8ce6418542b",
        result_sha256="8543d7315640244ddabec160b8cf968346a2fa5b12924a7ce3e09f67df5730e3",
    ),
}

# SoulSilver FR (profil experimental IPGF-ba78f6ff) : sur la sortie du profil 13faa035 (aucune option de variante)
SS_PATCH_SETS = {
    GEN4_MOVE_BAR_SS: MoveBarSet(
        requires=(),
        base_sha256="13faa035c9810b640b3cdce1b29d45b1d7eca6919c028d2f01a8bb319c036c5e",
        result_sha256="791fbc21795f1556f5c5ef6b525831e5e72031231366088d33d88b00a964a69f",
    ),
}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_options(transform: dict, chosen: MoveBarSet) -> None:
    for key, value in chosen.requires:
        if transform.get(key) != value:
            raise MoveBarError(BASE_MISMATCH, f"Barre des attaques : `{key}` doit valoir {value!r}.")


def build(data: bytes):
    """(ARM9 corrige, plan) pour une sortie x7 ; MoveBarError si un site manque ou ne correspond pas."""
    import ndspy.rom
    from ..universal import gen4_hgss as gh
    rom = ndspy.rom.NintendoDSRom(data)
    arm9 = bytes(rom.arm9)
    overlays = {i: (o.ramAddress, len(o.data) + o.bssSize) for i, o in rom.loadArm9Overlays().items()}
    try:
        sites, plan = gh.plan(data[:0x200], arm9, overlays, rom)
        return rom, gh.patch_arm9(arm9, sites, plan), plan
    except gh.BarError as exc:
        raise MoveBarError(UNSUPPORTED, f"Barre des attaques : {exc.message}.") from exc
    except (ValueError, KeyError, IndexError) as exc:
        raise MoveBarError(UNSUPPORTED, f"Barre des attaques : donnees du jeu inattendues ({type(exc).__name__}).") \
            from exc


def apply(data: bytes, chosen: MoveBarSet, check_base: bool = True) -> bytes:
    """La sortie de base, exacte, devient la sortie avec la barre. Relue avant d'etre rendue."""
    if check_base and _sha256(data) != chosen.base_sha256:
        raise MoveBarError(BASE_MISMATCH, "Barre des attaques : la sortie de base n'est pas l'attendue.")
    rom, arm9, _plan = build(data)
    rom.arm9 = arm9
    out = bytes(rom.save())
    verify(out, data, arm9, chosen)
    return out


def verify(out: bytes, base: bytes, arm9: bytes, chosen: MoveBarSet) -> None:
    """Seul l'ARM9 a change, comme prevu ; empreinte attendue si elle est connue."""
    import ndspy.rom
    a, b = ndspy.rom.NintendoDSRom(base), ndspy.rom.NintendoDSRom(out)
    same = (a.files == b.files and a.arm7 == b.arm7 and a.arm9OverlayTable == b.arm9OverlayTable
            and a.arm7OverlayTable == b.arm7OverlayTable and a.iconBanner == b.iconBanner
            and a.arm9PostData == b.arm9PostData)
    if not same or bytes(b.arm9) != arm9:
        raise MoveBarError(NOT_APPLIED, "Barre des attaques : la sortie relue n'est pas l'attendue.")
    if chosen.result_sha256 is not None and _sha256(out) != chosen.result_sha256:
        raise MoveBarError(NOT_APPLIED, "Barre des attaques : empreinte de sortie inattendue.")
