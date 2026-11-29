"""ROM synthetiques : la forme d'un fichier DS, sans aucune donnee de jeu.

Le logo Nintendo n'est pas reproduit : seul son champ CRC est renseigne.
"""

from __future__ import annotations

import hashlib
import struct

from osc import identify as ident
from osc.adapters import AdapterOutput
from osc.registry import PARTIALLY_SUPPORTED, Family, Profile, Registry, UNKNOWN, UNSUPPORTED

ARM9_OFFSET = 0x4000


def make_rom(code=b"IPKF", arm9=b"\x10" * 0x1000, padding=0x2000, title=b"FAKE ROM",
             used_size=None) -> bytes:
    size = ARM9_OFFSET + len(arm9) + padding
    data = bytearray(size)
    data[0x00:len(title)] = title
    data[0x0C:0x10] = code
    data[0x10:0x12] = b"01"
    struct.pack_into("<I", data, ident.ARM9_OFFSET_AT, ARM9_OFFSET)
    struct.pack_into("<I", data, ident.ARM9_SIZE_AT, len(arm9))
    struct.pack_into("<I", data, ident.USED_SIZE_AT, used_size or size)
    struct.pack_into("<H", data, ident.LOGO_CRC_AT, ident.LOGO_CRC_OK)
    data[ARM9_OFFSET:ARM9_OFFSET + len(arm9)] = arm9
    struct.pack_into("<H", data, ident.HEADER_CRC_AT, ident.crc16(bytes(data[:ident.HEADER_CRC_AT])))
    return bytes(data)


def patched_arm9(version=36) -> bytes:
    return (b"\x20" * 0x100 + ident.PAYLOAD_MAGIC + struct.pack("<I", version)
            + b"\x30" * 0x100 + ident.LABELS_MAGIC + b"\x40" * 0x100)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha1(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def make_profile(rom: bytes, output: bytes | None = None, status=PARTIALLY_SUPPORTED,
                 adapter="fake", profile_id="FAKE-1", code="IPKF",
                 allowed=()) -> Profile:
    return Profile(
        id=profile_id, status=status, family="test", game="Jeu factice",
        game_code=code, language="fr", size=len(rom), sha1=sha1(rom), sha256=sha256(rom),
        adapter=adapter, transform={"adapter": adapter, "allowed_degradations": list(allowed)},
        output_size=len(output) if output is not None else None,
        output_sha256=sha256(output) if output is not None else None,
        ui={}, demonstrated=(), limitations=("Factice.",),
        validations=({"id": "T", "result": "PASS", "environment": "test"},),
    )


FAMILIES = (
    Family("IPK", "Pokemon HeartGold", "gen4-hgss", UNKNOWN, "DOCUMENTED", "A qualifier."),
    Family("CPU", "Pokemon Platine", "gen4-pt", UNSUPPORTED, "INFERRED", "Code different."),
    Family("IRB", "Pokemon Noir", "gen5-bw", UNSUPPORTED, "INFERRED", "Non etudie."),
)


def make_registry(*profiles) -> Registry:
    return Registry(profiles, FAMILIES)


class FakeAdapter:
    """Moteur de remplacement : rend une sortie fixe, sans ndspy."""
    name = "fake"

    def __init__(self, output=b"", log=(), degradations=(), on_convert=None):
        self.output, self.log = output, tuple(log)
        self.degradations = tuple(degradations)
        self.on_convert = on_convert
        self.calls = 0

    def preflight(self, transform):
        return {"fake": "1"}

    def convert(self, data, transform):
        self.calls += 1
        if self.on_convert:
            self.on_convert()
        return AdapterOutput(self.output, self.log, self.degradations)
