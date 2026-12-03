# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Direction artistique de Platine pour la barre de combat du haut (choix de l'utilisateur, 2026-12-03 : variante 2
des maquettes « Platine », rc5/mockups/src/variantes_autres.py, combo(PTRef(lit=True))).

Dessin OSC original en formes simples, d'apres l'ecran du bas d'origine de Platine : fond vert vif a cercles,
touches en relief (contour sombre, bandeau clair en haut, levre foncee en bas), etiquette creme a encre gris fonce,
gros crochets rouges hors de la touche choisie ; barre opaque, disposition de 48 px (y 144-191).

  * menu de commandes : message du jeu dans un panneau blanc a gauche, 4 touches 2 x 2 a droite (couleur de la
    commande, libelle blanc) ; la touche choisie s'eclaircit et prend les crochets rouges ;
  * page des attaques : 4 touches pleine largeur (cadre de la couleur du type, nom en encre sombre sur l'etiquette
    creme) ; badge de type et PP de l'attaque choisie dans l'onglet creme au-dessus de la barre (touche L =
    details), plus de boite a droite ; ANNULER choisi : son libelle dans l'onglet.

Memes mecanismes que gen4_bar / gen4_wide (zone rangees 16-23, palettes 8, 9, 12-15, sprites du bas recopies) :
seuls l'art, les rectangles, les encres et les couleurs changent (gen4_bar.DA). Les autres jeux Gen 4 (HeartGold /
SoulSilver) gardent le dessin OSC.
"""
from __future__ import annotations

from . import attack_bar as ab
from . import labels, oscfont

W, Y0, H = 256, 144, 48
REGION_ROW0 = ab.REGION_ROW0
REGION_Y = REGION_ROW0 * 8
SLOTS = 32 * ab.REGION_ROWS
PAL_BADGE, PAL_FRAME, PAL_PILL0 = 8, 9, 12                  # palettes Gen 4 (gen4_bar)

# index de la rangee de base (palette du cadre, des touches et du badge vide ; memes numeros que attack_bar pour
# les recopies et le panneau de details : I_DARK texte et contours, I_PANEL fond, I_KEY ombre)
I_DARK, I_GREEN, I_HL, I_OCHRE, I_WHITE, I_CREAM, I_INK, I_INK_SH = range(1, 9)
I_RING = 15
# index propres a une touche (palettes 12-15) : etiquette, levre, face, bandeau, crochets
I_LABEL, I_LIP, I_FACE, I_TOP, I_MARK, I_MARK2 = range(9, 15)
assert (I_LABEL, I_LIP, I_FACE, I_TOP, I_MARK, I_MARK2) == (ab.I_OUTLINE, ab.I_SHADE, ab.I_FILL, ab.I_HI, ab.I_CUR,
                                                             ab.I_CUROUT)


def hx(h: str) -> int:
    return ab.bgr(h)


BLACK, WHITE = 0, 0x7FFF
EDGE, GREEN, HL, RING = hx("#303030"), hx("#69d371"), hx("#b8f0b8"), hx("#71aa71")
CREAM, CREAM_LIT, OCHRE = hx("#f3ebaa"), hx("#fff8d0"), hx("#e3d369")
INK, INK_SH, PAPER, PAPER_LINE = hx("#383838"), hx("#d8cc88"), hx("#f8f8f8"), hx("#c8c8d0")
RED = hx("#f00000")
EMPTY = hx("#616169")                                       # touche sans attaque (enfoncee, sans etiquette)
COMMAND_COLOURS = (hx("#e04848"), hx("#f0a030"), hx("#50b050"), hx("#3c84e0"))   # ATTAQUE SAC POKeMON FUITE
COLOURS = {I_DARK: EDGE, I_GREEN: GREEN, I_HL: HL, I_OCHRE: OCHRE, I_WHITE: PAPER, I_CREAM: CREAM, I_INK: INK,
           I_INK_SH: INK_SH, I_RING: RING}


def lt(c, f):
    return ab.mix(c, WHITE, int(round(f * 256)))


def dk(c, f):
    return ab.mix(c, BLACK, int(round(f * 256)))


# ------------------------------------------------------------------------------------------------ geometrie
KEY_H = 18
MOVE_KEYS = ((6, 148), (130, 148), (6, 170), (130, 170))
MOVE_W = 120
PILLS = tuple((x, y - Y0) for x, y in MOVE_KEYS)            # coin relatif a la barre (comme attack_bar.PILLS)
CMD_KEYS = ((130, 148), (194, 148), (130, 170), (194, 170))
CMD_W = 58
PANEL = (4, 148, 120, 40)                                   # panneau du message (zone du jeu : x 8-119, y 152-183)
ZONE = (1, 14, 19, 22)                                      # colonnes, rangees de la zone de texte du jeu
TAB = (4, 128, 116, 17)                                     # onglet : x, y, largeur, hauteur (ouvert sur la barre)
KEY = (10, 131)                                             # touche L 10 x 10
BADGE = (24, 128)                                           # badge 32 x 16 : cases 3-6, rangees 16-17
PP_RECT = (60, 129, 56, 15)                                 # PP du jeu centres a droite du badge
CANCEL_RECT = (22, 129, 94, 15)                             # libelle ANNULER (choisi) dans l'onglet
TAB_WINDOW = ((TAB[0] << 8 | TAB[0] + TAB[2]), (TAB[1] << 8 | Y0))
LABEL_W = CMD_W - 6


def badge_slots():
    x0, y0 = BADGE
    return [((y0 - REGION_Y) // 8 + ty) * 32 + x0 // 8 + tx for ty in range(2) for tx in range(4)]


# ------------------------------------------------------------------------------------------------ formes
rounded, edge = ab.rounded, ab.edge


def ring(x, y):
    for cx, cy, r in ((128, 250, 70), (128, 250, 92)):
        d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
        if r - 3 <= d <= r + 1:
            return True
    return False


def frame(px):
    """Fond de la barre (y 144-191) : vert a cercles, filet sombre puis clair en haut, filet sombre en bas."""
    for y in range(Y0, Y0 + H):
        for x in range(W):
            px[(x, y)] = (-1, I_RING if ring(x, y) else I_GREEN)
    for x in range(W):
        px[(x, Y0)] = (-1, I_DARK)
        px[(x, Y0 + 1)] = (-1, I_HL)
        px[(x, Y0 + H - 1)] = (-1, I_DARK)


def keycap(px, x0, y0, w, group, label=True):
    """Touche : contour sombre, bandeau clair (2 px), face, levre foncee (3 px) ; etiquette creme bordee de la
    levre (attaques)."""
    s = rounded(x0, y0, w, KEY_H, 2)
    for (x, y) in s:
        j = y - y0
        px[(x, y)] = (group, I_TOP if j <= 2 else (I_LIP if j >= KEY_H - 4 else I_FACE))
    for p in edge(s):
        px[p] = (group, I_DARK)
    if label:
        lab = rounded(x0 + 4, y0 + 2, w - 8, KEY_H - 5, 1)
        for p in lab:
            px[p] = (group, I_LABEL)
        for p in edge(lab):
            px[p] = (group, I_LIP)
    return s


def marks(px, x0, y0, w, group, arm=5, t=2):
    """Crochets aux 4 coins, hors de la touche (sur le fond) : rouges sur la touche choisie, couleur du fond sinon."""
    X0, Y0_, X1, Y1 = x0 - 2, y0 - 2, x0 + w + 1, y0 + KEY_H + 1
    for cx, sx in ((X0, 1), (X1, -1)):
        for cy, sy in ((Y0_, 1), (Y1, -1)):
            for a in range(arm):
                for k in range(t):
                    px[(cx + sx * a, cy + sy * k)] = (group, I_MARK)
                    px[(cx + sx * k, cy + sy * a)] = (group, I_MARK)


def tab(px):
    """Onglet creme au-dessus de la barre, ouvert sur elle : contour sombre, touche L blanche a lettre sombre."""
    x, y, w, h = TAB
    full = rounded(x, y, w, h + 2, 2)
    for p in full:
        if p[1] <= Y0:
            px[p] = (-1, I_CREAM)
    for p in edge(full):
        if p[1] < Y0:
            px[p] = (-1, I_DARK)
    kx, ky = KEY
    key = rounded(kx, ky, 10, 10, 1)
    for p in key:
        px[p] = (-1, I_WHITE)
    for p in edge(key):
        px[p] = (-1, I_DARK)
    for p in {(kx + 3, ky + j) for j in range(2, 8)} | {(kx + i, ky + 7) for i in range(4, 7)}:
        px[p] = (-1, I_INK)


# ------------------------------------------------------------------------------------------------ attaques
def roles():
    """Zone des attaques (rangees 16-23) : (x, y) -> (groupe, index) ; groupe -1 commun, k touche k."""
    px = {}
    frame(px)
    tab(px)
    for k, (x0, y0) in enumerate(MOVE_KEYS):
        keycap(px, x0, y0, MOVE_W, k)
        marks(px, x0, y0, MOVE_W, k)
    return px


def moves_art():
    """(tuiles uniques, entree par case) ; les cases du badge gardent le dessin de l'onglet (palette 8 = rangee de
    base quand aucune attaque n'est choisie) : rien a remplir pour une case vide ou ANNULER."""
    px = roles()
    badge = set(badge_slots())
    uniq, index, slots = [bytes(32)], {bytes(32): 0}, []
    for s in range(SLOTS):
        ty, tx = divmod(s, 32)
        groups = {px[(tx * 8 + x, REGION_Y + ty * 8 + y)][0] for y in range(8) for x in range(8)
                  if (tx * 8 + x, REGION_Y + ty * 8 + y) in px}
        pills = groups - {-1}
        if len(pills) > 1:
            raise ValueError(f"case {s} : deux touches {pills}")
        if s in badge and pills:
            raise ValueError(f"case {s} : badge sur une touche")
        pal = PAL_BADGE if s in badge else (PAL_PILL0 + pills.pop() if pills else PAL_FRAME)
        raw = bytearray(32)
        for y in range(8):
            for x in range(8):
                g_i = px.get((tx * 8 + x, REGION_Y + ty * 8 + y))
                if g_i:
                    raw[y * 4 + x // 2] |= g_i[1] << (4 * (x & 1))
        raw = bytes(raw)
        if raw not in index:
            index[raw] = len(uniq)
            uniq.append(raw)
        slots.append(pal << 12 | index[raw])
    return uniq, slots


def base_row():
    """Rangee de base (cadre, touches, badge vide) : 16 couleurs, 9-14 propres a chaque touche."""
    row = [0] * 16
    for i, c in COLOURS.items():
        row[i] = c
    return row


def key_tones(c: int, selected: bool, empty: bool = False):
    """(etiquette, levre, face, bandeau) d'une touche de couleur c ; choisie : eclaircie, etiquette plus claire ;
    vide : enfoncee, etiquette de la couleur de la face (cachee)."""
    if empty:
        face = lt(c, 0.12) if selected else c
        return face, dk(face, 0.25), face, dk(face, 0.1)
    face = lt(c, 0.2) if selected else c
    return (CREAM_LIT if selected else CREAM), dk(face, 0.4), face, lt(face, 0.45)


CURSOR_ON, CURSOR_OFF = (RED, RED), GREEN


# ------------------------------------------------------------------------------------------------ commandes
def menu_roles(words):
    """Barre des commandes (rangees 18-23) : (x, y) -> (groupe, index) ; groupe -1 = palette 9, 0-3 = touches
    (palette 12 pour la rangee du haut, 9 pour celle du bas) ; zone de texte du jeu = fond du panneau."""
    px = {}
    frame(px)
    s = rounded(*PANEL, 2)
    for p in s:
        px[p] = (-1, I_WHITE)
    for p in edge(s - edge(s)):
        px[p] = (-1, I_PANEL_LINE)
    for p in edge(s):
        px[p] = (-1, I_DARK)
    c0, c1, r0, r1 = ZONE
    zone = {(xx, yy) for yy in range(r0 * 8, r1 * 8 + 8) for xx in range(c0 * 8, c1 * 8 + 8)}
    if not zone <= s - edge(s) - edge(s - edge(s)):
        raise ValueError("zone de texte du jeu hors du panneau")
    for k, (x0, y0) in enumerate(CMD_KEYS):
        keycap(px, x0, y0, CMD_W, k, label=False)
        marks(px, x0, y0, CMD_W, k)
        r = oscfont.fit(words[k], LABEL_W)
        if r is None:
            raise ValueError(f"libelle {words[k]!r} hors police ou trop large")
        glyphs, tw = r
        lx, ly = x0 + (CMD_W - tw) // 2, y0 + labels.TEXT_DY
        for (gx, gy), v in glyphs.items():
            px[(lx + gx, ly + gy)] = (k, I_WHITE if v == oscfont.BODY else I_DARK)
    return px


I_PANEL_LINE = 6                                            # filet interieur du panneau (palette 9)
# index des touches dans les palettes des commandes : (face, bandeau, levre, crochets) ; rangee du haut en
# palette 12, du bas en palette 9 (meme numeros pour la touche de gauche et celle de droite de chaque rangee)
CMD_INDEX = ((7, 8, 9, 10), (11, 12, 13, 14))


def _cmd_index(k, i):
    face, top, lip, mark = CMD_INDEX[k & 1]
    return {I_FACE: face, I_TOP: top, I_LIP: lip, I_MARK: mark}.get(i, i)


def commands_art(lang: str = labels.FR):
    """Art de la page de commandes -> (tampon 256 tuiles, entrees palette << 12 | case) ; zone du message vide."""
    words = labels.commands(lang if lang in labels.COMMANDS else labels.DEFAULT)
    px = menu_roles(words)
    c0, c1, r0, r1 = ZONE
    zone = {(r - REGION_ROW0) * 32 + c for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}
    buf = bytearray(SLOTS * 32)
    slots = [0] * SLOTS
    for s in range(SLOTS):
        ty, tx = divmod(s, 32)
        if s in zone or REGION_ROW0 + ty < 18:
            continue
        keys = {px[(tx * 8 + x, REGION_Y + ty * 8 + y)][0] for y in range(8) for x in range(8)
                if (tx * 8 + x, REGION_Y + ty * 8 + y) in px} - {-1}
        rows = {k >> 1 for k in keys}
        if len(rows) > 1:
            raise ValueError(f"case {s} : deux rangees de touches")
        top = rows == {0}
        for y in range(8):
            for x in range(8):
                g_i = px.get((tx * 8 + x, REGION_Y + ty * 8 + y))
                if g_i:
                    g, i = g_i
                    v = _cmd_index(g, i) if g >= 0 else i
                    buf[s * 32 + y * 4 + x // 2] |= v << (4 * (x & 1))
        slots[s] = (PAL_PILL0 if top else PAL_FRAME) << 12 | s
    return bytes(buf), slots


def commands_palettes(sel):
    """(palette 9, palette 12) de la page de commandes pour le choix `sel` (0 ATTAQUE, 1 SAC, 2 POKeMON, 3 FUITE) :
    touche choisie eclaircie, crochets rouges ; les autres crochets prennent le vert du fond."""
    p9, p12 = base_row(), base_row()
    for p in (p9, p12):
        for i in range(7, 15):
            p[i] = 0
        p[I_WHITE] = PAPER
    p9[I_PANEL_LINE] = PAPER_LINE
    p12[I_PANEL_LINE] = PAPER_LINE
    for k in range(4):
        p = p12 if k < 2 else p9
        face, top, lip, mark = CMD_INDEX[k & 1]
        c = lt(COMMAND_COLOURS[k], 0.15) if k == sel else COMMAND_COLOURS[k]
        p[face], p[top], p[lip] = c, lt(c, 0.45), dk(c, 0.4)
        p[mark] = RED if k == sel else GREEN
    return p9, p12
