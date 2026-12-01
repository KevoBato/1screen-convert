# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Lecture minimale des polices NFTR de la ROM (glyphes, largeurs, table des caracteres), pour rendre a la
conversion, dans la police du jeu et dans sa langue, des textes que le programme affiche ensuite.

Format : en-tete « RTFN », bloc FINF (pointeurs vers CGLP, CWDH, CMAP), CGLP (cellules w x h, bpp ; en 5e generation
3 octets decalage / largeur / avance en tete de chaque cellule), CMAP chainees (directe, table, liste).
"""
from __future__ import annotations

import struct


class Font:
    def __init__(self, data: bytes):
        if data[:4] != b"RTFN":
            raise ValueError("pas une police NFTR")
        hdr = struct.unpack_from("<H", data, 0xC)[0]
        if data[hdr:hdr + 4] != b"FNIF":
            raise ValueError("bloc FINF absent")
        self.line = data[hdr + 9]
        self.default = struct.unpack_from("<H", data, hdr + 10)[0]
        cglp, _cwdh, cmap = struct.unpack_from("<III", data, hdr + 16)
        self.w, self.h = data[cglp], data[cglp + 1]          # pointeurs vers le contenu (apres l'en-tete de 8 o)
        self.cell = struct.unpack_from("<H", data, cglp + 2)[0]
        self.bpp = data[cglp + 6]
        size = struct.unpack_from("<I", data, cglp - 4)[0]
        n = (size - 16) // self.cell
        self.glyphs = [data[cglp + 8 + i * self.cell:cglp + 8 + (i + 1) * self.cell] for i in range(n)]
        self.map = {}
        while cmap and cmap + 12 <= len(data):
            first, last, kind = struct.unpack_from("<HHH", data, cmap)
            nxt = struct.unpack_from("<I", data, cmap + 8)[0]
            body = cmap + 12
            if kind == 0:
                g = struct.unpack_from("<H", data, body)[0]
                for c in range(first, last + 1):
                    self.map[c] = g + c - first
            elif kind == 1:
                for k, c in enumerate(range(first, last + 1)):
                    g = struct.unpack_from("<H", data, body + 2 * k)[0]
                    if g != 0xFFFF:
                        self.map[c] = g
            else:
                count = struct.unpack_from("<H", data, body)[0]
                for k in range(count):
                    c, g = struct.unpack_from("<HH", data, body + 2 + 4 * k)
                    self.map[c] = g
            cmap = nxt

    def glyph(self, char: int):
        """(pixels [h][w] valeurs 0..2^bpp-1 (1 corps, 2 ombre), decalage gauche, largeur, avance).

        5e generation : chaque cellule commence par 3 octets (decalage, largeur, avance), puis les pixels."""
        g = self.map.get(char, self.default)
        raw = self.glyphs[g]
        left, width, advance = raw[0], raw[1], raw[2]
        bits = int.from_bytes(raw[3:], "big")
        total = (len(raw) - 3) * 8
        px = [[(bits >> (total - (y * self.w + x + 1) * self.bpp)) & ((1 << self.bpp) - 1)
               for x in range(self.w)] for y in range(self.h)]
        return px, left, width, advance

    def render(self, text, spacing=0):
        """Texte (codes) -> lignes de pixels {(x, y): valeur} et largeur totale."""
        out, x = {}, 0
        for c in text:
            px, left, width, advance = self.glyph(c)
            for y in range(self.h):
                for i in range(self.w):
                    if px[y][i]:
                        out[(x + left + i, y)] = px[y][i]
            x += advance + spacing
        return out, x
