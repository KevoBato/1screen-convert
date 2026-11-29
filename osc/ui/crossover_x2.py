# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Menu X crossover, deuxieme iteration : une pastille et des icones, sans curseur.

Comme crossover-x1, tout passe par le blob de libelles et le hook n'en sait rien.
La selection vient de l'echange des deux palettes : le papier de la cellule devient
la pastille, et l'index CORNER, papier dans les deux palettes, en arrondit les coins.

Le panneau gagne une tuile par colonne, ce que la garde amont autorise encore.
Les listes gardent leurs bandes et une selection droite : les arrondir coute plus
de 140 octets, et les icones ne tiendraient plus dans le blob. Elles recoivent le
cadre et les palettes, partages avec le menu X.

Les huit icones sont provisoires : elles qualifient les contraintes, pas le style.
Elles sont dessinees ici, et rien ne vient d'une autre ROM.
"""

from __future__ import annotations

import contextlib

from . import crossover

NAME = "crossover-x2"
THEME_NAME = "osc-crossover-x2"
BASE_THEME = crossover.BASE_THEME

CELL_WIDTH = 9                  # tuiles : le mot le plus long tient avec son icone
ICON_X = 1
ICON_WIDTH = 13
ICON_HEIGHT = 13
TEXT_X = 16
RIGHT_MARGIN = 2

# Index libres dans les palettes amont : 1, 2, 3, 4 et 15 sont pris.
CORNER = 5
BORDER_LIGHT = crossover.BORDER_LIGHT
RED, RED_DARK, GOLD, GOLD_DARK, BLUE, BLUE_DARK, GREY, WHITE = range(7, 15)
ICON_INDICES = frozenset(range(7, 15))
CORNER_PIXELS = ((0, 0), (1, 0), (0, 1))

# L'action 6 n'apparait ni dans les dispositions du jeu, ni dans la grille de secours.
# Sa bande reste a son index, vide : les suivantes ne bougent pas.
EXIT_ACTION = 6
EXIT_SLOT = 6
CELL_LABEL_OFFSET = 32          # u8 cell_label[8] dans l'enregistrement du menu

COLOURS = {RED: "#e04038", RED_DARK: "#a02828", GOLD: "#a86828", GOLD_DARK: "#704018",
           BLUE: "#4080d0", BLUE_DARK: "#285898", GREY: "#707880", WHITE: "#f8f8f8"}
ICON_KEYS = {"K": 1, "R": RED, "r": RED_DARK, "Y": GOLD, "y": GOLD_DARK, "B": BLUE,
             "b": BLUE_DARK, "G": GREY, "W": WHITE}

ICONS = {
    0: ("..KKKKKKKKK..",        # POKEDEX
        ".KRRRRRRRRRK.",
        ".KRWWKRRRRRK.",
        ".KRWBKRRRRRK.",
        ".KRKKKRRRRRK.",
        ".KrrrrrrrrrK.",
        ".KRRRRRRRRRK.",
        ".KRKKKKKKKRK.",
        ".KRKWWWWWKRK.",
        ".KRKKKKKKKRK.",
        ".KRRRRRRRRRK.",
        ".KrrrrrrrrrK.",
        "..KKKKKKKKK.."),
    1: ("....KKKKK....",        # POKEMON
        "..KKRRRRRKK..",
        ".KRRRRRRRRrK.",
        ".KRRRRRRRRrK.",
        "KRRRRRRRRRRrK",
        "KRRRRKKKRRRrK",
        "KKKKKKWKKKKKK",
        "KWWWWKKKWWWGK",
        "KWWWWWWWWWWGK",
        ".KWWWWWWWWGK.",
        ".KWWWWWWWWGK.",
        "..KKWWWWWKK..",
        "....KKKKK...."),
    2: ("....KKKKK....",        # SAC
        "...KyyyyyK...",
        "...Ky...yK...",
        "..KKKKKKKKK..",
        ".KYYYYYYYYYK.",
        ".KYYYYYYYYyK.",
        ".KYYKKKKKYyK.",
        ".KYYKWWWKYyK.",
        ".KYYKKKKKYyK.",
        ".KYYYYYYYYyK.",
        ".KYYYYYYYYyK.",
        ".KyyyyyyyyyK.",
        "..KKKKKKKKK.."),
    3: ("KKKKKKKKKKKKK",        # DRESSEUR
        "KBBBBBBBBBBBK",
        "KWWWWBBBBBBBK",
        "KWKKWBKKKKKBK",
        "KWKKWBBBBBBBK",
        "KWKKWBKKKKKBK",
        "KWWWWBBBBBBBK",
        "KBBBBBKKKBBBK",
        "KBBBBBBBBBBBK",
        "KbbbbbbbbbbbK",
        "KKKKKKKKKKKKK"),
    4: (".KKKKKKKKKKK.",        # SAUVER : le carnet du jeu
        "KbbKBBBBBBBBK",
        "KWbKBWWWWWBBK",
        "KbbKBWKKKWBBK",
        "KWbKBWWWWWBBK",
        "KbbKBWKKKWBBK",
        "KWbKBWWWWWBBK",
        "KbbKBWKKWWBBK",
        "KWbKBWWWWWBBK",
        "KbbKBBBBBBBBK",
        ".KKKKKKKKKKK."),
    5: (".........KKK.",        # OPTIONS : la cle du jeu
        "........KGGK.",
        ".......KGGK..",
        ".......KGGK.K",
        ".......KGGGKK",
        "......KGGGGGK",
        ".....KGGGGGK.",
        "....KGGGKKK..",
        "...KGGGK.....",
        "..KGGGK......",
        ".KGGGK.......",
        ".KGGK........",
        "..KK........."),
    8: (".KK..........",        # RETIRE
        ".KRKK........",
        ".KRRRKK......",
        ".KRRRRRKK....",
        ".KRRRRRRRKK..",
        ".KRRRRRRRRRK.",
        ".KRRRRRRrrK..",
        ".KRRRrrrKK...",
        ".KrrrKK......",
        ".KKK.........",
        ".KK..........",
        ".KK..........",
        "KKKK........."),
    11: (".........K...",       # POKEGEAR
         "........KRK..",
         ".........K...",
         "..........K..",
         "KKKKKKKKKKKKK",
         "KGGGGGGGGGGGK",
         "KGKKKKKKKKKGK",
         "KGKBBBBBBBKGK",
         "KGKBWWWWWBKGK",
         "KGKBBBBBBBKGK",
         "KGKKKKKKKKKGK",
         "KGGKGGGGGGGGK",
         "KKKKKKKKKKKKK"),
}


def build_theme(themes) -> dict:
    """La bande des invites reste celle de HeartGold : seuls les panneaux changent."""
    from_hex = themes.from_hex
    ink = from_hex("#303038")
    paper = from_hex("#fbf4e2")
    shared = {themes.BORDER: from_hex("#2f9c8f"), themes.BORDER_DK: from_hex("#1f4f5a"),
              BORDER_LIGHT: from_hex("#bfe8d8"), CORNER: paper,
              **{index: from_hex(value) for index, value in COLOURS.items()}}
    normal = {0: 0, themes.FG: ink, themes.SHADOW: from_hex("#b8b0a0"),
              themes.PAPER: paper, **shared}
    selected = {0: 0, themes.FG: ink, themes.SHADOW: from_hex("#b87818"),
                themes.PAPER: from_hex("#f0b030"), **shared}
    return {"label": "Crossover x2", "band": themes.THEMES[BASE_THEME]["band"],
            "panel": (normal, selected)}


def stamp(labels, canvas, art) -> None:
    """Pose une icone, centree en hauteur, a gauche du texte."""
    if len(art) > ICON_HEIGHT or any(len(row) > ICON_WIDTH for row in art):
        raise labels.LabelError("l'icone depasse sa place")
    top = (len(canvas) - len(art)) // 2
    for y, row in enumerate(art):
        for x, key in enumerate(row):
            if key == ".":
                continue
            if key not in ICON_KEYS:
                raise labels.LabelError(f"couleur d'icone inconnue : {key!r}")
            canvas[top + y][ICON_X + x] = ICON_KEYS[key]


def menu_strip(labels, font, codes, width, height, art=None):
    """Une bande du menu X : l'icone, le mot aligne a gauche, les coins de la pastille."""
    if labels.NEWLINE in codes:
        raise labels.LabelError("une entree du menu X tient sur une ligne")
    if labels._text_width(font, codes) > width - TEXT_X - RIGHT_MARGIN:
        raise labels.LabelError("le mot ne laisse pas de marge a droite")
    canvas = [[labels.PAPER] * width for _ in range(height)]
    x = TEXT_X
    top = (height - labels.ROW_H) // 2
    for code in codes:
        glyph, glyph_width = font.glyph(code), font.width(code)
        for gy in range(labels.ROW_H):
            for gx in range(glyph_width):
                if glyph[gy][gx] != labels.PAPER:
                    canvas[top + gy][x + gx] = glyph[gy][gx]
        x += glyph_width
    if art:
        stamp(labels, canvas, art)
    for px, py in CORNER_PIXELS:
        canvas[py][px] = canvas[py][width - 1 - px] = CORNER
        canvas[height - 1 - py][px] = canvas[height - 1 - py][width - 1 - px] = CORNER
    return canvas


