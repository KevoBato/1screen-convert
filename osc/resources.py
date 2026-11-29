# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Ressources Nitro : remplacer des membres d'un NARC sur place, dans une image de ROM.

Ce module ne connait que les formats Nitro. Quels membres changer, et sur quelles
empreintes, est une donnee de l'adaptateur : rien ici ne promet qu'un autre jeu convient.

Rien ne se deplace : chaque membre garde son debut, le NARC garde sa taille, la ROM garde
ses offsets. La table BTAF donne la nouvelle longueur du membre remplace, et l'espace
libere recoit l'octet de bourrage du NARC. Un membre qui grandirait est refuse : le loger
demanderait de reconstruire l'archive.
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from typing import Callable

NARC_HEADER = 16
NARC_SECTIONS = (b"BTAF", b"BTNF", b"GMIF")
BTAF_ENTRIES = 12
GMIF_DATA = 8
PADDING = b"\xff"
LZ10_MAGIC = 0x10
NARC_BYTE_ORDER = 0xFFFE
FILE_BYTE_ORDER = 0xFEFF
ROM_FNT_OFFSET = 0x40
ROM_FAT_OFFSET = 0x48
SCREEN_DATA = 20
SCREEN_TEXT_16 = 0
SCREEN_KEEP_PALETTE = 0xF000      # seuls les bits de palette survivent : tuile 0, sans miroir
TILES_4BPP = 3
TILE_BYTES_4BPP = 32

HASH_MISMATCH = "RESOURCE_HASH_MISMATCH"
FORMAT_INVALID = "RESOURCE_FORMAT_INVALID"
INDEX_INVALID = "RESOURCE_INDEX_INVALID"
TOO_LARGE = "RESOURCE_TOO_LARGE"
CHECK_FAILED = "RESOURCE_CHECK_FAILED"


