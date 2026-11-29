# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Le menu X de x5, et un menu de combat GBA compact : deux colonnes, deux lignes, un curseur.

Le hook ne sait que changer le papier (index 15) en bande (index 12) dans un rectangle. La
palette du combat a un second blanc, l'index 11 : les coins du rectangle du curseur y sont
peints, seul le triangle reste en index 15, et la bande ne colore que lui. Aucune image en
plus : les 4 curseurs sont deja dans l'image simple, invisibles.

La bande est sombre, comme le curseur de x5 : une bande pleine rendrait le texte illisible.
Les Oui/Non, les questions du Pr Chen et le choix du genre sont donc soulignes. La couleur
est une valeur unique du hook, ils la prennent tous.

Cette grille n'a de sens qu'avec le correctif de navigation de `adapters/hgss_code.py`.
"""

from __future__ import annotations

import contextlib

from . import crossover, gba_compact, gba_compact_160

NAME = "gba-compact-grid"
THEME_NAME = "osc-gba-compact-grid"

BAND = "#303038"
SPARE_WHITE = 11                # index de la palette 11, identique au papier
CURSOR_X = (2, 59)
TEXT_X = (9, 66)
TEXT_LIMIT = (45, 46)           # px : le mot s'arrete avant le separateur ou le bord
SEPARATOR_X = 55
SEPARATOR_ROWS = range(2, 30)
UNDERLINE_H = 2
# Ligne du mot -> haut du trait. Le Q d'ATTAQUE descend au rang 13, le Ç de GARCON au rang 14.
YES_NO_TOP = {0: 15, 16: 30}
ROW_CHOICE_TOP = {0: 16}


def cursor_top(labels) -> int:
    return (labels.ROW_H - crossover.CURSOR_HEIGHT) // 2


def triangle(rect) -> set:
    """Les pixels du curseur de x5, dans son rectangle."""
    x, y, width, height = rect
    return {(x + step, row) for step in range(width) for row in range(y + step, y + height - step)}


def place(labels, font, codes, column, line):
    """Un mot dans sa case. Trop large, il est refuse : rien n'est coupe."""
    if labels._text_width(font, codes) > TEXT_LIMIT[column]:
        raise labels.LabelError(f"le mot depasse les {TEXT_LIMIT[column]} px de sa colonne")
    y = line * labels.ROW_H
    rect = (CURSOR_X[column], y + cursor_top(labels), crossover.CURSOR_WIDTH, crossover.CURSOR_HEIGHT)
    return (TEXT_X[column], y, codes, rect)


def grid(labels, font, words):
    """Ordre des commandes conserve : haut gauche, haut droite, bas gauche, bas droite."""
    return [place(labels, font, codes, index % 2, index // 2) for index, codes in enumerate(words)]


def sparse(labels, font, top, run=None):
    """Parc et rival : une seule colonne. Le mot du bas garde l'image 3, celle que le hook choisit."""
    empty = (0, labels.ROW_H, [], (0, labels.ROW_H, 0, 0))
    bottom = empty if run is None else place(labels, font, run, 0, 1)
    return [place(labels, font, top, 0, 0), empty, empty, bottom]


def underlined(labels, font, placed, tops):
    return [(x, y, codes, (x, tops[y], labels._text_width(font, codes), UNDERLINE_H))
            for x, y, codes, _rect in placed]


def carve(labels, canvas, rect):
    """Peint les coins du rectangle en second blanc : la bande ne les touchera pas."""
    x0, y0, width, height = rect
    shape = triangle(rect)
    for y in range(y0, y0 + height):
        for x in range(x0, x0 + width):
            if canvas[y][x] != labels.PAPER:
                raise labels.LabelError("un mot deborde sur le curseur")
            if (x, y) not in shape:
                canvas[y][x] = SPARE_WHITE


def decorate(labels, canvas, placed):
    words = [item for item in placed if item[2]]
    if any(rect[0] == CURSOR_X[1] for _x, _y, _codes, rect in words):
        for y in SEPARATOR_ROWS:
            canvas[y][SEPARATOR_X] = labels.SHADOW
    for _x, _y, _codes, rect in words:
        carve(labels, canvas, rect)


@contextlib.contextmanager
def applied(labels, themes):
    upstream_layout, upstream_sparse = labels._layout, labels._layout_sparse
    upstream_yesno, upstream_row = labels._layout_yesno, labels._layout_row
    upstream_render = labels._render

    def render(font, placed, selected, width=labels.CELL_W, invert=False):
        if width != labels.CELL_W:              # seul le menu de commandes a cette largeur
            return upstream_render(font, placed, selected, width, invert)
        canvas = upstream_render(font, placed, None, width, invert)
        decorate(labels, canvas, placed)
        return canvas if selected is None else labels._band(canvas, placed[selected][3])

    with gba_compact.layer(labels, themes, THEME_NAME, gba_compact_160.CELL_WIDTH) as name:
        themes.THEMES[name]["band"] = themes.from_hex(BAND)
        labels._layout = lambda font, words: grid(labels, font, words)
        labels._layout_sparse = lambda font, top, run=None: sparse(labels, font, top, run)
        labels._layout_yesno = lambda font, choices: underlined(
            labels, font, upstream_yesno(font, choices), YES_NO_TOP)
        labels._layout_row = lambda font, items, cell_w: underlined(
            labels, font, upstream_row(font, items, cell_w), ROW_CHOICE_TOP)
        labels._render = render
        try:
            yield name
        finally:
            labels._layout, labels._layout_sparse = upstream_layout, upstream_sparse
            labels._layout_yesno, labels._layout_row = upstream_yesno, upstream_row
            labels._render = upstream_render
