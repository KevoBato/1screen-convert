# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Ressources propres a HeartGold FR : ce que l'adaptateur neutralise, en donnees seules.

Chaque membre est lie a son empreinte : une autre ROM, meme proche, est refusee.
"""

from __future__ import annotations

from .. import resources

MENU_ARCHIVE = "a/0/1/4"
MENU_MEMBERS = 78
XMENU_TILES = 12             # conservees : le panneau se place apres ces 130 tuiles
XMENU_SCREEN = 13            # carte du fond de la bande basse, couche MAIN_3
XMENU_ARROW_TILES = 64       # tuiles du sprite de la fleche

XMENU_NO_BAND = "xmenu-no-band"

RESOURCE_SETS = {
    XMENU_NO_BAND: resources.ResourceSet(
        path=MENU_ARCHIVE,
        members=MENU_MEMBERS,
        edits=(
            resources.MemberEdit(
                XMENU_SCREEN,
                "d4e01f1489a291e5b9adb3760cee08d4905408eb20cb8bdc532265b23d78e980",
                resources.clear_screen),
            resources.MemberEdit(
                XMENU_ARROW_TILES,
                "206dfd00fba679ed5f60365894abc01eefa859975867e41b77daf3b3e4ac0742",
                resources.clear_tiles),
        ),
        checks=(
            resources.MemberCheck(
                XMENU_TILES,
                "14d39c7c63a901540bb08d8f952036162d91e75aee4369828c8b265f6a9ba53c",
                resources.require_blank_first_tile),
        ),
    ),
}
