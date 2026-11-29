# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Adaptateur SYNTHETIQUE de demonstration (MACRO-02). Ce n'est pas un jeu, et rien ici n'est Pokemon.

But : prouver que le coeur heberge deux adaptateurs distincts sans melanger leurs parametres. Il ne sert
qu'une fixture fabriquee par OSC (`FIXTURE`), sans aucune donnee commerciale :
- titre `OSC-SYNTH-1`, code de jeu `OSCZ` (hors de toute famille connue), editeur `00` ;
- en-tete DS minimal valide (CRC d'en-tete calcule ; le champ CRC du logo porte la valeur attendue, mais
  AUCUN logo n'est present) ; un ARM9 factice de 8 Kio ;
- une zone residente de demonstration (`zone-demo`), remplie de 0xFF.

Il n'est JAMAIS dans le catalogue par defaut : les tests l'enregistrent (`install`), puis le retirent.
Ses profils vivent dans tests/multi/profiles, marques `synthetic = true`, et `Registry.load` les refuse
hors des fixtures. Aucune compatibilite de jeu n'en decoule.
"""

from __future__ import annotations

import hashlib
import struct

from ..errors import EngineFailure, Refusal
from . import AdapterOutput
from .spec import (SYNTHETIC_TITLE_PREFIX, AdapterSpec, DisplayPolicy, InputPolicy, Marker, MemoryRegion,
                   ResidentModule, StageTrace)

NAME = "synthetic_demo"
VERSION = "1"
GAME_CODE = "OSCZ"
TITLE = b"OSC-SYNTH-1"
FIXTURE_VERSION = 1
SIZE = 0x8000
ARM9_OFFSET, ARM9_SIZE, ARM9_RAM = 0x4000, 0x2000, 0x02000000
FIXTURE_TAG = b"OSCFIX"
TAG_AT = 0x20                       # dans l'ARM9
MARKER = b"OSCSYNTD"
ZONE_AT, ZONE_SIZE = 0x1000, 0x400  # dans l'ARM9
DEMO_BLOB = (b"OSC-DEMO-RESIDENT" + bytes(range(16))).ljust(0x40, b"\x00")
TAGS = {"alpha": b"ALPHA", "beta": b"BETA"}


def crc16(data: bytes, crc: int = 0xFFFF) -> int:
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def build_fixture(version: int = FIXTURE_VERSION, code: bytes = GAME_CODE.encode(), title: bytes = TITLE,
                  revision: int = 0) -> bytes:
    """La fixture, octet par octet. Deterministe : meme appel, memes octets."""
    rom = bytearray(SIZE)
    rom[0x00:0x0C] = title.ljust(12, b"\x00")[:12]
    rom[0x0C:0x10] = code
    rom[0x10:0x12] = b"00"
    rom[0x1E] = revision
    struct.pack_into("<IIII", rom, 0x20, ARM9_OFFSET, ARM9_RAM, ARM9_RAM, ARM9_SIZE)
    struct.pack_into("<I", rom, 0x80, SIZE)
    struct.pack_into("<H", rom, 0x15C, 0xCF56)          # valeur du champ ; aucun logo n'est copie
    arm9 = bytearray(ARM9_SIZE)
    arm9[0:len(FIXTURE_TAG) + 1] = FIXTURE_TAG + bytes([version])
    arm9[ZONE_AT:ZONE_AT + ZONE_SIZE] = b"\xFF" * ZONE_SIZE
    rom[ARM9_OFFSET:ARM9_OFFSET + ARM9_SIZE] = arm9
    struct.pack_into("<H", rom, 0x15E, crc16(bytes(rom[:0x15E])))
    return bytes(rom)


def find_marker(arm9: bytes) -> int | None:
    at = arm9.find(MARKER)
    if at < 0 or at + len(MARKER) + 4 > len(arm9):
        return None
    version = struct.unpack_from("<I", arm9, at + len(MARKER))[0]
    return version if 0 < version <= 0xFF else None


def catalog() -> dict:
    return {"tag": frozenset(TAGS), "resident_demo": frozenset({"mini"})}


def residents() -> tuple:
    return (ResidentModule("demo-mini", "zone-demo", ARM9_RAM + ZONE_AT, len(DEMO_BLOB)),)


SPEC = AdapterSpec(
    name=NAME, version=VERSION, game_codes=frozenset({GAME_CODE}),
    profile_keys=frozenset({"adapter", "fixture_version"}),
    variant_keys=frozenset({"tag", "resident_demo"}),
    catalog=catalog,
    stages=("fixture_check", "tag", "resident_demo"),
    required_stages=("fixture_check", "tag"),
    display=DisplayPolicy(screens=2, shown="aucun : fixture sans jeu", mechanism="aucun (demonstration)",
                          manual="aucune"),
    inputs=InputPolicy(physical="aucune", touch="aucune"),
    base_output_name="synthetique-base",
    regions=(MemoryRegion("zone-demo", ARM9_RAM + ZONE_AT, ARM9_RAM + ZONE_AT + ZONE_SIZE, "libre"),),
    residents=residents,
    markers=(Marker("OSC-SYNTH-DEMO", find_marker),),
    mandatory_tests=("tests.multi.test_synthetic_adapter",),
    synthetic=True, experimental=True,
)


def _trace(stage: str, data: bytes) -> StageTrace:
    return StageTrace(stage, hashlib.sha256(data).hexdigest(), len(data))


class SyntheticDemoAdapter:
    name = NAME

    def preflight(self, transform: dict) -> dict:
        if transform.get("fixture_version") != FIXTURE_VERSION:
            raise Refusal("ENGINE_VERSION_MISMATCH",
                          f"Version de fixture {transform.get('fixture_version')!r} non prise en charge.",
                          field="fixture_version")
        if transform.get("tag") not in TAGS:
            raise Refusal("PROFILE_OPTION_INVALID", f"Etiquette inconnue : {transform.get('tag')!r}.")
        demo = transform.get("resident_demo")
        if demo is not None and demo not in catalog()["resident_demo"]:
            raise Refusal("PROFILE_OPTION_INVALID", f"Resident de demonstration inconnu : {demo!r}.")
        return {"adapter_version": VERSION, "fixture_version": FIXTURE_VERSION}

    def convert(self, data: bytes, transform: dict) -> AdapterOutput:
        lines = []
        if not data.startswith(TITLE) or data[0x0C:0x10] != GAME_CODE.encode() or len(data) != SIZE:
            raise Refusal("SYNTHETIC_FIXTURE_INVALID", "Cette entree n'est pas la fixture synthetique.")
        arm9 = bytearray(data[ARM9_OFFSET:ARM9_OFFSET + ARM9_SIZE])
        if bytes(arm9[:len(FIXTURE_TAG) + 1]) != FIXTURE_TAG + bytes([FIXTURE_VERSION]):
            raise Refusal("SYNTHETIC_FIXTURE_INVALID", "Version de fixture inattendue.")
        if bytes(arm9[ZONE_AT:ZONE_AT + ZONE_SIZE]) != b"\xFF" * ZONE_SIZE:
            raise Refusal("SYNTHETIC_FIXTURE_INVALID", "Zone de demonstration deja occupee.")
        stages = [_trace("fixture_check", data)]
        out = bytearray(data)
        tag = MARKER + struct.pack("<I", FIXTURE_VERSION) + TAGS[transform["tag"]]
        arm9[TAG_AT:TAG_AT + len(tag)] = tag
        out[ARM9_OFFSET:ARM9_OFFSET + ARM9_SIZE] = arm9
        lines.append(f"  Synthetique : etiquette {transform['tag']}")
        stages.append(_trace("tag", bytes(out)))
        if transform.get("resident_demo") is not None:
            module = residents()[0]
            region = SPEC.region(module.region)
            if module.start + module.size > region.end:
                raise EngineFailure("ADAPTER_FAILED", "Resident de demonstration hors de sa zone.")
            at = ZONE_AT + (module.start - region.start)
            arm9[at:at + len(DEMO_BLOB)] = DEMO_BLOB
            out[ARM9_OFFSET:ARM9_OFFSET + ARM9_SIZE] = arm9
            lines.append(f"  Synthetique : resident {module.name}, {module.size} octets a {module.start:#010x}")
            stages.append(_trace("resident_demo", bytes(out)))
        return AdapterOutput(bytes(out), tuple(lines), (), tuple(stages))


def install():
    """Enregistre l'adaptateur synthetique (tests seulement) ; rend la fonction qui le retire."""
    from . import register_spec, unregister_spec
    register_spec(SPEC, SyntheticDemoAdapter)
    return lambda: unregister_spec(NAME)
