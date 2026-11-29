# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Module A : decrire une ROM a partir de ses octets, sans jamais l'ecrire.

Les faits sont separes de la decision : ce module constate, le registre decide.
Il ne connait aucun jeu : les signatures d'une sortie deja convertie viennent des adaptateurs declares
(`osc.adapters.markers()`), par exemple celle de 1ScreenHGSS, declaree par `adapters.hgss_spec`.
"""

from __future__ import annotations

import hashlib
import pathlib
import re
import struct
from dataclasses import asdict, dataclass, field

from .errors import Refusal

HEADER_BYTES = 0x200
MAX_ROM_BYTES = 512 * 1024 * 1024        # plus grande carte DS

TITLE = slice(0x00, 0x0C)
GAME_CODE = slice(0x0C, 0x10)
MAKER = slice(0x10, 0x12)
UNIT_CODE_AT = 0x12
ROM_VERSION_AT = 0x1E
ARM9_OFFSET_AT = 0x20
ARM9_SIZE_AT = 0x2C
USED_SIZE_AT = 0x80
LOGO_CRC_AT = 0x15C
HEADER_CRC_AT = 0x15E
LOGO_CRC_OK = 0xCF56

# MODULE_PARAMS du SDK : `compressed_static_end` nul signale un ARM9 decompresse.
NITROCODE = struct.pack("<I", 0xDEC00621)
COMPRESSED_END_FROM_MAGIC = -8
MODULE_PARAMS_WINDOW = 0x4000

REGIONS = {
    "D": ("Allemagne", "de"), "E": ("Etats-Unis", "en"), "F": ("France", "fr"),
    "I": ("Italie", "it"), "J": ("Japon", "ja"), "K": ("Coree", "ko"),
    "O": ("International", "en"), "P": ("Europe", "multi"), "S": ("Espagne", "es"),
}


@dataclass(frozen=True)
class RomIdentity:
    size: int
    sha1: str
    sha256: str
    title: str
    game_code: str
    maker: str
    unit_code: int
    rom_version: int
    region: str
    language: str
    used_size: int
    header_crc_ok: bool
    logo_crc_ok: bool
    patch_marker: str | None
    payload_version: int | None
    arm9_uncompressed: bool
    problems: tuple[str, ...] = field(default=())

    def as_dict(self) -> dict:
        return asdict(self)


def crc16(data: bytes, crc: int = 0xFFFF) -> int:
    """CRC-16/MODBUS, celui de l'en-tete DS."""
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def _ascii(raw: bytes) -> str:
    return raw.rstrip(b"\0 ").decode("ascii", "replace")


def _arm9(data: bytes) -> bytes:
    offset, size = (struct.unpack_from("<I", data, at)[0]
                    for at in (ARM9_OFFSET_AT, ARM9_SIZE_AT))
    if offset < HEADER_BYTES or offset + size > len(data):
        return b""
    return data[offset:offset + size]


_COMPAT = ("PAYLOAD_MAGIC", "LABELS_MAGIC", "MAX_PAYLOAD_VERSION")


def __getattr__(name):
    """Noms historiques de ce module : ils appartiennent desormais a l'adaptateur HeartGold."""
    if name in _COMPAT:
        from .adapters import hgss_spec
        return getattr(hgss_spec, name)
    raise AttributeError(name)


def _find_marker(arm9: bytes, markers=None) -> tuple[str | None, int | None]:
    """Premier marqueur d'adaptateur present dans l'ARM9 : (nom, version), ou (None, None)."""
    if markers is None:
        from .adapters import markers as declared
        markers = declared()
    for marker in markers:
        version = marker.detect(arm9) if arm9 else None
        if version is not None:
            return marker.name, version
    return None, None


def _is_uncompressed(arm9: bytes) -> bool:
    at = arm9.find(NITROCODE, 0, MODULE_PARAMS_WINDOW)
    if at + COMPRESSED_END_FROM_MAGIC < 0:
        return False
    return struct.unpack_from("<I", arm9, at + COMPRESSED_END_FROM_MAGIC)[0] == 0


def describe(data: bytes, markers=None) -> RomIdentity:
    """Identite d'une image ROM deja en memoire. `markers` : ceux des adaptateurs declares par defaut."""
    if len(data) < HEADER_BYTES:
        raise Refusal("NOT_A_ROM", f"Fichier trop court ({len(data)} octets) "
                      "pour contenir un en-tete Nintendo DS.")

    raw_code = data[GAME_CODE]
    game_code = raw_code.decode("ascii", "replace")
    logo_crc, header_crc = struct.unpack_from("<HH", data, LOGO_CRC_AT)
    logo_ok = logo_crc == LOGO_CRC_OK
    header_ok = crc16(data[:HEADER_CRC_AT]) == header_crc
    used_size = struct.unpack_from("<I", data, USED_SIZE_AT)[0]

    problems = []
    if not re.fullmatch(rb"[0-9A-Z]{4}", raw_code):
        problems.append("code de jeu illisible")
    if not logo_ok:
        problems.append("CRC du logo invalide")
    if not header_ok:
        problems.append("CRC de l'en-tete invalide")
    if used_size == 0:
        problems.append("taille utile absente de l'en-tete")
    elif used_size > len(data):
        problems.append(f"ROM tronquee : {len(data)} octets sur {used_size}")

    arm9 = _arm9(data)
    if not arm9:
        problems.append("ARM9 hors du fichier")
    marker, version = _find_marker(arm9, markers)
    region, language = REGIONS.get(game_code[3:], ("inconnue", "inconnue"))

    return RomIdentity(
        size=len(data),
        sha1=hashlib.sha1(data).hexdigest(),
        sha256=hashlib.sha256(data).hexdigest(),
        title=_ascii(data[TITLE]),
        game_code=game_code,
        maker=_ascii(data[MAKER]),
        unit_code=data[UNIT_CODE_AT],
        rom_version=data[ROM_VERSION_AT],
        region=region,
        language=language,
        used_size=used_size,
        header_crc_ok=header_ok,
        logo_crc_ok=logo_ok,
        patch_marker=marker,
        payload_version=version,
        arm9_uncompressed=_is_uncompressed(arm9),
        problems=tuple(problems),
    )


def read_rom(path: pathlib.Path) -> bytes:
    """Lecture seule, avec un refus clair pour tout ce qui n'est pas un fichier."""
    if not path.exists():
        raise Refusal("INPUT_NOT_FOUND", f"Fichier introuvable : {path.name}")
    if not path.is_file():
        raise Refusal("INPUT_NOT_A_FILE", f"Ce chemin n'est pas un fichier : {path.name}")
    try:
        size = path.stat().st_size
        if size > MAX_ROM_BYTES:
            raise Refusal("NOT_A_ROM", f"Fichier de {size} octets, plus grand "
                          "qu'une carte Nintendo DS.")
        return path.read_bytes()
    except OSError as exc:
        raise Refusal("INPUT_UNREADABLE", f"Lecture impossible de {path.name} : "
                      f"{exc.strerror or type(exc).__name__}.") from exc


def identify(path: pathlib.Path) -> RomIdentity:
    return describe(read_rom(path))
