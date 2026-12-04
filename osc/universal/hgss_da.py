# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Direction artistique de HeartGold / SoulSilver pour la barre de combat du haut (choix de l'utilisateur,
2026-12-04 : variante 1 « Reference » du 2e tour des maquettes, rc5/mockups/src/variantes_hgss2.py).

Dessin OSC original en formes simples, d'apres l'ecran du bas d'origine de HG / SS (couleurs mesurees) : fond creme
a bandes vertes, touches de commande bicolores (clair / bande / sombre) a contour gris fonce et liseré blanc,
attaques en cartes (contour sombre, cadre de la couleur du type plus epais sur les cotes, interieur blanc puis
bande beige), gros crochets rouges hors de la case choisie ; barre opaque de 48 px (y 144-191).

  * page de commandes : message du jeu dans un panneau blanc a gauche (fenetre sur la boite de texte du menu x7),
    4 touches 2 x 2 a droite (ATTAQUE SAC / POKeMON FUITE, l'ordre du menu x7) ; crochets rouges sur le choix ;
  * page des attaques : 4 cartes a gauche, boite blanc / beige a droite (badge de type et PP du jeu), onglet
    « L INFO » au-dessus de la barre (touche L = details).

Contraintes du moteur (gen4_wide, comme Platine) : chaque touche et ses crochets dans ses propres cases 8 x 8
(touches de 18 px, crochets de 2 px a 0 px de la touche) ; palettes 8 (badge), 9 (cadre), 12-15 (touches).
"""
from __future__ import annotations

from . import attack_bar as ab
from . import labels, oscfont

W, Y0, H = 256, 144, 48
REGION_ROW0 = ab.REGION_ROW0
REGION_Y = REGION_ROW0 * 8
SLOTS = 32 * ab.REGION_ROWS
PAL_BADGE, PAL_FRAME, PAL_PILL0 = 8, 9, 12

# rangee de base (page des attaques) ; 1, 6, 8 gardent le role d'attack_bar pour le panneau de details (texte,
# fond, ombre) et 1 pour le libelle ANNULER recopie
I_DARK, I_GREEN, I_BEIGE, I_KEYOUT, I_WHITE, I_PALE, I_INK, I_INK_SH = range(1, 9)
I_CREAM = 15
# index propres a une carte (palettes 12-15) : bande beige, cadre bas, cadre haut, interieur blanc, crochets ;
# sur la page de commandes, I_SPARE est la bande du milieu des touches
I_BAND, I_FRAME_LO, I_FRAME_HI, I_PAPER, I_MARK, I_MARK2 = range(9, 15)
I_SPARE = I_PAPER
assert (I_BAND, I_FRAME_LO, I_FRAME_HI, I_PAPER, I_MARK, I_MARK2) == (ab.I_OUTLINE, ab.I_SHADE, ab.I_FILL, ab.I_HI,
                                                                      ab.I_CUR, ab.I_CUROUT)


def hx(h: str) -> int:
    return ab.bgr(h)


BLACK, WHITE = 0, 0x7FFF
EDGE, KEY_OUT, PAPER = hx("#303030"), hx("#414141"), hx("#fbfbfb")
GREEN, CREAM = hx("#82db82"), hx("#f7ffeb")
BEIGE, PALE, INK, INK_SH = hx("#cbbaa2"), hx("#e3dbc3"), hx("#383838"), hx("#d3dbc3")
PANEL_LINE = hx("#c3cbb2")
RED = hx("#fb0000")
EMPTY = hx("#8a829a")                                       # case sans attaque (grise, comme l'ecran du bas)
# touches de commande : (clair, bande, sombre), mesurees sur l'ecran du bas ; ATTAQUE SAC POKeMON FUITE
COMMAND_TONES = ((hx("#eb3838"), hx("#aa4141"), hx("#8a4141")), (hx("#e39a28"), hx("#aa7930"), hx("#8a6938")),
                 (hx("#59b228"), hx("#4f8a38"), hx("#517141")), (hx("#2892cb"), hx("#3079aa"), hx("#415971")))
COLOURS = {I_DARK: EDGE, I_GREEN: GREEN, I_BEIGE: BEIGE, I_KEYOUT: KEY_OUT, I_WHITE: PAPER, I_PALE: PALE,
           I_INK: INK, I_INK_SH: INK_SH, I_CREAM: CREAM}


def lt(c, f):
    return ab.mix(c, WHITE, int(round(f * 256)))


def dk(c, f):
    return ab.mix(c, BLACK, int(round(f * 256)))


# ------------------------------------------------------------------------------------------------ geometrie
KEY_H = 18
MOVE_KEYS = ((6, 148), (98, 148), (6, 170), (98, 170))      # crochets : x 4-95 / 96-187, y 146-167 / 168-189
MOVE_W = 88
PILLS = tuple((x, y - Y0) for x, y in MOVE_KEYS)
BOX = (192, 148, 60, 40)                                    # boite : blanc en haut, beige sous la rangee BOX_CUT
BOX_CUT = 169
BADGE = (208, 152)                                          # badge 32 x 16 : cases 26-29, rangees 19-20
PP_RECT = (194, 171, 56, 15)                                # PP du jeu centres dans la bande beige
CANCEL_RECT = (194, 150, 56, 18)                            # libelle ANNULER (choisi) : partie blanche de la boite
TAB = (4, 130, 58, 14)                                      # onglet « L INFO » : x, y, largeur, hauteur
KEY = (10, 132)                                             # touche L 10 x 10
TAB_WINDOW = ((TAB[0] << 8 | TAB[0] + TAB[2]), (TAB[1] << 8 | Y0))
CMD_KEYS = ((130, 148), (194, 148), (130, 170), (194, 170))
CMD_W = 58
PANEL = (4, 148, 120, 40)                                   # panneau du message (zone du jeu : x 8-119, y 152-183)
ZONE = (1, 14, 19, 22)                                      # colonnes, rangees de la zone de texte du jeu
LABEL_W = CMD_W - 6
OUTLINE = tuple((dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy)


def badge_slots():
    x0, y0 = BADGE
    return [((y0 - REGION_Y) // 8 + ty) * 32 + x0 // 8 + tx for ty in range(2) for tx in range(4)]


# ------------------------------------------------------------------------------------------------ formes
rounded, edge = ab.rounded, ab.edge


def frame(px):
    """Fond de la barre (y 144-191) : filet sombre, bande verte, creme ; bande verte en bas."""
    for y in range(Y0, Y0 + H):
        for x in range(W):
            px[(x, y)] = (-1, I_CREAM)
    for x in range(W):
        px[(x, Y0)] = (-1, I_DARK)
        px[(x, Y0 + 1)] = (-1, I_GREEN)
        px[(x, Y0 + H - 2)] = (-1, I_GREEN)
        px[(x, Y0 + H - 1)] = (-1, I_GREEN)


def card(px, x0, y0, w, group):
    """Carte d'attaque : contour sombre, cadre de la couleur du type (3 px sur les cotes, 2 en haut et en bas ;
    clair en haut, sombre en bas), interieur blanc puis bande beige (3 rangees). Interieur et bande sont des index
    propres a la carte : la case vide devient entierement grise, comme l'ecran du bas."""
    s = rounded(x0, y0, w, KEY_H, 2)
    for (x, y) in s:
        px[(x, y)] = (group, I_FRAME_HI if y - y0 < KEY_H // 2 else I_FRAME_LO)
    for p in edge(s):
        px[p] = (group, I_DARK)
    bx, by, bw, bh = x0 + 3, y0 + 2, w - 6, KEY_H - 4
    cut = by + bh - 3                                       # 3 rangees beiges
    for (x, y) in rounded(bx, by, bw, bh, 1):
        px[(x, y)] = (group, I_PAPER if y < cut else I_BAND)
    return s


def keycap(px, x0, y0, w, group):
    """Touche de commande : contour gris fonce, liseré blanc, face claire, bande, face sombre (index de la touche
    rendus par commands_art)."""
    s = rounded(x0, y0, w, KEY_H, 2)
    split = y0 + 2 + (KEY_H - 4) * 11 // 20
    for (x, y) in s:
        px[(x, y)] = (group, I_FRAME_HI if y < split else (I_SPARE if y < split + 2 else I_FRAME_LO))
    for p in edge(s - edge(s)):
        px[p] = (group, I_WHITE)
    for p in edge(s):
        px[p] = (group, I_KEYOUT)
    return s


def marks(px, x0, y0, w, group, arm=6, t=2):
    """Gros crochets carres aux 4 coins, hors de la case : rouges sur la case choisie, couleur du fond sinon."""
    X0, Y0_, X1, Y1 = x0 - 2, y0 - 2, x0 + w + 1, y0 + KEY_H + 1
    for cx, sx in ((X0, 1), (X1, -1)):
        for cy, sy in ((Y0_, 1), (Y1, -1)):
            for a in range(arm):
                for k in range(t):
                    px[(cx + sx * a, cy + sy * k)] = (group, I_MARK)
                    px[(cx + sx * k, cy + sy * a)] = (group, I_MARK)


def text(px, word, x, y, w, body, rim, group=-1):
    r = oscfont.fit(word, w, edge=OUTLINE)
    if r is None:
        raise ValueError(f"libelle {word!r} hors police ou trop large")
    glyphs, tw = r
    lx = x + (w - tw) // 2 + 1
    for (gx, gy), v in glyphs.items():
        px[(lx + gx, y + gy)] = (group, body if v == oscfont.BODY else rim)


def tab(px):
    """Onglet « L INFO » au-dessus de la barre, ouvert sur elle : bande verte en haut, creme, contour gris fonce,
    touche L creme a lettre sombre."""
    x, y, w, h = TAB
    full = rounded(x, y, w, h + 3, 2)
    for p in full:
        if p[1] <= Y0:
            px[p] = (-1, I_GREEN if p[1] - y <= 2 else I_CREAM)
    for p in edge(full):
        if p[1] < Y0:
            px[p] = (-1, I_KEYOUT)
    kx, ky = KEY
    key = rounded(kx, ky, 10, 10, 1)
    for p in key:
        px[p] = (-1, I_WHITE)
    for p in edge(key):
        px[p] = (-1, I_KEYOUT)
    for p in {(kx + 3, ky + j) for j in range(2, 8)} | {(kx + i, ky + 7) for i in range(4, 7)}:
        px[p] = (-1, I_INK)
    r = oscfont.fit("INFO", 40)
    glyphs, _tw = r
    for (gx, gy), v in glyphs.items():
        px[(kx + 14 + gx, ky + 1 + gy)] = (-1, I_INK if v == oscfont.BODY else I_INK_SH)


def box(px):
    """Boite a droite : contour sombre, blanc en haut (badge), filet, beige en bas (PP)."""
    s = rounded(*BOX, 2)
    for (x, y) in s:
        px[(x, y)] = (-1, I_WHITE if y < BOX_CUT else (I_PALE if y == BOX_CUT else I_BEIGE))
    for p in edge(s - edge(s)):
        if p[1] < BOX_CUT:
            px[p] = (-1, I_INK_SH)
    for p in edge(s):
        px[p] = (-1, I_DARK)


# ------------------------------------------------------------------------------------------------ attaques
def roles():
    """Zone des attaques (rangees 16-23) : (x, y) -> (groupe, index) ; groupe -1 commun, k carte k."""
    px = {}
    frame(px)
    tab(px)
    box(px)
    for k, (x0, y0) in enumerate(MOVE_KEYS):
        card(px, x0, y0, MOVE_W, k)
        marks(px, x0, y0, MOVE_W, k)
    return px


def moves_art():
    """(tuiles uniques, entree par case) ; les cases du badge gardent le dessin de la boite (palette 8 = rangee de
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
            raise ValueError(f"case {s} : deux cartes {pills}")
        if s in badge and pills:
            raise ValueError(f"case {s} : badge sur une carte")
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
    """Rangee de base (cadre, cartes, boite) : 16 couleurs, 9-14 propres a chaque carte."""
    row = [0] * 16
    for i, c in COLOURS.items():
        row[i] = c
    return row


def key_tones(c: int, selected: bool, empty: bool = False):
    """(bande beige, cadre bas, cadre haut, interieur) d'une carte de couleur c ; case vide : entierement grise
    (comme l'ecran du bas). La case choisie ne change pas : seuls les crochets la marquent, comme le jeu."""
    if empty:
        return EMPTY, EMPTY, EMPTY, EMPTY
    return BEIGE, dk(c, 0.4), c, PAPER


CURSOR_ON, CURSOR_OFF = (RED, RED), CREAM


# ------------------------------------------------------------------------------------------------ commandes
I_PANEL_LINE = 6                                            # filet interieur du panneau (palettes 9 et 12)
# index des touches dans les palettes des commandes : (clair, bande, sombre, crochets) ; rangee du haut en
# palette 12, du bas en palette 9 (memes numeros pour la touche de gauche et celle de droite de chaque rangee)
CMD_INDEX = ((7, 8, 9, 10), (11, 12, 13, 14))


def _cmd_index(k, i):
    hi, band, lo, mark = CMD_INDEX[k & 1]
    return {I_FRAME_HI: hi, I_SPARE: band, I_FRAME_LO: lo, I_MARK: mark}.get(i, i)


def menu_roles(words):
    """Barre des commandes (rangees 18-23) : (x, y) -> (groupe, index) ; zone de texte du jeu = fond du panneau."""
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
        keycap(px, x0, y0, CMD_W, k)
        marks(px, x0, y0, CMD_W, k)
        text(px, words[k], x0 + 3, y0 + labels.TEXT_DY - 1, LABEL_W, I_WHITE, I_KEYOUT, k)
    return px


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
    crochets rouges sur le choix, couleur du fond sur les autres ; les touches ne changent pas (comme le jeu)."""
    p9, p12 = base_row(), base_row()
    for p in (p9, p12):
        for i in range(7, 15):
            p[i] = 0
        p[I_PANEL_LINE] = PANEL_LINE
    for k in range(4):
        p = p12 if k < 2 else p9
        hi, band, lo, mark = CMD_INDEX[k & 1]
        p[hi], p[band], p[lo] = COMMAND_TONES[k]
        p[mark] = RED if k == sel else CREAM
    return p9, p12
