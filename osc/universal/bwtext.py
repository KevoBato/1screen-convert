# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Textes de Noire / Blanche (archives a/0/0/2, a/0/0/3) : format chiffre de 5e generation, lecture et ecriture.

Fichier : nombre de sections (u16), d'entrees (u16), taille de section (u32), 0 (u32), decalages des sections ;
section : taille (u32), puis par entree (decalage u32, nombre de caracteres u16, inconnu u16), puis les chaines
(u16). Chaque chaine est chiffree depuis la fin : cle = dernier mot ^ 0xFFFF, puis rotation de 3 bits a droite.
0xFFFF termine, 0xFFFE = retour a la ligne, 0xF000 = variable (code, nombre d'arguments, arguments).
"""
from __future__ import annotations

import struct

NEWLINE, END, VAR = 0xFFFE, 0xFFFF, 0xF000


def _crypt(chars, key):
    out = list(chars)
    for i in range(len(out) - 1, -1, -1):
        out[i] ^= key
        key = ((key >> 3) | (key << 13)) & 0xFFFF
    return out


def decode(data: bytes):
    """-> (sections : liste de listes d'entrees (chaine en clair, inconnu, cle)), donnees d'en-tete."""
    nsec, nent = struct.unpack_from("<HH", data, 0)
    sections = []
    for s in range(nsec):
        so = struct.unpack_from("<I", data, 12 + 4 * s)[0]
        entries = []
        for e in range(nent):
            off, n, unk = struct.unpack_from("<IHH", data, so + 4 + 8 * e)
            enc = list(struct.unpack_from(f"<{n}H", data, so + off))
            key = enc[-1] ^ END
            entries.append((_crypt(enc, key), unk, key))
        sections.append(entries)
    return sections


def encode(sections, original: bytes) -> bytes:
    """Reconstruit le fichier ; l'en-tete inconnu (u32 a +8 recalcule, +4 tel quel) est garde."""
    nsec, nent = len(sections), len(sections[0])
    head = bytearray(struct.pack("<HHII", nsec, nent, 0, struct.unpack_from("<I", original, 8)[0]))
    bodies = []
    for entries in sections:
        table, strings = bytearray(), bytearray()
        base = 4 + 8 * nent
        for plain, unk, key in entries:
            table += struct.pack("<IHH", base + len(strings), len(plain), unk)
            strings += struct.pack(f"<{len(plain)}H", *_crypt(plain, key))
        body = table + strings
        while (4 + len(body)) % 4:
            body += b"\x5a\x5a"                         # bourrage du format (releve Noire FR)
        bodies.append(struct.pack("<I", 4 + len(body)) + body)
    struct.pack_into("<I", head, 4, len(bodies[0]))
    offsets = []
    pos = 12 + 4 * nsec
    for b in bodies:
        offsets.append(pos)
        pos += len(b)
    return bytes(head) + struct.pack(f"<{nsec}I", *offsets) + b"".join(bodies)


def first_var(plain):
    for i, c in enumerate(plain):
        if c == VAR:
            return i
    return None


def break_before_name(plain):
    """L'espace qui precede la 1re variable devient un retour a la ligne ; None si le motif n'y est pas."""
    i = first_var(plain)
    if not i or plain[i - 1] != ord(" ") or NEWLINE in plain:
        return None
    out = list(plain)
    out[i - 1] = NEWLINE
    return out


def patch_entry(data: bytes, section: int, entry: int, plain) -> bytes:
    """Reecrit une chaine sur place (meme longueur) avec sa cle d'origine : le reste du fichier est intact."""
    so = struct.unpack_from("<I", data, 12 + 4 * section)[0]
    off, n, _unk = struct.unpack_from("<IHH", data, so + 4 + 8 * entry)
    if len(plain) != n:
        raise ValueError("longueur differente")
    key = struct.unpack_from("<H", data, so + off + 2 * (n - 1))[0] ^ END
    out = bytearray(data)
    struct.pack_into(f"<{n}H", out, so + off, *_crypt(plain, key))
    return bytes(out)
