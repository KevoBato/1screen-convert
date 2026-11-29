# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Le menu X GBA compact en 160 x 80 px : meme rendu, une tuile de plus par cellule.

Variante de comparaison avec les 144 px de `gba_compact` : le rendu, les couleurs et les
garde-fous sont les siens, seule la largeur change.
"""

from __future__ import annotations

from . import gba_compact

NAME = "gba-compact-160"
THEME_NAME = "osc-gba-compact-160"
CELL_WIDTH = 9                  # tuiles : 160 x 80 px avec le cadre


def applied(labels, themes):
    return gba_compact.layer(labels, themes, THEME_NAME, CELL_WIDTH)
