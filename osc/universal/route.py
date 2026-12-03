# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Voie generique : ce qui est propose a une ROM DS qui n'a PAS de profil exact.

Par ordre de preference :

1. `1screenhgss-generic` : HeartGold / SoulSilver de toute langue, et les romhacks qui en gardent le code
   (la transformation 1ScreenHGSS retrouve ce qu'elle modifie par la forme des instructions) ;
2. `lr-swap` : couche universelle (osc.universal.swap) pour toute ROM du SDK Nintendo.

Toutes ces sorties sont EXPERIMENTALES : aucune empreinte de reference n'existe pour une ROM inconnue. A la place
de cette empreinte, la conversion est faite deux fois et les deux resultats doivent etre identiques, puis la
sortie est relue et analysee (en-tete, code de jeu, couche bien presente).
"""

from __future__ import annotations

import dataclasses
import hashlib
import struct

from . import swap

GENERIC_HGSS = "1screenhgss-generic"
UNIVERSAL_SWAP = "lr-swap"
NAMES = (GENERIC_HGSS, UNIVERSAL_SWAP)
OFFERED_FOR = ("GAME_UNKNOWN", "GAME_UNSUPPORTED", "ROM_UNKNOWN", "PROFILE_MISMATCH")
HGSS_CODES = ("IPK", "IPG")                 # HeartGold, SoulSilver : toutes langues
MAX_CAPACITY = 512 * 1024 * 1024


@dataclasses.dataclass(frozen=True)
class Plan:
    name: str
    label: str
    demonstrated: tuple
    limitations: tuple


PLANS = {
    GENERIC_HGSS: Plan(
        GENERIC_HGSS, "One-screen conversion (1ScreenHGSS)",
        ("Same transformation as 1ScreenHGSS 0.3: menus, battles and prompts on the top screen, L+R swaps",),
        ("Experimental: this exact file was never tested",
         "Romhacks that rewrote the menu or battle code may not convert, or may misbehave",
         "No GBA-style menus (those are verified on the French HeartGold only)")),
    UNIVERSAL_SWAP: Plan(
        UNIVERSAL_SWAP, "L+R screen swap (any DS game)",
        ("Press L and R together to show the other screen on top; press again to come back",
         "Platinum (any language): in battle, a bar on the top screen shows the commands and moves (hold L for "
         "details); bag and party come to the top by themselves; L+R still swaps",
         "Black and White, Black 2 and White 2 (any language): battle menu and move bar on the top screen (hold L "
         "for details); bag, party, X menu and save screen come to the top; L+R still swaps",),
        ("Experimental: this exact file was never tested",
         "Checked on French Platinum (wild battles), Black and Black 2 only (White, White 2: same code, untried)",
         "Triple and rotation battles, and Platinum trainer or double battles: not tested",
         "Other games, or battle data not confirmed: plain L+R swap only",
         "Outside battle, when the game needs the bottom screen, press L+R",
         "Touch-only screens still need a touch screen",
         "DSi-enhanced games are produced for DS mode")),
}


def is_hgss_family(header: bytes) -> bool:
    return header[12:15].decode("ascii", "replace") in HGSS_CODES or header[:10] in (b"POKEMON HG", b"POKEMON SS")


def _hgss_patch(data: bytes) -> bytes:
    from ..adapters import hgss_1screen
    from ..errors import EngineFailure, describe_exception
    _onescreen, rom, _labels, _themes = hgss_1screen._load()
    lines: list = []
    try:
        return bytes(rom.patch(data, log=lines.append, auto_battle=True))
    except (Exception, SystemExit) as exc:  # SystemExit n'est pas une Exception : l'amont signale ses refus ainsi
        detail = describe_exception(exc)
        raise EngineFailure("GENERIC_HGSS_FAILED", f"1ScreenHGSS n'a pas pu convertir ce fichier ({detail}).",
                            log=lines, detail=detail) from exc


def plans_for(data: bytes) -> tuple:
    """Sorties generiques possibles pour ces octets ; jamais d'exception."""
    out = []
    if len(data) < 0x200:
        return ()
    if is_hgss_family(data[:0x200]):
        out.append(PLANS[GENERIC_HGSS])
    if already_swapped(data):
        return tuple(out)
    try:
        import ndspy.codeCompression
        import ndspy.rom
        rom = ndspy.rom.NintendoDSRom(data)
        arm9 = bytes(ndspy.codeCompression.decompress(rom.arm9))
        overlays = {i: (o.ramAddress, len(o.data) + o.bssSize) for i, o in rom.loadArm9Overlays().items()}
        swap.analyse(data[:0x200], arm9, overlays)
        out.append(PLANS[UNIVERSAL_SWAP])
    except Exception:
        pass
    return tuple(out)


def convert(data: bytes, name: str) -> bytes:
    if name == GENERIC_HGSS:
        return _hgss_patch(data)
    if name == UNIVERSAL_SWAP:
        return swap.apply(data)[0]
    raise ValueError(name)


def header_crc_ok(data: bytes) -> bool:
    return struct.unpack_from("<H", data, 0x15E)[0] == swap._crc16(data[:0x15E])


def layer_present(data: bytes, name: str) -> bool:
    """La sortie porte-t-elle la couche demandee ? Relecture independante de la conversion."""
    if name == GENERIC_HGSS:
        from ..identify import describe
        return describe(data).patch_marker is not None
    if name == UNIVERSAL_SWAP:
        import ndspy.codeCompression
        import ndspy.rom
        arm9 = bytes(ndspy.codeCompression.decompress(ndspy.rom.NintendoDSRom(data).arm9))
        hit = arm9.find(swap.IRQ_SIGNATURE[4:])
        if hit < 4 or arm9.find(swap.IRQ_SIGNATURE) >= 0:
            return False
        branch = struct.unpack_from("<I", arm9, hit - 4)[0]
        return branch >> 24 == 0xEA and swap.build_stub(0)[:16] in arm9
    return False


def already_swapped(data: bytes) -> bool:
    """Une sortie lr-swap ne recoit pas la couche une seconde fois."""
    try:
        return layer_present(data, UNIVERSAL_SWAP)
    except Exception:
        return False


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
