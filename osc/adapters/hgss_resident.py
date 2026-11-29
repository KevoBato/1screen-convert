# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Correctifs residents propres a HeartGold FR : un bloc de code OSC en ITCM, apres la charge utile amont.

Le hook 1ScreenHGSS n'est pas modifie : son amont l'interdit (third_party/1screenhgss/PROVENANCE.md).
Le bloc, deja assemble, est ajoute APRES une sortie de variante dont l'empreinte est exacte :
insere juste apres la charge utile, dans la meme entree d'autochargement, la liste d'autochargement
deplacee d'autant, et le `bl` de la boucle principale redirige vers le bloc, qui appelle lui-meme
`OneScreen_Frame` intact. C'est la procedure qui a produit la ROM du POC qualifie sur A0.

Tout est epingle : un octet inattendu et rien n'est produit.
"""

from __future__ import annotations

import dataclasses
import hashlib
import pathlib
import struct

BASE_MISMATCH = "RESIDENT_BASE_MISMATCH"
BLOB_MISMATCH = "RESIDENT_BLOB_MISMATCH"
HOOK_MISMATCH = "RESIDENT_HOOK_MISMATCH"
LAYOUT_UNEXPECTED = "RESIDENT_LAYOUT_UNEXPECTED"
SITE_UNEXPECTED = "RESIDENT_SITE_UNEXPECTED"
ITCM_OVERFLOW = "RESIDENT_ITCM_OVERFLOW"
NOT_APPLIED = "RESIDENT_NOT_APPLIED"

RESIDENT_ROOT = pathlib.Path(__file__).resolve().parent.parent / "resident"

ARM9_RAM = 0x02000000
AUTOLOAD_LIST = 0xBA0                  # MODULE_PARAMS : autoload_list, puis autoload_list_end
AUTOLOAD_LIST_END = 0xBA4
COMPRESSED_STATIC_END = 0xBB4
PAYLOAD_MAGIC = b"1SGS"
ENTRY = struct.Struct("<III")          # {adresse, taille, bss}


class ResidentPatchError(Exception):
    """Un octet n'est pas celui attendu : rien n'est produit."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclasses.dataclass(frozen=True)
class ResidentPatchSet:
    folder: str
    blob: str
    blob_size: int
    blob_sha256: str
    signature: bytes
    signature_version: int
    signature_offset: int           # debut des variables : le code et ses litteraux sont avant
    calls: tuple[tuple[int, int], ...]  # chaque `bl` du bloc : (adresse, cible)
    requires: tuple[tuple[str, str], ...]   # options de la variante de base, a l'identique
    base_sha256: str                # la sortie de la variante de base, exacte
    result_sha256: str | None       # la sortie attendue ; None dans les essais synthetiques
    hook_sha256: str
    payload_version: int
    payload_addr: int
    payload_size: int
    load_addr: int
    itcm_end: int
    main_loop_site: int
    bl_before: bytes
    bl_after: bytes
    exported: tuple[tuple[str, int], ...]   # symboles du hook, verifies dans hook.json
    config_symbol: str
    config_field: str
    config_addr: int
    pinned: tuple[tuple[str, int], ...]     # variables du hook absentes de hook.json, epinglees par hook_sha256


POKEGEAR_PHONE_SWAP = "pokegear-phone-swap"

_FRAME, _SETSWAP, _RAMRANGE = 0x01FFA6C8, 0x01FF8818, 0x01FFA268
_ENTRY, _MAIN, _APPLY, _LOG, _HEAP = 0x01FFF870, 0x01FFF87C, 0x01FFF9E8, 0x01FFFA0A, 0x01FFFA40

PATCH_SETS = {
    POKEGEAR_PHONE_SWAP: ResidentPatchSet(
        folder="pokegear_phone_swap",
        blob="phone_swap.bin",
        blob_size=832,
        blob_sha256="1f8e4673d478c5cedc66207d4ece2f535acd3f7218eec0b59389264f44c33951",
        signature=b"PSWP",
        signature_version=1,
        signature_offset=0x200,
        calls=((0x01FFF872, _FRAME), (0x01FFF876, _MAIN), (0x01FFF8A0, _LOG), (0x01FFF8BC, _RAMRANGE),
               (0x01FFF8C8, _HEAP), (0x01FFF8DA, _RAMRANGE), (0x01FFF90E, _RAMRANGE), (0x01FFF91A, _HEAP),
               (0x01FFF92A, _RAMRANGE), (0x01FFF936, _HEAP), (0x01FFF960, _APPLY), (0x01FFF9A0, _APPLY),
               (0x01FFF9B0, _LOG), (0x01FFF9FC, _SETSWAP), (0x01FFFA04, _LOG), (0x01FFFA4C, _RAMRANGE)),
        requires=(("ui_layer", "gba-compact-grid"), ("resource_set", "xmenu-no-band"),
                  ("code_patch_set", "battle-grid-2x2")),
        base_sha256="a558ec7e74e691a3609db9425d276aedecc7a809e9030dde8561a8ce6418542b",
        result_sha256="0ca8aed6b8c3c6f38e26575a03769a23a0b7da64f375cdbac82ea7df324043e8",
        hook_sha256="6eda569b1f091694d9a55ad1bbfdaccdcb677f954917ac5fbb30faf248b88cae",
        payload_version=36,
        payload_addr=0x01FF8620,
        payload_size=29264,
        load_addr=_ENTRY,
        itcm_end=0x02000000,
        main_loop_site=0x02000DB0,
        bl_before=bytes.fromhex("f9f78afc"),
        bl_after=bytes.fromhex("fef75efd"),
        exported=(("OneScreen_Frame", _FRAME), ("OneScreen_SetSwap", _SETSWAP),
                  ("OneScreen_MainRamRange", _RAMRANGE)),
        config_symbol="OneScreen_Config",
        config_field="app_callback",
        config_addr=0x01FF862C,
        pinned=(("lr_state", 0x01FF8718),),
    ),
}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def thumb_bl(site: int, target: int) -> bytes:
    """Le `bl` Thumb de `site` vers `target` (meme encodage que l'amont, recoupe par les tests)."""
    off = (target & ~1) - (site + 4)
    if not -(1 << 22) <= off < (1 << 22):
        raise ResidentPatchError(SITE_UNEXPECTED, f"Branchement hors de portee : {site:#x} -> {target:#x}.")
    return struct.pack("<HH", 0xF000 | ((off >> 12) & 0x7FF), 0xF800 | ((off >> 1) & 0x7FF))


