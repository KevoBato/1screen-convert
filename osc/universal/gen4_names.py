# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Noms des attaques Gen 4 (Platine) reconnus a leurs pixels, sans adresse de jeu.

Pendant le choix des attaques, Platine ecrit chaque nom dans des sprites du bas avec sa police n 2
(`graphic/pl_font.narc`) : corps et ombre de la police (encres 7 et 8 des sprites), avance = largeur du glyphe,
sans espacement (verifie au pixel pres sur « Charge » et « Repli », releve CLOSURE-02). A la conversion, chaque nom
de la ROM convertie (fichier 647 de `msgdata/pl_msg.narc`) est rendu avec cette police ; l'empreinte de ses pixels
(`pixel_hash`, independante de la position) donne l'entree de la table : nom a redessiner en police OSC et type de
l'attaque (`poketool/waza/pl_waza_tbl.narc`). Le programme ARM calcule la meme empreinte sur les sprites.

La ROM fournit tout (langue, romhack) : rien n'est copie dans le depot.
"""
from __future__ import annotations

import dataclasses
import struct

from . import oscfont

M32 = 0xFFFFFFFF
K1, K2 = 0x9E3779B1, 0x85EBCA6B


def pixel_hash(points) -> int:
    """Empreinte d'un ensemble de pixels (x, y), independante de la position : somme sur les pixels de
    mix((x - x0) | (y - y0) << 8) ; x0, y0 = minimums. 0 pour un ensemble vide."""
    pts = list(points)
    if not pts:
        return 0
    x0, y0 = min(x for x, _ in pts), min(y for _, y in pts)
    h = 0
    for x, y in pts:
        t = (((x - x0) | (y - y0) << 8) * K1) & M32
        t ^= t >> 15
        h = (h + t * K2) & M32
    return h


@dataclasses.dataclass(frozen=True)
class Family:
    font: str
    font_index: int
    msg: str
    names: int
    moves: str


FAMILIES = {
    "Platinum": Family("graphic/pl_font.narc", 2, "msgdata/pl_msg.narc", 647, "poketool/waza/pl_waza_tbl.narc"),
    # HeartGold / SoulSilver (archives a/0/x/y) : police n 4 des sprites du combat (verifiee au pixel pres sur
    # « Griffe », « Groz'Yeux », « Pistolet a O », releve HG-X7-4), noms 750, donnees des attaques a/0/1/1
    "HeartGold": Family("a/0/1/6", 4, "a/0/2/7", 750, "a/0/1/1"),
}

# type Gen 4 (0-17, 9 = « ??? ») -> index de la palette OSC des types (attack_bar.TYPE_COLOURS, ordre Gen 5)
UNKNOWN_TYPE = 19


def osc_type(t: int) -> int:
    if t < 9:
        return t
    if 10 <= t <= 17:
        return t - 1
    return UNKNOWN_TYPE


# ---------------------------------------------------------------------------------------------- fichiers
def narc_files(data: bytes):
    """Sous-fichiers d'une archive NARC (BTAF / BTNF / GMIF lus directement)."""
    if data[:4] != b"NARC":
        raise ValueError("pas une archive NARC")
    off = struct.unpack_from("<H", data, 12)[0]
    magic, block, count = struct.unpack_from("<4sII", data, off)
    if magic != b"BTAF":
        raise ValueError("BTAF attendu")
    fat = [struct.unpack_from("<II", data, off + 12 + i * 8) for i in range(count)]
    off += block
    off += struct.unpack_from("<I", data, off + 4)[0]
    if data[off:off + 4] != b"GMIF":
        raise ValueError("GMIF attendu")
    base = off + 8
    return [bytes(data[base + s:base + e]) for s, e in fat]


def messages(archive: bytes):
    """Messages d'un fichier de textes Gen 4 (chiffre) : listes de codes, fin 0xFFFF exclue."""
    count, key = struct.unpack_from("<HH", archive, 0)
    out = []
    for index in range(count):
        k = (key * (index + 1) * 0x2FD) & 0xFFFF
        k |= k << 16
        off, length = struct.unpack_from("<II", archive, 4 + index * 8)
        off ^= k
        length ^= k
        if off + length * 2 > len(archive):
            raise ValueError("message hors du fichier")
        k2 = (0x91BD3 * (index + 1)) & 0xFFFF
        codes = []
        for j in range(length):
            codes.append(struct.unpack_from("<H", archive, off + j * 2)[0] ^ k2)
            k2 = (k2 + 0x493D) & 0xFFFF
        out.append([c for c in codes if c != 0xFFFF])
    return out


# codes Gen 4 occidentaux -> caracteres (chiffres, lettres, accents Latin-1, ponctuation courante)
CHARMAP = {0x1DE: " "}
for _i in range(10):
    CHARMAP[0x121 + _i] = chr(48 + _i)
for _i in range(26):
    CHARMAP[0x12B + _i] = chr(65 + _i)
    CHARMAP[0x145 + _i] = chr(97 + _i)
for _i, _c in enumerate("ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖ×ØÙÚÛÜÝÞß"):
    CHARMAP[0x15F + _i] = _c
