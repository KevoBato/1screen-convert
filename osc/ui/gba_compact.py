# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Menu X GBA compact : deux colonnes de texte, un curseur, aucun pictogramme.

Le texte, le curseur et le cadre sont ceux de crossover-x1, deja joues sur A0 et D0 :
seules les couleurs changent, et la largeur des cellules est fixee a 8 tuiles. Tout passe
par le blob de libelles, le hook n'en sait rien. La grille, l'ordre et les cases vides
restent ceux du jeu : une action absente laisse sa case vide.

La bande QUITTER reste a son index, comme dans x1 : aucune disposition ne l'affiche.
Le cadre et les palettes sont partages avec les panneaux Boutique et PC. Leurs listes
n'ont pas de curseur : la selection doit y rester visible par le papier seul.
"""

from __future__ import annotations

import contextlib

from . import crossover

NAME = "gba-compact"
THEME_NAME = "osc-gba-compact"
BASE_THEME = crossover.BASE_THEME

CELL_WIDTH = 8                  # tuiles : 144 x 80 px avec le cadre


def build_theme(themes) -> dict:
    """La bande des invites reste celle de HeartGold : seuls les panneaux changent."""
    from_hex = themes.from_hex
    ink = from_hex("#303038")
    paper = from_hex("#f8f8f8")
    frame = {themes.BORDER: from_hex("#5870a8"), themes.BORDER_DK: from_hex("#283860"),
             crossover.BORDER_LIGHT: from_hex("#b8c8e8")}
    normal = {0: 0, themes.FG: ink, themes.SHADOW: from_hex("#b8b8c0"),
              themes.PAPER: paper, crossover.CURSOR: paper, **frame}
    selected = {0: 0, themes.FG: ink, themes.SHADOW: from_hex("#a0a8c0"),
                themes.PAPER: from_hex("#c8d8f0"), crossover.CURSOR: ink, **frame}
    return {"label": "GBA compact", "band": themes.THEMES[BASE_THEME]["band"],
            "panel": (normal, selected)}


def applied(labels, themes):
    return layer(labels, themes, THEME_NAME, CELL_WIDTH)


@contextlib.contextmanager
def layer(labels, themes, theme_name, cells):
    """La couche, le temps d'une conversion : l'amont retrouve toujours son etat.

    `_render_strip` n'est remplacee que pendant `_startmenu` : les listes gardent
    leurs bandes. Les garde-fous amont restent actifs, un depassement n'est pas masque.
    """
    if theme_name in themes.THEMES:
        raise ValueError(f"le theme {theme_name} existe deja")
    upstream_startmenu, upstream_frame = labels._startmenu, labels._frame_tile
    upstream_strip, upstream_width = labels._render_strip, labels._startmenu_cell_w

    def cell_width(font, entries):
        if upstream_width(font, entries) > cells:
            raise labels.LabelError(f"le mot le plus long depasse {cells} tuiles")
        return cells

    def startmenu(font, archive, off, layouts_ok=True):
        labels._render_strip = lambda f, codes, w, h: crossover.menu_strip(labels, f, codes, w, h)
        try:
            return upstream_startmenu(font, archive, off, layouts_ok)
        finally:
            labels._render_strip = upstream_strip

    themes.THEMES[theme_name] = build_theme(themes)
    labels._startmenu, labels._startmenu_cell_w = startmenu, cell_width
    labels._frame_tile = lambda **shape: crossover.frame_tile(labels, **shape)
    try:
        yield theme_name
    finally:
        labels._startmenu, labels._frame_tile = upstream_startmenu, upstream_frame
        labels._startmenu_cell_w = upstream_width
        del themes.THEMES[theme_name]