def branch_pairs(code: bytes, base: int) -> list[tuple[int, int, bool]]:
    """Chaque paire `bl`/`blx` Thumb du code : (adresse, cible, est_blx)."""
    out = []
    i = 0
    while i + 4 <= len(code):
        hi, lo = struct.unpack_from("<HH", code, i)
        if hi & 0xF800 == 0xF000 and lo & 0xE800 == 0xE800:
            off = ((hi & 0x7FF) << 12) | ((lo & 0x7FF) << 1)
            if off & (1 << 22):
                off -= 1 << 23
            site = base + i
            out.append((site, site + 4 + off, lo & 0xF800 == 0xE800))
            i += 4
        else:
            i += 2
    return out


def check_blob(blob: bytes, chosen: ResidentPatchSet) -> None:
    """Le bloc livre : taille, empreinte, signature, et rien d'autre que les appels attendus."""
    if len(blob) != chosen.blob_size or _sha256(blob) != chosen.blob_sha256:
        raise ResidentPatchError(BLOB_MISMATCH, "Bloc resident : empreinte inattendue.")
    sig = chosen.signature_offset
    if blob[sig:sig + 4] != chosen.signature \
            or struct.unpack_from("<I", blob, sig + 4)[0] != chosen.signature_version:
        raise ResidentPatchError(BLOB_MISMATCH, "Bloc resident : signature inattendue.")
    if chosen.load_addr & 3 or chosen.blob_size % 4:
        raise ResidentPatchError(BLOB_MISMATCH, "Bloc resident : alignement inattendu.")
    found = branch_pairs(blob[:sig], chosen.load_addr)
    if any(blx for *_x, blx in found):
        raise ResidentPatchError(BLOB_MISMATCH, "Bloc resident : `blx` inattendu.")
    if tuple((site, target) for site, target, _blx in found) != chosen.calls:
        raise ResidentPatchError(BLOB_MISMATCH, "Bloc resident : appels inattendus.")
    external = {addr for _name, addr in chosen.exported}
    inside = range(chosen.load_addr, chosen.load_addr + sig)
    if any(target not in external and target not in inside for _site, target in chosen.calls):
        raise ResidentPatchError(BLOB_MISMATCH, "Bloc resident : cible d'appel inattendue.")


def load_blob(chosen: ResidentPatchSet, root: pathlib.Path = RESIDENT_ROOT) -> bytes:
    path = root / chosen.folder / chosen.blob
    if not path.is_file():
        raise ResidentPatchError(BLOB_MISMATCH, f"Bloc resident absent : {chosen.blob}.")
    blob = path.read_bytes()
    check_blob(blob, chosen)
    return blob


def check_hook(payload: bytes, meta: dict, config_fields, chosen: ResidentPatchSet) -> None:
    """Le bloc est lie a cette charge utile precise : adresses et symboles doivent concorder."""
    symbols = meta.get("symbols", {})
    if _sha256(payload) != chosen.hook_sha256:
        raise ResidentPatchError(HOOK_MISMATCH, "Charge utile : empreinte inattendue.")
    if (meta.get("payload_version"), meta.get("load_addr")) != (chosen.payload_version, chosen.payload_addr) \
            or len(payload) != chosen.payload_size:
        raise ResidentPatchError(HOOK_MISMATCH, "Charge utile : version, adresse ou taille inattendue.")
    if chosen.load_addr != chosen.payload_addr + chosen.payload_size:
        raise ResidentPatchError(HOOK_MISMATCH, "Bloc resident : pas a la fin de la charge utile.")
    for name, addr in chosen.exported:
        if symbols.get(name) != addr:
            raise ResidentPatchError(HOOK_MISMATCH, f"Charge utile : symbole {name} inattendu.")
    fields = tuple(config_fields)
    if chosen.config_field not in fields or symbols.get(chosen.config_symbol) is None \
            or symbols[chosen.config_symbol] + 4 * fields.index(chosen.config_field) != chosen.config_addr:
        raise ResidentPatchError(HOOK_MISMATCH, "Charge utile : configuration inattendue.")