for _i, _c in enumerate("àáâãäåæçèéêëìíîïðñòóôõö÷øùúûüýþÿŒœ"):
    CHARMAP[0x17F + _i] = _c
for _i, _c in enumerate("¡¿!?,.…·/‘’“”„«»()♂♀+-*#=&~:;"):
    CHARMAP[0x1A9 + _i] = _c


def text(codes) -> str | None:
    """Codes -> texte ; None si un code est inconnu (langue non latine : le nom du jeu est alors recopie)."""
    out = []
    for c in codes:
        if c not in CHARMAP:
            return None
        out.append(CHARMAP[c])
    return "".join(out)


class Font:
    """Police Gen 4 (en-tete 16 o, glyphes 16 x 16 en 2 bits par pixel, table des largeurs)."""

    def __init__(self, blob: bytes):
        hs, self.wstart, self.n, _fw, _fh, gw, gh = struct.unpack_from("<IIIBBBB", blob, 0)
        if hs != 16 or (gw, gh) != (2, 2) or hs + self.n * 64 != self.wstart:
            raise ValueError("police Gen 4 inattendue")
        self.blob = blob

    def width(self, code: int) -> int:
        return self.blob[self.wstart + code - 1]

    def ink(self, code: int):
        """Pixels du corps et de l'ombre (valeurs 1 et 2) du glyphe `code`."""
        if not 1 <= code <= self.n:
            raise KeyError(code)
        base = 16 + (code - 1) * 64
        pts = set()
        for tile, (ox, oy) in enumerate(((0, 0), (8, 0), (0, 8), (8, 8))):
            for row in range(8):
                half = struct.unpack_from("<H", self.blob, base + tile * 16 + row * 2)[0]
                for bi, byte in enumerate(((half >> 8) & 0xFF, half & 0xFF)):
                    for p in range(4):
                        if (byte >> (6 - 2 * p)) & 3 in (1, 2):
                            pts.add((ox + bi * 4 + p, oy + row))
        return pts

    def render(self, codes):
        """Pixels d'un texte comme les sprites des noms du combat (avance = largeur, sans espacement)."""
        x, pts = 0, set()
        for c in codes:
            pts |= {(x + px, py) for px, py in self.ink(c)}
            x += self.width(c)
        return pts


# ---------------------------------------------------------------------------------------------- table
@dataclasses.dataclass(frozen=True)
class Entry:
    move: int
    hash: int
    name: str              # texte de la ROM
    osc_type: int          # index de la palette OSC des types, UNKNOWN_TYPE si inconnu


def entries(rom, family: str = "Platinum"):
    """Entrees de la table (une par attaque nommee, empreinte unique) ; ValueError si la ROM n'a pas les
    fichiers attendus. Les noms d'empreinte ambigue (deux noms aux memes pixels) sont ecartes."""
    fam = FAMILIES[family]
    font = Font(narc_files(rom.getFileByName(fam.font))[fam.font_index])
    names = messages(narc_files(rom.getFileByName(fam.msg))[fam.names])
    moves = narc_files(rom.getFileByName(fam.moves))
    out = {}
    clash = set()
    for move, codes in enumerate(names):
        if move == 0 or not codes or move >= len(moves) or len(moves[move]) < 5:
            continue
        try:
            h = pixel_hash(font.render(codes))
        except KeyError:
            continue
        t = osc_type(moves[move][4])
        e = Entry(move, h, text(codes) or "", t)
        if h in out:
            clash.add(h)
        out[h] = e
    return [e for h, e in sorted(out.items()) if h not in clash]


PILL_TEXT_W = 84 - 6                          # largeur utile d'une pastille (attack_bar.PW - 6), comme draw_name


def table_blob(table, glyphs=None, pill_w: int = 84):
    """(octets, liste des glyphes) : table triee {u32 empreinte, u16 decalage du nom, u8 type, u8 0, u16 attaque,
    u16 0} (12 o) puis les noms
    {u8 n, n x (u8 glyphe, u8 x dans la pastille)} ; glyphes = caracteres de la police OSC (12 rangees chacun).
    Un nom hors police OSC ou trop long garde decalage 0xFFFF (le nom du jeu est recopie). `pill_w` : largeur de
    la touche (centrage ; gen4_bar.DA.pw)."""
    glyphs = list(glyphs or [])
    head, pool = [], bytearray()
    for e in table:
        fp = oscfont.fit_place(e.name, pill_w - 6) if e.name else None
        off = 0xFFFF
        if fp is not None:
            placed, w = fp
            x0 = (pill_w - w) // 2
            items = [(ch, x0 + x) for ch, x in placed if ch != " " and any(oscfont.rows(ch))]
            for ch, _ in items:
                if ch not in glyphs:
                    glyphs.append(ch)
            off = len(pool)
            pool.append(len(items))
            for ch, x in items:
                pool += bytes((glyphs.index(ch), x))
        head.append(struct.pack("<IHBBHH", e.hash, off, e.osc_type, 0, e.move, 0))
    return b"".join(head) + bytes(pool), glyphs
