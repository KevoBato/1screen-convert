# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Donnees du panneau de details de la barre des attaques (C13, Etat 2 : L maintenue), tirees A LA CONVERSION
de la ROM elle-meme : police du jeu (a/0/2/3), noms et descriptions des attaques et libelles (a/0/0/2),
categorie / puissance / precision (a/0/2/1). La langue et les romhacks suivent donc la ROM.

Bloc (place en RAM a la fin d'un overlay charge seulement en combat, voir swap.py) :
  +0   'OSCD'
  +4   u16 nombre d'attaques, u16 nombre de glyphes
  +8   u32 decalages (depuis le debut du bloc) : glyphes, index des descriptions, index des noms, textes,
       infos d'attaques, libelle 1, libelle 2
  +36  10 glyphes des chiffres, 1 glyphe du tiret, 1 octet libre
  glyphes : 48 o (3 o decalage / largeur / avance, 45 o de pixels 12 x 15 en 2 bits, rangees de 3 o)
  index : u16 par attaque (decalage dans les textes) ; textes : indices de glyphes, 0xFE ligne, 0xFF fin
  infos : 4 o par attaque (categorie 0 statut / 1 physique / 2 speciale, puissance, precision, type)
"""
from __future__ import annotations

import struct

MAGIC = b"OSCD"
NEWLINE, END = 0xFE, 0xFF
GLYPH = 48
LINE = 12                                   # interligne des descriptions (maquette validee)


# Numeros des fichiers de a/0/0/2 (memes dans toutes les langues d'un jeu) : descriptions, noms, fichier des
# libelles, « POUVOIR », « PRECISION » (ecran Resume).
TEXTS_B2W2 = (402, 403, 401, 23, 24)
TEXTS_BW = (202, 203, 204, 23, 24)
FONT, TEXT_ARCHIVE, MOVES = ("a/0/2/3", 0), "a/0/0/2", "a/0/2/1"


def _strings(narc, index):
    from . import bwtext
    return [list(e[0]) for e in bwtext.decode(bytes(narc.files[index]))[0]]


def build(rom, texts=TEXTS_B2W2) -> bytes:
    """ROM ndspy -> bloc de donnees du panneau de details ; `texts` : numeros des fichiers de textes du jeu."""
    import ndspy.narc
    from . import nftr
    desc_file, name_file, lab_file, lab1, lab2 = texts
    font = nftr.Font(bytes(ndspy.narc.NARC(rom.getFileByName(FONT[0])).files[FONT[1]]))
    archive = ndspy.narc.NARC(rom.getFileByName(TEXT_ARCHIVE))
    descs = _strings(archive, desc_file)
    names = _strings(archive, name_file)
    lab = _strings(archive, lab_file)
    moves = ndspy.narc.NARC(rom.getFileByName(MOVES)).files
    return pack(font, descs, names, (lab[lab1], lab[lab2]), [bytes(m[:5]) for m in moves])


def pack(font, descs, names, labels, moves) -> bytes:
    """Assemble le bloc ; `moves[i]` = 5 premiers octets des donnees d'attaque (type, effet, categorie,
    puissance, precision)."""
    n = min(len(descs), len(names), len(moves))
    glyph_ids, glyphs = {}, []

    def gid(code):
        g = font.map.get(code, font.default)
        if g not in glyph_ids:
            if len(glyphs) >= NEWLINE:
                raise ValueError("trop de glyphes distincts")
            glyph_ids[g] = len(glyphs)
            glyphs.append(font.glyphs[g])
        return glyph_ids[g]

    def encode(chars):
        out = bytearray()
        for c in chars:
            if c == 0xFFFF:
                break
            if c == 0xFFFE:
                out.append(NEWLINE)
            elif c < 0xF000:                                   # variables et codes de controle ignores
                out.append(gid(c))
        out.append(END)
        return bytes(out)

    digits = bytes(gid(ord(str(d))) for d in range(10)) + bytes([gid(ord("-")), 0])
    strings, desc_idx, name_idx = bytearray(), [], []
    for table, idx in ((descs, desc_idx), (names, name_idx)):
        for i in range(n):
            idx.append(len(strings))
            strings += encode(table[i])
    lab_off = []
    for lab in labels:
        lab_off.append(len(strings))
        strings += encode(lab)
    if len(strings) > 0xFFFF:
        raise ValueError("textes trop longs")
    info = b"".join(bytes([m[2], m[3], m[4], m[0]]) for m in moves[:n])
    head = 36 + len(digits)
    off_glyphs = head
    off_desc = off_glyphs + GLYPH * len(glyphs)
    off_name = off_desc + 2 * n
    off_text = off_name + 2 * n
    off_info = (off_text + len(strings) + 3) & ~3
    blob = bytearray(MAGIC + struct.pack("<HH7I", n, len(glyphs), off_glyphs, off_desc, off_name, off_text, off_info,
                                         off_text + lab_off[0], off_text + lab_off[1]))
    blob += digits
    for g in glyphs:
        blob += g[:GLYPH].ljust(GLYPH, b"\0")
    blob += struct.pack(f"<{n}H", *desc_idx) + struct.pack(f"<{n}H", *name_idx) + strings
    blob += bytes(off_info - len(blob)) + info
    blob += bytes(-len(blob) % 4)
    return bytes(blob)


# ------------------------------------------------------------------------------------------------ modele
class Blob:
    """Lecture du bloc (modele Python du programme ARM)."""

    def __init__(self, blob: bytes):
        if blob[:4] != MAGIC:
            raise ValueError("bloc OSCD absent")
        self.b = blob
        (self.n, self.nglyphs, self.off_glyphs, self.off_desc, self.off_name, self.off_text, self.off_info,
         self.off_lab1, self.off_lab2) = struct.unpack_from("<HH7I", blob, 4)
        self.digits = blob[36:46]
        self.dash = blob[46]

    def string(self, off):
        out = []
        while self.b[off] != END:
            out.append(self.b[off])
            off += 1
        return out

    def desc(self, move):
        return self.string(self.off_text + struct.unpack_from("<H", self.b, self.off_desc + 2 * move)[0])

    def name(self, move):
        return self.string(self.off_text + struct.unpack_from("<H", self.b, self.off_name + 2 * move)[0])

    def type(self, move):
        return self.b[self.off_info + 4 * move + 3]

    def info(self, move):
        return tuple(self.b[self.off_info + 4 * move:self.off_info + 4 * move + 3])

    def number(self, v, top=100):
        """Puissance (top 255) / precision (top 100) : chiffres ; 0, 1 (puissance variable) ou plus que `top`
        (precision « ne rate jamais » = 101) -> « --- »."""
        if v <= 1 or v > top:
            return [self.dash] * 3
        return [self.digits[int(c)] for c in str(v)]

    def glyph(self, g):
        raw = self.b[self.off_glyphs + GLYPH * g:self.off_glyphs + GLYPH * (g + 1)]
        return raw[0], raw[1], raw[2], raw[3:]

    def text(self, put, glyphs, x, y):
        """Dessine `glyphs` (indices, 0xFE = ligne) a (x, y) avec put(x, y, valeur 1..3) ; -> x de fin."""
        x0 = x
        for g in glyphs:
            if g == NEWLINE:
                x, y = x0, y + LINE
                continue
            left, _w, advance, px = self.glyph(g)
            for row in range(15):
                bits = px[3 * row] << 16 | px[3 * row + 1] << 8 | px[3 * row + 2]
                if not bits:
                    continue
                for col in range(12):
                    v = (bits >> (22 - 2 * col)) & 3
                    if v:
                        put(x + left + col, y + row, v)
            x += advance
        return x
