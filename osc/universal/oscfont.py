# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Police pixel OSC : celle des libelles ATTAQUE / SAC / POKeMON / FUITE du menu D (data/wide_d_bar.json), qui sert
aussi a les redessiner dans la langue de la ROM (labels.py).

Capitales 5 x 7, corps blanc, ombre sombre de 1 px a droite, en bas et en diagonale, avance de 6 px. Les lettres
des libelles sont reprises telles quelles (le test les redessine au pixel pres) ; les autres sont dessinees dans le
meme style. Accents au-dessus de la capitale (rangees -3 et -2), cedille en dessous (rangees 7 et 8).

Usage : `layout(texte)` -> (pixels {(x, y): CORPS | OMBRE}, largeur) avec y = 0 en haut de la capitale.
Un caractere hors police (japonais, coreen...) rend `None` : l'appelant garde alors les pixels du jeu.
"""
from __future__ import annotations

BODY, SHADOW = 1, 2
ADVANCE_GAP = 1                                   # colonne libre entre deux glyphes (l'ombre s'y loge)

# capitales : 7 rangees, largeur = longueur des lignes
_G = {
    "A": (".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "B": ("####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."),
    "C": (".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."),
    "D": ("####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."),
    "E": ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    "F": ("#####", "#....", "#....", "####.", "#....", "#....", "#...."),
    "G": (".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".####"),
    "H": ("#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "I": ("###", ".#.", ".#.", ".#.", ".#.", ".#.", "###"),
    "J": ("..###", "...#.", "...#.", "...#.", "#..#.", "#..#.", ".##.."),
    "K": ("#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"),
    "L": ("#....", "#....", "#....", "#....", "#....", "#....", "#####"),
    "M": ("#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"),
    "N": ("#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"),
    "O": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "P": ("####.", "#...#", "#...#", "####.", "#....", "#....", "#...."),
    "Q": (".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"),
    "R": ("####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"),
    "S": (".####", "#....", "#....", ".###.", "....#", "....#", "####."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    "U": ("#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "V": ("#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."),
    "W": ("#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"),
    "X": ("#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"),
    "Y": ("#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    "Z": ("#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"),
    "0": (".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."),
    "1": ("..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "2": (".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    "3": ("####.", "....#", "....#", ".###.", "....#", "....#", "####."),
    "4": ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    "5": ("#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    "6": (".###.", "#....", "#....", "####.", "#...#", "#...#", ".###."),
    "7": ("#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."),
    "8": (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    "9": (".###.", "#...#", "#...#", ".####", "....#", "....#", ".###."),
    " ": ("..", "..", "..", "..", "..", "..", ".."),
    "-": ("...", "...", "...", "###", "...", "...", "..."),
    "'": ("#", "#", ".", ".", ".", ".", "."),
    ".": (".", ".", ".", ".", ".", ".", "#"),
    ",": (".", ".", ".", ".", ".", "#", "#"),
    "!": ("#", "#", "#", "#", "#", ".", "#"),
    "?": (".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."),
    ":": (".", ".", "#", ".", ".", "#", "."),
    "/": ("....#", "...#.", "...#.", "..#..", ".#...", ".#...", "#...."),
    "&": (".##..", "#..#.", ".##..", ".#...", "#.#.#", "#..#.", ".##.#"),
    "+": (".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."),
    # minuscule du libelle POKeMON (5 rangees de corps, accent compris dans la cellule)
    "é": ("...#.", "..#..", ".###.", "#...#", "#####", "#....", ".###."),
}

# accents (rangees -3, -2 au-dessus de la capitale), centres sur la lettre
_ACUTE, _GRAVE, _CIRC, _DIAER, _TILDE, _RING = ("..#", ".#."), ("#..", ".#."), (".#.", "#.#"), ("#.#",), \
    (".#.#", "#.#."), (".#.", ".#.")
_ACCENTED = {
    "É": ("E", _ACUTE), "È": ("E", _GRAVE), "Ê": ("E", _CIRC), "Ë": ("E", _DIAER),
    "À": ("A", _GRAVE), "Â": ("A", _CIRC), "Ä": ("A", _DIAER), "Á": ("A", _ACUTE),
    "Î": ("I", _CIRC), "Ï": ("I", _DIAER), "Í": ("I", _ACUTE), "Ì": ("I", _GRAVE),
    "Ô": ("O", _CIRC), "Ö": ("O", _DIAER), "Ó": ("O", _ACUTE), "Ò": ("O", _GRAVE),
    "Ù": ("U", _GRAVE), "Û": ("U", _CIRC), "Ü": ("U", _DIAER), "Ú": ("U", _ACUTE),
    "Ñ": ("N", _TILDE),
}
_CEDILLA = ("..#..", ".##..")                     # rangees 7 et 8, sous le C
_ALIASES = {"’": "'", "‘": "'", "´": "'", "`": "'", "–": "-", "‐": "-", " ": " ", "ß": "SS", "Œ": "OE",
            "Æ": "AE"}


def _bits(rows, dy=0, dx=0):
    return {(x + dx, y + dy) for y, r in enumerate(rows) for x, c in enumerate(r) if c == "#"}


def glyph(ch: str):
    """Corps d'un caractere : (ensemble de pixels, largeur) ou None s'il est hors police."""
    if ch in _G:
        rows = _G[ch]
        return _bits(rows), len(rows[0])
    if ch in _ACCENTED:
        base, acc = _ACCENTED[ch]
        body, w = glyph(base)
        aw = len(acc[0])
        dy = -3 if len(acc) == 2 else -2
        return body | _bits(acc, dy, (w - aw + 1) // 2), w
    if ch == "Ç":
        body, w = glyph("C")
        return body | _bits(_CEDILLA, 7), w
    return None


def normalise(text: str) -> str:
    """Capitales (comme les libelles), accents conserves ; é reste é seulement dans « POKéMON »."""
    text = "".join(_ALIASES.get(ch, ch) for ch in text).upper()
    return text.replace("POKÉMON", "POKéMON")

# styles de bord : ombre des libelles (droite / bas / diagonale) ou contour complet (8 voisins)
SHADOW_EDGE = ((1, 0), (0, 1), (1, 1))
OUTLINE_EDGE = tuple((dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy)


def place(text: str, normalise_case: bool = True, gap: int = ADVANCE_GAP, space=None):
    """Texte -> ([(caractere, x)], largeur avec ombre) ; None si un caractere est hors police. Les espaces sont
    gardes (sans pixels) ; `space` remplace la largeur de l'espace (repli de `fit`)."""
    if normalise_case:
        text = normalise(text)
    out, x = [], 0
    for ch in text:
        g = (set(), len(space[0])) if ch == " " and space else glyph(ch)
        if g is None:
            return None
        out.append((ch, x))
        x += g[1] + gap
    return out, max(x, 0)