def check_options(transform: dict, chosen: ResidentPatchSet) -> None:
    for key, value in chosen.requires:
        if transform.get(key) != value:
            raise ResidentPatchError(BASE_MISMATCH, f"Correctif resident : `{key}` doit valoir {value!r}.")


def patch_arm9(arm9: bytes, blob: bytes, chosen: ResidentPatchSet) -> bytes:
    """L'ARM9 de la base, avec le bloc apres la charge utile et le `bl` de la boucle redirige."""
    out = bytearray(arm9)
    if len(out) < AUTOLOAD_LIST_END + 4 or struct.unpack_from("<I", out, COMPRESSED_STATIC_END)[0] != 0:
        raise ResidentPatchError(LAYOUT_UNEXPECTED, "ARM9 : non decompresse ou trop court.")
    list_addr, list_end = struct.unpack_from("<II", out, AUTOLOAD_LIST)
    lo, le = list_addr - ARM9_RAM, list_end - ARM9_RAM
    if not 0 < lo < le <= len(out) or (le - lo) != 3 * ENTRY.size:
        raise ResidentPatchError(LAYOUT_UNEXPECTED, "ARM9 : liste d'autochargement inattendue.")
    last = ENTRY.unpack_from(out, lo + 2 * ENTRY.size)
    if last != (chosen.payload_addr, chosen.payload_size, 0):
        raise ResidentPatchError(LAYOUT_UNEXPECTED, "ARM9 : entree de la charge utile inattendue.")
    start = lo - chosen.payload_size
    if start < 0 or bytes(out[start:start + 4]) != PAYLOAD_MAGIC \
            or struct.unpack_from("<I", out, start + 4)[0] != chosen.payload_version:
        raise ResidentPatchError(LAYOUT_UNEXPECTED, "ARM9 : charge utile absente avant la liste.")
    if chosen.load_addr + len(blob) > chosen.itcm_end:
        raise ResidentPatchError(ITCM_OVERFLOW, "Bloc resident : depasse l'ITCM.")
    site = chosen.main_loop_site - ARM9_RAM
    if chosen.bl_before != thumb_bl(chosen.main_loop_site, dict(chosen.exported)["OneScreen_Frame"]) \
            or chosen.bl_after != thumb_bl(chosen.main_loop_site, chosen.load_addr):
        raise ResidentPatchError(SITE_UNEXPECTED, "Boucle principale : branchements incoherents.")
    if not 0 <= site <= lo - 4 or bytes(out[site:site + 4]) != chosen.bl_before:
        raise ResidentPatchError(SITE_UNEXPECTED, "Boucle principale : appel inattendu.")
    new = bytearray(out[:lo]) + blob + out[lo:]
    struct.pack_into("<I", new, lo + len(blob) + 2 * ENTRY.size + 4, chosen.payload_size + len(blob))
    struct.pack_into("<II", new, AUTOLOAD_LIST, list_addr + len(blob), list_end + len(blob))
    new[site:site + 4] = chosen.bl_after
    return bytes(new)


def apply(data: bytes, chosen: ResidentPatchSet, blob: bytes | None = None) -> bytes:
    """La ROM de base, exacte, devient la ROM avec le bloc resident. Relue avant d'etre rendue."""
    import ndspy.rom

    if _sha256(data) != chosen.base_sha256:
        raise ResidentPatchError(BASE_MISMATCH, "Correctif resident : la sortie de base n'est pas l'attendue.")
    blob = load_blob(chosen) if blob is None else blob
    check_blob(blob, chosen)
    rom = ndspy.rom.NintendoDSRom(data)
    arm9 = patch_arm9(bytes(rom.arm9), blob, chosen)
    rom.arm9 = arm9
    out = bytes(rom.save())
    verify(out, data, arm9, chosen)
    return out


def verify(out: bytes, base: bytes, arm9: bytes, chosen: ResidentPatchSet) -> None:
    """Relit la sortie : seul l'ARM9 a change, comme prevu, et l'empreinte est l'attendue."""
    import ndspy.rom

    a, b = ndspy.rom.NintendoDSRom(base), ndspy.rom.NintendoDSRom(out)
    same = (a.files == b.files and a.arm7 == b.arm7 and a.arm9OverlayTable == b.arm9OverlayTable
            and a.arm7OverlayTable == b.arm7OverlayTable and a.iconBanner == b.iconBanner
            and a.arm9PostData == b.arm9PostData)
    if not same or bytes(b.arm9) != arm9:
        raise ResidentPatchError(NOT_APPLIED, "Correctif resident : la sortie relue n'est pas l'attendue.")
    if chosen.result_sha256 is not None and _sha256(out) != chosen.result_sha256:
        raise ResidentPatchError(NOT_APPLIED, "Correctif resident : empreinte de sortie inattendue.")
