# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Libelles du menu de commandes dessines par OSC, dans la langue de la ROM.

Le menu D (data/wide_d_bar.json : Noire / Blanche, Noire 2 / Blanche 2 ; recolore pour Platine) est un dessin OSC
dont les quatre libelles etaient figes en francais (ATTAQUE / SAC / POKeMON / FUITE). Ils sont maintenant redessines
a la conversion avec la police OSC (oscfont, meme style : corps blanc, ombre sombre a droite et en bas), centres dans
leur pastille, dans la langue donnee par le code du jeu (en-tete, octets 0x0C-0x0F, 4e caractere) :
F francais, S espagnol, D allemand, I italien ; E, P, O, J, K et tout autre code -> anglais (la police OSC n'a que
l'alphabet latin ; un romhack fait sur une ROM americaine garde E ou O).

Le reste du texte des barres vient du jeu (noms et PP recopies, noms d'attaques et libelles du panneau de details
tires de la ROM) ou n'est pas propre a une langue (languette « L Info »).

Le francais redessine est identique, au pixel et a l'octet, a l'art fige (tests/multi/test_labels.py).
"""
from __future__ import annotations

import functools
import json
import pathlib

from . import oscfont

DATA = pathlib.Path(__file__).resolve().parent / "data" / "wide_d_bar.json"

FR, EN, ES, DE, IT = "fr", "en", "es", "de", "it"
LANGS = (FR, EN, ES, DE, IT)
DEFAULT = EN                                 # langue inconnue, japonais, coreen
_BY_REGION = {"F": FR, "S": ES, "D": DE, "I": IT, "E": EN, "P": EN, "O": EN}

# libelles officiels du menu de combat (0 attaquer, 1 sac, 2 equipe, 3 fuite), comme le jeu les ecrit
COMMANDS = {
    FR: ("ATTAQUE", "SAC", "POKéMON", "FUITE"),
    EN: ("FIGHT", "BAG", "POKéMON", "RUN"),
    ES: ("LUCHAR", "MOCHILA", "POKéMON", "HUIR"),
    DE: ("KAMPF", "BEUTEL", "POKéMON", "FLUCHT"),
    IT: ("LOTTA", "STRUMENTI", "POKéMON", "FUGA"),
}


def lang_of(code) -> str:
    """Code du jeu (« CPUE », b"IRBF", en-tete complet de 16 octets ou plus) -> langue des libelles."""
    if isinstance(code, (bytes, bytearray)):
        code = bytes(code[12:16] if len(code) >= 16 else code).decode("ascii", "replace")
    code = str(code or "")
    return _BY_REGION.get(code[3:4].upper(), DEFAULT) if len(code) >= 4 else DEFAULT


def commands(lang: str):
    return COMMANDS.get(lang, COMMANDS[DEFAULT])


# pastilles du menu D, dans les palettes de la barre (11 haut, 12 bas) : (palette, 1er index de la pastille
# [contour, ombre, fond, reflet], index du blanc) ; ordre 0 ATTAQUE, 1 SAC, 2 POKeMON, 3 FUITE
PILLS = ((11, 7, 6), (11, 11, 6), (12, 6, 5), (12, 10, 5))
DARK = 1                                     # ombre des libelles (= bord de la barre)
TEXT_DY = 6                                  # haut des capitales sous le haut de la pastille
TEXT_ROWS = 8                                # 7 rangees de capitales + 1 d'ombre
SIDE = 4                                     # largeur maximale = pastille - 2 x SIDE (contour + 3 px de marge)


def _load():
    return json.loads(DATA.read_text(encoding="utf-8"))


def decode(d):
    """Barre -> {(x, y): (palette, index)} (cases sans entree absentes)."""
    raw, cols = bytes.fromhex(d["tiles"]), d["cols"]
    out = {}
    for s, e in enumerate(d["map"]):
        if e is None:
            continue
        ty, tx = divmod(s, cols)
        n, hf, vf, p = (e & 0x3FF) - d["tile_base"], e >> 10 & 1, e >> 11 & 1, e >> 12
        for y in range(8):
            for x in range(8):
                sx, sy = (7 - x if hf else x), (7 - y if vf else y)
                b = raw[n * 32 + sy * 4 + sx // 2]
                out[(tx * 8 + x, ty * 8 + y)] = (p, b >> 4 if sx & 1 else b & 15)
    return out


def encode(d, px):
    """Pixels -> copie de `d` avec tuiles et carte reecrites : tuiles uniques dans l'ordre des cases, sans
    retournement (comme l'art fige), palette de chaque case gardee."""
    cols = d["cols"]
    uniq, index, mp = [], {}, []
    for s, e in enumerate(d["map"]):
        if e is None:
            mp.append(None)
            continue
        ty, tx = divmod(s, cols)
        raw = bytearray(32)
        for y in range(8):
            for x in range(8):
                v = px[(tx * 8 + x, ty * 8 + y)][1]
                raw[y * 4 + x // 2] |= v << (4 * (x & 1))
        raw = bytes(raw)
        if raw not in index:
            index[raw] = len(uniq)
            uniq.append(raw)
        mp.append((e >> 12) << 12 | (d["tile_base"] + index[raw]))
    out = dict(d)
    out["tiles"] = b"".join(uniq).hex()
    out["map"] = mp
    out["n_tiles"] = len(uniq)
    return out


def pill_box(px, k):
    """(x0, y0, x1, y1) du contour de la pastille k."""
    pal, i0, _ = PILLS[k]
    pts = [p for p, (pp, i) in px.items() if pp == pal and i0 <= i < i0 + 4]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def label_pixels(text, box):
    """Libelle centre dans la pastille `box` -> ({(x, y): BODY | SHADOW} en coordonnees de la barre) ; ValueError
    s'il est hors police ou trop large, meme serre."""
    x0, y0, x1, _ = box
    pw = x1 - x0 + 1
    r = oscfont.fit(text, pw - 2 * SIDE)
    if r is None:
        raise ValueError(f"libelle {text!r} hors police ou trop large")
    glyphs, w = r
    lx, ly = x0 + (pw - w) // 2, y0 + TEXT_DY
    return {(lx + x, ly + y): v for (x, y), v in glyphs.items()}


def redraw(px, words):
    """Efface les libelles de la barre et pose `words` (4 libelles) ; -> nouveaux pixels."""
    out = dict(px)
    for k, text in enumerate(words):
        pal, _, white = PILLS[k]
        x0, y0, x1, _ = pill_box(px, k)
        for y in range(y0 + TEXT_DY, y0 + TEXT_DY + TEXT_ROWS):
            back = px[(x1 - 1, y)]                                  # fond de la rangee (degrade horizontal uniforme)
            for x in range(x0 + 1, x1):
                out[(x, y)] = back
        for p, v in label_pixels(text, (x0, y0, x1, None)).items():
            out[p] = (pal, white if v == oscfont.BODY else DARK)
    return out


@functools.lru_cache(maxsize=None)
def _bar_text(lang: str) -> str:
    d = _load()
    return json.dumps(encode(d, redraw(decode(d), commands(lang))))


def bar(lang: str = FR):
    """Donnees du menu D (format de data/wide_d_bar.json) avec les libelles de `lang`."""
    return json.loads(_bar_text(lang if lang in COMMANDS else DEFAULT))