def layout(text: str, normalise_case: bool = True, gap: int = ADVANCE_GAP, space=None, edge=SHADOW_EDGE):
    """Texte -> ({(x, y): BODY | SHADOW}, largeur avec ombre) ; None si un caractere est hors police."""
    p = place(text, normalise_case, gap, space)
    if p is None:
        return None
    placed, width = p
    body = set()
    for ch, x in placed:
        if ch == " " and space:
            continue
        body |= {(px + x, py) for px, py in glyph(ch)[0]}
    px = {p: BODY for p in body}
    for (bx, by) in body:
        for dx, dy in edge:
            q = (bx + dx, by + dy)
            if q not in body:
                px[q] = SHADOW
    return px, width


FIT_STEPS = ({}, {"space": (".",) * 7}, {"space": (".",) * 7, "gap": 0})


def fit_place(text: str, max_w: int):
    """Comme `fit`, mais rend les positions : ([(caractere, x)], largeur) ou None (meme ordre d'essais)."""
    for kw in FIT_STEPS:
        r = place(text, **kw)
        if r is None or r[1] <= max_w:
            return r
    return None


def rows(ch: str):
    """Corps d'un glyphe en 12 rangees (-3 .. 8), bit c = colonne c ; espace = rangees vides."""
    g = glyph(ch)
    out = [0] * 12
    if g is None:
        return out
    for x, y in g[0]:
        out[y + 3] |= 1 << x
    return out


def fit(text: str, max_w: int, edge=SHADOW_EDGE):
    """Comme `layout` ; si le texte depasse `max_w`, espaces serres, puis glyphes colles (l'ombre separe).
    None si un caractere est hors police ou si rien ne tient."""
    for kw in FIT_STEPS:
        r = layout(text, edge=edge, **kw)
        if r is None or r[1] <= max_w:
            return r
    return None