class ResourceError(Exception):
    """Une ressource n'est pas celle attendue : rien n'est remplace."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class MemberEdit:
    index: int
    sha256: str
    rewrite: Callable[[bytes], bytes]


@dataclass(frozen=True)
class MemberCheck:
    """Un membre conserve, dont le remplacement depend."""
    index: int
    sha256: str
    check: Callable[[bytes], None]


@dataclass(frozen=True)
class ResourceSet:
    path: str
    members: int
    edits: tuple[MemberEdit, ...]
    checks: tuple[MemberCheck, ...] = ()


@dataclass(frozen=True)
class NarcLayout:
    btaf: int
    data: int
    entries: tuple[tuple[int, int], ...]


def read_layout(narc: bytes) -> NarcLayout:
    """Lit le NARC et refuse tout ce qui ne se remplace pas sans risque."""
    try:
        magic, order, _version, size, header, sections = struct.unpack_from("<4sHHIHH", narc, 0)
        if (magic, order, header, sections) != (b"NARC", NARC_BYTE_ORDER, NARC_HEADER, 3) \
                or size != len(narc):
            raise ResourceError(FORMAT_INVALID, "En-tete NARC inattendu.")
        at, marks = NARC_HEADER, {}
        for expected in NARC_SECTIONS:
            tag, length = struct.unpack_from("<4sI", narc, at)
            if tag != expected or length < GMIF_DATA:
                raise ResourceError(FORMAT_INVALID, "Sections NARC inattendues.")
            marks[tag] = at
            at += length
        if at != len(narc):
            raise ResourceError(FORMAT_INVALID, "Longueur des sections NARC incoherente.")
        btaf = marks[b"BTAF"]
        count = struct.unpack_from("<H", narc, btaf + 8)[0]
        if BTAF_ENTRIES + count * 8 > marks[b"BTNF"] - btaf:
            raise ResourceError(FORMAT_INVALID, "Table BTAF trop courte.")
        entries = tuple(struct.unpack_from("<II", narc, btaf + BTAF_ENTRIES + i * 8)
                        for i in range(count))
    except struct.error as exc:
        raise ResourceError(FORMAT_INVALID, "NARC tronque.") from exc
    data = marks[b"GMIF"] + GMIF_DATA
    previous_end = 0
    for start, end in entries:
        if start < previous_end or end < start or data + end > len(narc):
            raise ResourceError(FORMAT_INVALID, "Membres NARC incoherents.")
        previous_end = end
    return NarcLayout(btaf, data, entries)


def _decompress(member: bytes) -> bytes:
    import ndspy.lz10
    if member[:1] != bytes([LZ10_MAGIC]):
        raise ResourceError(FORMAT_INVALID, "Membre non compresse en LZ10.")
    try:
        return ndspy.lz10.decompress(member)
    except (struct.error, TypeError, ValueError, IndexError) as exc:
        raise ResourceError(FORMAT_INVALID, "Flux LZ10 illisible.") from exc


def _section(plain: bytes, file_tag: bytes, section_tag: bytes) -> int:
    try:
        order, header = struct.unpack_from("<H", plain, 4)[0], struct.unpack_from("<H", plain, 12)[0]
    except struct.error as exc:
        raise ResourceError(FORMAT_INVALID, "Fichier Nitro tronque.") from exc
    if plain[:4] != file_tag or order != FILE_BYTE_ORDER or plain[header:header + 4] != section_tag:
        raise ResourceError(FORMAT_INVALID, f"Fichier {file_tag!r} attendu.")
    return header


def _rewritten(member: bytes, change: Callable[[bytearray], None]) -> bytes:
    """Recompresse le fichier modifie : memes dimensions, memes en-tetes, flux relu."""
    import ndspy.lz10
    plain = _decompress(member)
    edited = bytearray(plain)
    change(edited)
    if len(edited) != len(plain):
        raise ResourceError(CHECK_FAILED, "La taille decompressee a change.")
    packed = ndspy.lz10.compress(bytes(edited))
    if ndspy.lz10.decompress(packed) != bytes(edited):
        raise ResourceError(CHECK_FAILED, "Le flux recompresse ne se relit pas a l'identique.")
    return packed


def clear_screen(member: bytes) -> bytes:
    """Carte NSCR : toutes les cellules passent a la tuile 0, palette conservee."""
    def change(plain: bytearray) -> None:
        at = _section(plain, b"RCSN", b"NRCS")
        try:
            width, height, mode, size = struct.unpack_from("<HHII", plain, at + 8)
        except struct.error as exc:
            raise ResourceError(FORMAT_INVALID, "Carte NSCR tronquee.") from exc
        count = width // 8 * (height // 8)
        if mode != SCREEN_TEXT_16 or size != count * 2 or at + SCREEN_DATA + size > len(plain):
            raise ResourceError(FORMAT_INVALID, "Carte NSCR inattendue.")
        cells = struct.unpack_from(f"<{count}H", plain, at + SCREEN_DATA)
        struct.pack_into(f"<{count}H", plain, at + SCREEN_DATA,
                         *(cell & SCREEN_KEEP_PALETTE for cell in cells))
    return _rewritten(member, change)


def _tile_range(plain) -> tuple[int, int, int]:
    at = _section(plain, b"RGCN", b"RAHC")
    try:
        depth = struct.unpack_from("<I", plain, at + 12)[0]
        size, offset = struct.unpack_from("<II", plain, at + 24)
    except struct.error as exc:
        raise ResourceError(FORMAT_INVALID, "Tuiles NCGR tronquees.") from exc
    start = at + 8 + offset
    if size == 0 or start + size > len(plain):      # une section peut suivre les tuiles
        raise ResourceError(FORMAT_INVALID, "Tuiles NCGR inattendues.")
    return start, size, depth


def clear_tiles(member: bytes) -> bytes:
    """Tuiles NCGR : l'index 0 est transparent, quelle que soit la palette."""
    def change(plain: bytearray) -> None:
        start, size, _depth = _tile_range(plain)
        plain[start:start + size] = bytes(size)
    return _rewritten(member, change)


def require_blank_first_tile(member: bytes) -> None:
    """Une carte a la tuile 0 n'est transparente que si cette tuile l'est."""
    plain = _decompress(member)
    start, size, depth = _tile_range(plain)
    if depth != TILES_4BPP or size < TILE_BYTES_4BPP:
        raise ResourceError(FORMAT_INVALID, "Tuiles 4 bits attendues.")
    if any(plain[start:start + TILE_BYTES_4BPP]):
        raise ResourceError(CHECK_FAILED, "La tuile 0 n'est pas transparente.")


