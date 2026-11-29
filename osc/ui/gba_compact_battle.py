# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Le menu X de x5, et un menu de combat accorde : bande bleue, selection soulignee.

Le hook sait deja rebondir un rectangle quelconque : il change le papier en bande a
l'interieur, et rien d'autre. Les rectangles sont des donnees du blob, un trait de 2 px
sous le mot y tient donc a la place du fond plein. Les mots gardent leur place, le hook
et la navigation n'en savent rien.

Seuls `_layout` et `_layout_sparse` sont soulignes : les Oui/Non, les questions du Pr Chen
et le choix du genre gardent leur bande pleine. La couleur, elle, est une valeur unique
du hook : elle change aussi sur ces ecrans.
"""

from __future__ import annotations

import contextlib

from . import gba_compact, gba_compact_160

NAME = "gba-compact-battle"
THEME_NAME = "osc-gba-compact-battle"

BAND = "#a0b8e8"
# Ligne du mot -> haut du trait. La queue du Q d'ATTAQUE descend d'un rang en haut ; en bas,
# les mots s'arretent plus tot et le cadre ne laisse pas plus de place.
UNDERLINE_TOP = {0: 15, 16: 30}
UNDERLINE_H = 2


def underlined(labels, font, placed):
    """Chaque rectangle devient un trait sous son mot. Une case vide le reste."""
    out = []
    for x, y, codes, rect in placed:
        if codes:
            rect = (x, UNDERLINE_TOP[y], labels._text_width(font, codes), UNDERLINE_H)
        out.append((x, y, codes, rect))
    return out


@contextlib.contextmanager
def applied(labels, themes):
    upstream_layout, upstream_sparse = labels._layout, labels._layout_sparse
    with gba_compact.layer(labels, themes, THEME_NAME, gba_compact_160.CELL_WIDTH) as name:
        themes.THEMES[name]["band"] = themes.from_hex(BAND)
        labels._layout = lambda font, words: underlined(labels, font, upstream_layout(font, words))
        labels._layout_sparse = lambda font, top, run=None: underlined(
            labels, font, upstream_sparse(font, top, run))
        try:
            yield name
        finally:
            labels._layout, labels._layout_sparse = upstream_layout, upstream_sparse
