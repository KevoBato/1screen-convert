# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Panneau de details (Y) de Platine : bloc OSCD (details.py) construit depuis la ROM Gen 4 convertie.

* police : `graphic/pl_font.narc` n 0 (police systeme, celle des descriptions du Resume), glyphes 16 x 16 en
  2 bits ramenes au format OSCD (12 x 15, avance = largeur) ;
* descriptions : fichier 646 de `msgdata/pl_msg.narc` (0xE000 = retour a la ligne) ;
* libelles : fichier 645 (ecran Resume) n 23 « POUVOIR » et 24 « PRECISION » ;
* donnees : `poketool/waza/pl_waza_tbl.narc` (categorie Gen 4 0 physique / 1 speciale / 2 statut -> ordre OSCD
  0 statut / 1 physique / 2 speciale ; puissance ; precision ; type -> index OSC des types).

Tout vient de la ROM (langue, romhack) ; rien n'est copie dans le depot.
"""
from __future__ import annotations

import dataclasses

from . import details
from . import gen4_names as gn


@dataclasses.dataclass(frozen=True)
class Files:
    font: str = "graphic/pl_font.narc"
    font_index: int = 0
    msg: str = "msgdata/pl_msg.narc"
    descs: int = 646
    labels: tuple = (645, 23, 24)
    moves: str = "poketool/waza/pl_waza_tbl.narc"
    family: str = "Platinum"                 # famille des noms (gen4_names.FAMILIES)


PLATINUM = Files()
# HeartGold / SoulSilver : police systeme n 0, descriptions 749, ecran Resume 747 (23 POUVOIR, 24 PRECISION)
HEARTGOLD = Files("a/0/1/6", 0, "a/0/2/7", 749, (747, 23, 24), "a/0/1/1", "HeartGold")
CATEGORY_GEN4_TO_OSCD = {0: 1, 1: 2, 2: 0}
NEWLINE_GEN4 = 0xE000


class FontAdapter:
    """Police Gen 4 vue comme une police OSCD : `map` code -> glyphe, `glyphs` cellules de 48 o, chiffres et
    tiret aussi accessibles par leur code Unicode (details.pack les cherche ainsi)."""

    def __init__(self, font: gn.Font):
        self.default = 0x1AC - 1                                   # « ? »
        self.glyphs = [self._cell(font, code) for code in range(1, font.n + 1)]
        self.map = {code: code - 1 for code in range(1, font.n + 1)}
        for d in range(10):
            self.map[ord(str(d))] = 0x121 + d - 1
        dash = next(c for c, ch in gn.CHARMAP.items() if ch == "-")
        self.map[ord("-")] = dash - 1

    @staticmethod
    def _cell(font: gn.Font, code: int) -> bytes:
        import struct
        base = 16 + (code - 1) * 64
        px = [[0] * 16 for _ in range(16)]
        for tile, (ox, oy) in enumerate(((0, 0), (8, 0), (0, 8), (8, 8))):
            for row in range(8):
                half = struct.unpack_from("<H", font.blob, base + tile * 16 + row * 2)[0]
                for bi, byte in enumerate(((half >> 8) & 0xFF, half & 0xFF)):
                    for p in range(4):
                        v = (byte >> (6 - 2 * p)) & 3
                        px[oy + row][ox + bi * 4 + p] = v if v in (1, 2) else 0
        w = font.width(code)
        out = bytearray((0, min(w, 12), w))
        for row in range(15):
            bits = 0
            for col in range(12):
                bits = bits << 2 | px[row][col]
            out += bits.to_bytes(3, "big")
        return bytes(out)


def _clean(codes):
    """Codes Gen 4 -> codes OSCD : retour a la ligne -> 0xFFFE, autres controles retires."""
    out = []
    for c in codes:
        if c == NEWLINE_GEN4:
            out.append(0xFFFE)
        elif c < 0xE000:
            out.append(c)
    return out


SPACE_GEN4 = 0x1DE
DESC_WIDTH = 232                             # largeur utile des descriptions dans le panneau (x 10 .. 242)


def rewrap(codes, font: FontAdapter, width: int = DESC_WIDTH):
    """Description Gen 4 (coupee pour la boite etroite du Resume) -> remise en lignes a la largeur du panneau.
    Les retours a la ligne d'origine separent des mots (ils remplacent une espace) ; un mot trop long reste seul."""
    words, cur = [], []
    for c in codes:
        if c in (0xFFFE, SPACE_GEN4):
            if cur:
                words.append(cur)
            cur = []
        else:
            cur.append(c)
    if cur:
        words.append(cur)

    def w(seq):
        return sum(font.glyphs[font.map.get(c, font.default)][2] for c in seq)

    space = w([SPACE_GEN4])
    out, line_w = [], 0
    for word in words:
        ww = w(word)
        if out and line_w + space + ww > width:
            out.append(0xFFFE)
            line_w = 0
        elif out:
            out.append(SPACE_GEN4)
            line_w += space
        out += word
        line_w += ww
    return out


def build(rom, files: Files = PLATINUM) -> bytes:
    """ROM ndspy (Platine) -> bloc OSCD ; ValueError / KeyError si les fichiers attendus manquent."""
    font = FontAdapter(gn.Font(gn.narc_files(rom.getFileByName(files.font))[files.font_index]))
    msg = gn.narc_files(rom.getFileByName(files.msg))
    descs = [rewrap(_clean(m), font) for m in gn.messages(msg[files.descs])]
    lab = gn.messages(msg[files.labels[0]])
    labels = (_clean(lab[files.labels[1]]), _clean(lab[files.labels[2]]))
    moves = []
    for m in gn.narc_files(rom.getFileByName(files.moves)):
        if len(m) < 6:
            moves.append(bytes(5))
            continue
        moves.append(bytes((gn.osc_type(m[4]), 0, CATEGORY_GEN4_TO_OSCD.get(m[2], 0), m[3], m[5])))
    names = [_clean(m) for m in gn.messages(msg[gn.FAMILIES[files.family].names])]
    return details.pack(font, descs, names, labels, moves)