def _member(narc: bytes, layout: NarcLayout, index: int, expected: str) -> bytes:
    if not 0 <= index < len(layout.entries):
        raise ResourceError(INDEX_INVALID, f"Membre {index} absent du NARC.")
    start, end = layout.entries[index]
    member = narc[layout.data + start:layout.data + end]
    if hashlib.sha256(member).hexdigest() != expected:
        raise ResourceError(HASH_MISMATCH, f"Membre {index} : empreinte inattendue.")
    return member


def _masked(narc: bytes, layout: NarcLayout, slots) -> bytes:
    """Le NARC sans les emplacements remplaces ni leur fin en BTAF : il ne doit pas bouger."""
    copy = bytearray(narc)
    for index, start, end in slots:
        copy[layout.data + start:layout.data + end] = bytes(end - start)
        struct.pack_into("<I", copy, layout.btaf + BTAF_ENTRIES + index * 8 + 4, 0)
    return bytes(copy)


def rewrite_members(narc: bytes, resource_set: ResourceSet) -> tuple[bytes, tuple]:
    """Rend le NARC modifie et, par membre, (index, ancienne longueur, nouvelle longueur)."""
    layout = read_layout(narc)
    if len(layout.entries) != resource_set.members:
        raise ResourceError(FORMAT_INVALID, f"{len(layout.entries)} membres, "
                                            f"{resource_set.members} attendus.")
    indexes = [edit.index for edit in resource_set.edits]
    if len(set(indexes)) != len(indexes) or not indexes:
        raise ResourceError(INDEX_INVALID, "Liste de membres invalide.")
    for needed in resource_set.checks:
        needed.check(_member(narc, layout, needed.index, needed.sha256))
    out, changes, slots = bytearray(narc), [], []
    for edit in resource_set.edits:
        old = _member(narc, layout, edit.index, edit.sha256)
        new = edit.rewrite(old)
        if len(new) > len(old):
            raise ResourceError(TOO_LARGE, f"Membre {edit.index} : {len(new)} octets, "
                                           f"{len(old)} disponibles.")
        start, end = layout.entries[edit.index]
        out[layout.data + start:layout.data + end] = new + PADDING * (len(old) - len(new))
        struct.pack_into("<I", out, layout.btaf + BTAF_ENTRIES + edit.index * 8 + 4,
                         start + len(new))
        changes.append((edit.index, len(old), len(new)))
        slots.append((edit.index, start, end))
    result = bytes(out)
    after = read_layout(result)
    moved = any(a[0] != b[0] for a, b in zip(layout.entries, after.entries))
    if moved or len(result) != len(narc) or _masked(result, after, slots) != _masked(narc, layout, slots):
        raise ResourceError(CHECK_FAILED, "Le remplacement a touche autre chose que ses membres.")
    return result, tuple(changes)


def file_range(rom: bytes, path: str) -> tuple[int, int]:
    """Debut et fin d'un fichier dans l'image, sans decoder le reste de la ROM."""
    import ndspy.fnt
    try:
        fnt_offset, fnt_size = struct.unpack_from("<II", rom, ROM_FNT_OFFSET)
        fat_offset, fat_size = struct.unpack_from("<II", rom, ROM_FAT_OFFSET)
        file_id = ndspy.fnt.load(rom[fnt_offset:fnt_offset + fnt_size]).idOf(path)
        if file_id is None or (file_id + 1) * 8 > fat_size:
            raise ResourceError(FORMAT_INVALID, f"Fichier absent de la ROM : {path}.")
        start, end = struct.unpack_from("<II", rom, fat_offset + file_id * 8)
    except (struct.error, ValueError, IndexError, TypeError) as exc:
        raise ResourceError(FORMAT_INVALID, "Table de fichiers illisible.") from exc
    if not 0 <= start <= end <= len(rom):
        raise ResourceError(FORMAT_INVALID, f"Fichier hors de la ROM : {path}.")
    return start, end


def apply(rom: bytes, resource_set: ResourceSet) -> tuple[bytes, tuple]:
    """Rend l'image modifiee. Hors du NARC, pas un octet ne change."""
    start, end = file_range(rom, resource_set.path)
    narc, changes = rewrite_members(bytes(rom[start:end]), resource_set)
    return bytes(rom[:start]) + narc + bytes(rom[end:]), changes
