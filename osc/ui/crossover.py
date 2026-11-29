# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Menu X crossover : un cadre, un curseur, un texte aligne, et rien d'autre.

Tout passe par le blob de libelles, que le hook copie sans le comprendre. Il n'y a
donc aucune instruction ARM de plus : le curseur existe dans chaque bande de texte
avec un index de couleur que la palette normale peint comme le papier, et que la
palette de surbrillance peint comme l'encre. Le hook echange deja ces deux palettes.

Tuiles et palettes sont dessinees ici : rien ne vient d'une autre ROM. Le cadre et les
palettes sont partages avec les panneaux Boutique et PC, dont les bandes restent
celles de l'amont : la selection y reste visible grace au papier de surbrillance.
"""

from __future__ import annotations

import contextlib

NAME = "crossover-x1"
THEME_NAME = "osc-crossover-x1"
BASE_THEME = "heartgold"

# Index libres dans les palettes amont : 1, 2, 3, 4 et 15 sont pris.
CURSOR = 5
BORDER_LIGHT = 6

CURSOR_X = 2
CURSOR_WIDTH = 5
CURSOR_HEIGHT = 9
TEXT_X = 9                      # le mot le plus long du profil tient juste dans 64 px


def build_theme(themes) -> dict:
    """La bande des invites reste celle de HeartGold : seuls les panneaux changent."""
    from_hex = themes.from_hex
    ink = from_hex("#303038")
    paper = themes.bgr555(31, 30, 28)
    frame = {themes.BORDER: from_hex("#c8912f"), themes.BORDER_DK: from_hex("#2c3850"),
             BORDER_LIGHT: from_hex("#f8e0a8")}
    normal = {0: 0, themes.FG: ink, themes.SHADOW: from_hex("#b8b0a0"),
              themes.PAPER: paper, CURSOR: paper, **frame}
    selected = {0: 0, themes.FG: ink, themes.SHADOW: from_hex("#d8b878"),
                themes.PAPER: from_hex("#fbe4b0"), CURSOR: ink, **frame}
    return {"label": "Crossover", "band": themes.THEMES[BASE_THEME]["band"],
            "panel": (normal, selected)}


def frame_tile(labels, top=False, bottom=False, left=False, right=False):
    """Une tuile du cadre : trois teintes vers l'interieur, angles arrondis.

    L'index 0 laisse voir le monde derriere l'angle.
    """
    shades = {0: labels.BORDER_DK, 1: labels.BORDER, 2: BORDER_LIGHT}
    px = [[labels.PAPER] * 8 for _ in range(8)]
    for y in range(8):
        for x in range(8):
            edges = []
            if top:
                edges.append(y)
            if bottom:
                edges.append(7 - y)
            if left:
                edges.append(x)
            if right:
                edges.append(7 - x)
            if not edges:
                continue
            if min(edges) in shades:
                px[y][x] = shades[min(edges)]
            if len(edges) == 2 and sum(edges) == 0:
                px[y][x] = 0
            elif len(edges) == 2 and sum(edges) <= 2:
                px[y][x] = labels.BORDER_DK
    return px


def menu_strip(labels, font, codes, width, height):
    """Une bande du menu X : le curseur, puis le mot aligne a gauche."""
    if labels.NEWLINE in codes:
        raise labels.LabelError("une entree du menu X tient sur une ligne")
    if labels._text_width(font, codes) > width - TEXT_X:
        raise labels.LabelError("le mot ne laisse pas de place au curseur")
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
    first = (height - CURSOR_HEIGHT) // 2
    for step in range(CURSOR_WIDTH):
        for y in range(first + step, first + CURSOR_HEIGHT - step):
            canvas[y][CURSOR_X + step] = CURSOR
    return canvas


@contextlib.contextmanager
def applied(labels, themes):
    """La couche, le temps d'une conversion : l'amont retrouve toujours son etat.

    `_render_strip` n'est remplacee que pendant `_startmenu` : les listes gardent
    leurs bandes. Les garde-fous amont restent actifs, un depassement n'est pas masque.
    """
    if THEME_NAME in themes.THEMES:
        raise ValueError(f"le theme {THEME_NAME} existe deja")
    upstream_startmenu, upstream_frame = labels._startmenu, labels._frame_tile
    upstream_strip = labels._render_strip

    def startmenu(font, archive, off, layouts_ok=True):
        labels._render_strip = lambda f, codes, w, h: menu_strip(labels, f, codes, w, h)
        try:
            return upstream_startmenu(font, archive, off, layouts_ok)
        finally:
            labels._render_strip = upstream_strip

    themes.THEMES[THEME_NAME] = build_theme(themes)
    labels._startmenu = startmenu
    labels._frame_tile = lambda **shape: frame_tile(labels, **shape)
    try:
        yield THEME_NAME
    finally:
        labels._startmenu, labels._frame_tile = upstream_startmenu, upstream_frame
        del themes.THEMES[THEME_NAME]
