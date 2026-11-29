# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Couches visuelles : ce que l'on change de l'interface, en donnees seules.

Une couche n'ecrit aucun fichier et ne touche ni au code resident ni a la copie
amont. Le profil de reference n'en utilise aucune : sa sortie reste identique.
"""

from __future__ import annotations

from . import crossover, crossover_x2, gba_compact, gba_compact_160, gba_compact_battle, gba_compact_grid

LAYERS = {crossover.NAME: crossover, crossover_x2.NAME: crossover_x2,
          gba_compact.NAME: gba_compact, gba_compact_160.NAME: gba_compact_160,
          gba_compact_battle.NAME: gba_compact_battle, gba_compact_grid.NAME: gba_compact_grid}


def get_layer(name: str):
    return LAYERS.get(name)
