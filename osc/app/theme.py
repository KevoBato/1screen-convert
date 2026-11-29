# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Jetons visuels de l'interface moderne, direction « Charniere » (DESIGN-SYSTEM.md du lot de la mission).

Idee : la fenetre est une console DS depliee a plat. Une charniere horizontale traverse toute la largeur ;
au-dessus, ce que vous donnez (la ROM, la sortie) ; au-dessous, ce que vous obtenez (destination, controles,
resultat). La charniere porte la progression : un cran par controle reel du moteur.

Polices : seulement celles livrees avec Windows (aucune police embarquee ni redistribuee). Repli automatique
si une famille manque.
"""

from __future__ import annotations

COLORS = {
    "bezel": "#03061a",        # revue 2 : plus sombre, les deux ecrans se detachent        # cadre de la console : entoure les deux « ecrans »
    "ground": "#0d1630",       # moitie haute : ce que vous donnez
    "deep": "#08102a",         # moitie basse : ce que vous obtenez
    "panel": "#13204a",        # champs, boutons secondaires, sortie choisie
    "panel_hover": "#1a2a5c",
    "signal_hover": "#ffe07a",
    "row_hover": "#111d42",
    "line": "#2a3c72",         # contours, rails
    "hinge_top": "#16245a",
    "hinge_bottom": "#0b1536",
    "track": "#0a1330",
    "notch_empty": "#1b2a5c",  # cran vide « grave » : visible au repos (revues 1 et 2)
    "notch_line": "#5a70b8",
    "notch_light": "#2c3f7a",
    "ink1": "#eef2ff",
    "ink2": "#b3bfe6",
    "ink3": "#8a97c6",         # >= 4.5:1 sur ground et deep (mesure dans les tests)
    "signal": "#ffd23f",       # action principale et controles reussis (crans ET liste : un seul systeme)
    "focus": "#8fb0ff",        # anneau de focus clavier, distinct de la selection et de la progression
    "select": "#eef2ff",       # contour de la sortie choisie (jamais le jaune de la progression)       # selection, focus, action principale, progression
    "signal_ink": "#2a2000",
    "caution": "#ffa766",      # « Experimentale » : avertissement, jamais une selection
    "ok": "#7fe0b0",           # controle reussi (avec une coche : jamais la couleur seule)
    "error": "#ff8a8a",        # echec (avec une croix)
    "disabled_bg": "#121b3a",
    "disabled_ink": "#6f7aa6",
}

FONT_FAMILIES = {
    "display": ("Bahnschrift SemiBold Condensed", "Bahnschrift", "Segoe UI Semibold", "Arial"),
    "label": ("Bahnschrift SemiBold SemiConden", "Bahnschrift", "Segoe UI Semibold", "Arial"),
    "text": ("Segoe UI Variable Text", "Segoe UI", "Arial"),
    "text_semibold": ("Segoe UI Variable Text Semibold", "Segoe UI Semibold", "Segoe UI", "Arial"),
    "mono": ("Cascadia Mono", "Consolas", "Courier New"),
    "icons": ("Segoe Fluent Icons", "Segoe MDL2 Assets"),
}

# Tailles en points (Tk convertit selon le DPI reel) : 6 tailles au plus.
SIZES = {"hero": 22, "title": 13, "body": 10, "small": 9, "button": 11, "mono": 9}
# Densite compacte (ecran 1366 x 768, ou 125-150 % sur 1920 x 1080) : petits textes inchanges (lisibilite).
SIZES_COMPACT = {"hero": 18, "title": 11, "body": 9, "small": 9, "button": 10, "mono": 9}
COMPACT_BELOW = 730           # hauteur client logique (px a 96 dpi) sous laquelle la densite compacte s'applique

# Glyphes d'icones de Segoe Fluent Icons / MDL2 (polices systeme ; aucune image embarquee).
ICONS = {"open": "", "folder": "", "info": "", "check": "", "cross": "",
         "warning": "", "back": "", "play": "", "stop": "", "drop": ""}

MIN_SIZE = (940, 600)
START_SIZE = (1160, 780)
CHROME = (16, 39)            # bordures et barre de titre de Windows, en px logiques


def fit_window(work_w: int, work_h: int, scale: float) -> tuple[int, int, int, int]:
    """Taille de depart et taille minimale (px physiques) qui tiennent dans la zone utile de l'ecran.

    La fenetre ne depasse jamais la zone utile (barre des taches exclue) ; la taille minimale ne depasse jamais la
    taille de depart. Exemples : 1366 x 768 a 100 % -> zone 1366 x 720 ; 1920 x 1080 a 150 % -> 1920 x 1008."""
    cw, ch = (int(round(v * scale)) for v in CHROME)
    start_w = max(1, min(int(START_SIZE[0] * scale), work_w - cw))
    start_h = max(1, min(int(START_SIZE[1] * scale), work_h - ch))
    min_w = min(int(MIN_SIZE[0] * scale), start_w)
    min_h = min(int(MIN_SIZE[1] * scale), start_h)
    return start_w, start_h, min_w, min_h


def pick(families, available) -> str:
    """Premiere famille disponible (comparaison insensible a la casse), sinon la derniere de la liste."""
    lower = {name.lower(): name for name in available}
    for family in families:
        if family.lower() in lower:
            return lower[family.lower()]
    return families[-1]


def contrast(fg: str, bg: str) -> float:
    """Rapport de contraste WCAG 2.x entre deux couleurs #rrggbb."""
    def lum(hex_color):
        rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        rgb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    a, b = sorted((lum(fg), lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)