def strip_for(labels, font, codes, width, height, action):
    if action == EXIT_ACTION:
        return [[labels.PAPER] * width for _ in range(height)]
    return menu_strip(labels, font, codes, width, height, ICONS.get(action))


def check_exit(labels, entries, record, plans) -> None:
    """Vider EXIT n'est sur que si rien ne l'affiche : sinon, la conversion s'arrete."""
    slots = [slot for slot, (action, _codes) in enumerate(entries) if action == EXIT_ACTION]
    if slots != [EXIT_SLOT]:
        raise labels.LabelError(f"la bande EXIT n'est pas a l'index {EXIT_SLOT} : {slots}")
    cells = record[CELL_LABEL_OFFSET:CELL_LABEL_OFFSET + labels.SM_CELLS]
    if EXIT_SLOT in plans or EXIT_SLOT in cells:
        raise labels.LabelError("la bande EXIT est utilisee par une disposition")


@contextlib.contextmanager
def applied(labels, themes):
    """La couche, le temps d'une conversion : l'amont retrouve toujours son etat.

    `_render_strip` n'est remplacee que pendant `_startmenu` : les listes gardent
    leurs bandes. Les garde-fous amont restent actifs, un depassement n'est pas masque.
    """
    if THEME_NAME in themes.THEMES:
        raise ValueError(f"le theme {THEME_NAME} existe deja")
    upstream_startmenu, upstream_frame = labels._startmenu, labels._frame_tile
    upstream_strip, upstream_width = labels._render_strip, labels._startmenu_cell_w

    def cell_width(font, entries):
        if upstream_width(font, entries) > CELL_WIDTH:
            raise labels.LabelError(f"le mot le plus long depasse {CELL_WIDTH} tuiles")
        return CELL_WIDTH

    def startmenu(font, archive, off, layouts_ok=True):
        entries = labels._startmenu_labels(archive)
        actions = {tuple(codes): action for action, codes in entries}
        if len(actions) != len(entries):
            raise labels.LabelError("deux entrees du menu X ont le meme texte")
        labels._render_strip = lambda f, codes, w, h: strip_for(
            labels, f, codes, w, h, actions.get(tuple(codes)))
        try:
            record, payload, plans = upstream_startmenu(font, archive, off, layouts_ok)
        finally:
            labels._render_strip = upstream_strip
        check_exit(labels, entries, record, plans)
        return record, payload, plans

    themes.THEMES[THEME_NAME] = build_theme(themes)
    labels._startmenu, labels._startmenu_cell_w = startmenu, cell_width
    labels._frame_tile = lambda **shape: crossover.frame_tile(labels, **shape)
    try:
        yield THEME_NAME
    finally:
        labels._startmenu, labels._frame_tile = upstream_startmenu, upstream_frame
        labels._startmenu_cell_w = upstream_width
        del themes.THEMES[THEME_NAME]
