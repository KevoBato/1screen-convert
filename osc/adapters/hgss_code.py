# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Correctifs de code propres a HeartGold FR : quelques octets, sur empreintes exactes.

Le menu de combat natif n'est pas une grille : ATTAQUE occupe toute la ligne du haut, et
deux cas sont ecrits en dur dans l'overlay 12. Une grille 2 x 2 demande de reecrire son
tableau de curseur, de lever ces deux cas et de changer la table qui relie le curseur a
l'image dans le hook. Le code du hook ne change pas, seule cette table de donnees.

L'overlay passe par la voie de `rom.patch` : un site de plus, reecrit et stocke non
compresse comme les autres. Rien n'est recompresse, et l'amont n'est pas modifie.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import struct

HASH_MISMATCH = "CODE_HASH_MISMATCH"
CONTENT_MISMATCH = "CODE_CONTENT_MISMATCH"
NOT_APPLIED = "CODE_NOT_APPLIED"


class CodePatchError(Exception):
    """Un octet n'est pas celui attendu : rien n'est produit."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclasses.dataclass(frozen=True)
class WordEdit:
    offset: int
    before: int
    after: int


@dataclasses.dataclass(frozen=True)
class CodePatchSet:
    overlay: int
    site: int                       # adresse RAM du tableau, cle du site dans la table amont
    overlay_size: int
    overlay_sha256: str
    patched_sha256: str
    edits: tuple[WordEdit, ...]
    hook_sha256: str
    hook_offset: int
    hook_before: bytes
    hook_after: bytes
    palette_archive: str            # la palette dont depend le curseur du menu
    palette_member: int
    palette_sha256: str


BATTLE_GRID = "battle-grid-2x2"

PATCH_SETS = {
    BATTLE_GRID: CodePatchSet(
        overlay=12,
        site=0x0226E240,
        overlay_size=226176,
        overlay_sha256="a4c91349bb45d7a7396820fb153d463b7e8332f7e4794607715633dd49ce2222",
        patched_sha256="8abb13a7a4afeace17649a8be1b9584900402b4d1126da10ea9c2f901d0f865f",
        edits=(
            WordEdit(0x36960, 0x0000, 0x0100),      # tableau du curseur : 00 01 FF 02 03 FF
            WordEdit(0x36962, 0x0100, 0x02FF),
            WordEdit(0x36964, 0x0203, 0xFF03),
            WordEdit(0x32290, 0x2803, 0x28FF),      # Haut n'est plus bloque sur FUITE
            WordEdit(0x322B0, 0x2800, 0x28FF),      # plus de saut depuis ATTAQUE
        ),
        hook_sha256="6eda569b1f091694d9a55ad1bbfdaccdcb677f954917ac5fbb30faf248b88cae",
        hook_offset=0x104,
        hook_before=bytes((0, 0, 0, 1, 3, 2)),
        hook_after=bytes((0, 1, 0, 2, 3, 0)),
        palette_archive="a/0/1/6",
        palette_member=8,
        palette_sha256="21dde45a09d9c659baed41b8affda9ec0490a8e52017afb91a0d2251d274ea0e",
    ),
}


def _module_name(chosen: CodePatchSet) -> str:
    return f"ov{chosen.overlay:03d}"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def patched_overlay(data: bytes, chosen: CodePatchSet) -> bytes:
    """L'overlay corrige, apres verification de chaque mot et des deux empreintes."""
    if len(data) != chosen.overlay_size or _sha256(data) != chosen.overlay_sha256:
        raise CodePatchError(HASH_MISMATCH, f"Overlay {chosen.overlay} : empreinte inattendue.")
    out = bytearray(data)
    for edit in chosen.edits:
        if struct.unpack_from("<H", out, edit.offset)[0] != edit.before:
            raise CodePatchError(CONTENT_MISMATCH,
                                 f"Overlay {chosen.overlay} : contenu inattendu a {edit.offset:#x}.")
        struct.pack_into("<H", out, edit.offset, edit.after)
    if _sha256(bytes(out)) != chosen.patched_sha256:
        raise CodePatchError(NOT_APPLIED, f"Overlay {chosen.overlay} : resultat inattendu.")
    return bytes(out)


def overlay_site(modules, chosen: CodePatchSet) -> dict:
    """Le site a ajouter a ceux de l'amont : `sites.apply` ecrit ses mots tels quels."""
    name = _module_name(chosen)
    for module, _ram, data in modules:
        if module == name:
            patched_overlay(bytes(data), chosen)
            return {"module": name, "addr": chosen.site,
                    "patches": tuple((edit.offset, 2, edit.after) for edit in chosen.edits)}
    raise CodePatchError(NOT_APPLIED, f"Overlay {chosen.overlay} absent de la ROM.")


def patched_payload(payload: bytes, chosen: CodePatchSet) -> bytes:
    if _sha256(payload) != chosen.hook_sha256:
        raise CodePatchError(HASH_MISMATCH, "Charge utile : empreinte inattendue.")
    end = chosen.hook_offset + len(chosen.hook_before)
    if payload[chosen.hook_offset:end] != chosen.hook_before:
        raise CodePatchError(CONTENT_MISMATCH, "Charge utile : table du curseur inattendue.")
    return payload[:chosen.hook_offset] + chosen.hook_after + payload[end:]


def check_palette(rom_image, labels, chosen: CodePatchSet) -> None:
    """Le curseur repose sur le second blanc de cette palette : elle doit etre la bonne."""
    archive = rom_image.files[rom_image.filenames.idOf(chosen.palette_archive)]
    members = labels._narc_files(bytes(archive))
    if len(members) <= chosen.palette_member \
            or _sha256(members[chosen.palette_member]) != chosen.palette_sha256:
        raise CodePatchError(HASH_MISMATCH, "Palette du combat : empreinte inattendue.")


def verify(out: bytes, chosen: CodePatchSet) -> None:
    """Relit la ROM produite : l'overlay doit etre corrige, stocke non compresse, au meme endroit."""
    import ndspy.rom

    overlay = ndspy.rom.NintendoDSRom(out).loadArm9Overlays()[chosen.overlay]
    if overlay.compressed or _sha256(bytes(overlay.data)) != chosen.patched_sha256:
        raise CodePatchError(NOT_APPLIED, f"Overlay {chosen.overlay} : correctif absent de la sortie.")


@contextlib.contextmanager
def applied(rom, labels, chosen: CodePatchSet):
    """Le correctif, le temps d'une conversion : l'amont retrouve toujours son etat."""
    upstream_find, upstream_payload, upstream_build = rom.sites.find, rom.load_payload, labels.build

    def find(modules):
        modules = list(modules)
        return [*upstream_find(modules), overlay_site(modules, chosen)]

    def load_payload():
        payload, meta = upstream_payload()
        return patched_payload(payload, chosen), meta

    def build(target, **options):
        check_palette(target, labels, chosen)
        return upstream_build(target, **options)

    rom.sites.find, rom.load_payload, labels.build = find, load_payload, build
    rom.table.SITE_INTENT[chosen.site] = rom.table.FLIP
    try:
        yield
    finally:
        del rom.table.SITE_INTENT[chosen.site]
        rom.sites.find, rom.load_payload, labels.build = upstream_find, upstream_payload, upstream_build
