# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Direction artistique de Noire / Blanche pour les barres du haut (choix de l'utilisateur, 2026-12-03 : maquettes
« 2 + 10 », rc5/mockups/src/variantes10.py).

Dessin OSC original en formes simples, d'apres l'ecran du bas d'origine : fond anthracite a trame, accents rouges en
haut de la barre, plaques hexagonales sombres cerclees de leur couleur (commande ou type de l'attaque) ; le choix se
remplit de sa couleur et prend des crochets roses aux coins. Disposition de la barre inchangee (48 px, y 144-191).

  * menu de commandes : message du jeu dans un bandeau a bouts pointus a gauche, 4 plaques 2 x 2 a droite ;
  * page des attaques : 4 plaques pleine largeur ; badge de type et PP de l'attaque choisie dans l'onglet au-dessus
    de la barre (touche L = details), plus de boite a droite.

Memes mecanismes que attack_bar.py (zone rangees 16-23, palettes 10-15, noms / PP / badges recopies du jeu) et que
le menu D (atlas statique, la selection reecrit les couleurs de la plaque choisie) ; chaque plaque a sa palette
(12-15) : la palette de la plaque choisie allume son fond et ses crochets, les autres les cachent (crochets = fond).
Noire 2 / Blanche 2, Platine, HeartGold / SoulSilver gardent leur dessin (attack_bar.py, data/wide_d_bar.json).
"""
from __future__ import annotations

from . import attack_bar as ab
from . import labels, oscfont

W, Y0, H = 256, 144, 48
REGION_ROW0, REGION_ROWS = ab.REGION_ROW0, ab.REGION_ROWS
REGION_Y = REGION_ROW0 * 8
SLOTS = 32 * REGION_ROWS
PAL_BADGE, PAL_FRAME, PAL_PILL0 = ab.PAL_BADGE, ab.PAL_FRAME, ab.PAL_PILL0

# index communs (memes numeros que attack_bar : le panneau de details et les recopies les utilisent)
I_DARK, I_BG, I_MESH_BG, I_LINE, I_WHITE, I_PANEL, I_RED, I_RED_LOW = range(1, 9)
I_SILVER = 15                               # bord de l'onglet et du bandeau, touche L
# index propres a une plaque (palettes 12-15)
I_RIM_HI, I_RIM_LO, I_FILL_HI, I_MESH, I_MARK, I_FILL_LO = range(9, 15)
I_CUR = I_MARK                              # nom commun avec attack_bar (crochets = marque du choix)


def bgr(h: str) -> int:
    return ab.bgr(h)


BLACK, WHITE = 0, 0x7FFF
BG, BG_MESH, LINE = bgr("#2c2c30"), bgr("#333337"), bgr("#5c5c62")
PLATE, PLATE_MESH = bgr("#1e1e22"), bgr("#26262a")
RED, RED_LOW = bgr("#d02c3c"), bgr("#8c1824")
SILVER, PINK = bgr("#c8c8d0"), bgr("#f04c88")
COLOURS = {I_DARK: BLACK, I_BG: BG, I_MESH_BG: BG_MESH, I_LINE: LINE, I_WHITE: WHITE, I_PANEL: PLATE,
           I_RED: RED, I_RED_LOW: RED_LOW, I_SILVER: SILVER}
# melanges (sur 256) : plaque choisie = cerclage eclairci, fond a sa couleur assombrie, trame plus sombre
SEL_RIM_HI, SEL_RIM_LO, SEL_FILL_HI, SEL_FILL_LO, SEL_MESH = 141, 51, 46, 87, 118
UNSEL_RIM_HI = 64
COMMAND_COLOURS = (bgr("#e05060"), bgr("#e8b850"), bgr("#50a840"), bgr("#4878c8"))   # C12 : ATTAQUE SAC POKeMON FUITE

PLATE_H, PLATE_D = 18, 5
MOVE_PILLS = ((6, 148), (130, 148), (6, 170), (130, 170))
MOVE_W = 120
CMD_PILLS = ((129, 148), (193, 148), (129, 170), (193, 170))
CMD_W = 62
TAB = (4, 128, 124, 32, 5)                  # onglet : x, y, largeur, hauteur de l'hexagone (coupe a y 143), retrait
KEY = (10, 131)                             # touche L 10 x 10
BADGE = (24, 128)                           # badge 32 x 16 du jeu : cases 3-6, rangees 16-17 (opaque rangees 1-14)
PP_DST = (60, 129, 54, 15)                  # « PP xx/yy » du jeu, a droite du badge
NAME_W = 104                                # largeur recopiee du nom (centre de la plaque)
MSG = (1, 148, 126, 40, 6)                  # bandeau du message (zone de texte du jeu : x 8-119, y 152-183)
ZONE = (1, 14, 19, 22)                      # colonnes, rangees de la zone de texte du jeu (sans entree de carte)
LABEL_W = CMD_W - 12


# ------------------------------------------------------------------------------------------------ formes
def hexa(x, y, w, h, d):
    """Plaque a bouts pointus (pointe a mi-hauteur, retrait d en haut et en bas)."""
    mid = (h - 1) / 2
    pts = set()
    for j in range(h):
        ins = int(round(d * abs(j - mid) / mid))
        for i in range(ins, w - ins):
            pts.add((x + i, y + j))
    return pts


edge = ab.edge


def inner(pts, n=1):
    for _ in range(n):
        pts = pts - edge(pts)
    return pts


def mesh(x, y):
    return x % 3 == 0 or y % 3 == 0


def frame(px):
    """Fond de la barre (y 144-191) : anthracite a trame, filet noir et gris en haut, accents rouges, filet noir en
    bas."""
    for y in range(Y0, Y0 + H):
        for x in range(W):
            px[(x, y)] = (-1, I_MESH_BG if mesh(x, y) else I_BG)
    for x in range(W):
        px[(x, Y0)] = (-1, I_DARK)
        px[(x, Y0 + 1)] = (-1, I_RED if x < 72 or x >= 184 else I_LINE)
        if x < 71 or x >= 185:
            px[(x, Y0 + 2)] = (-1, I_RED_LOW)
        px[(x, Y0 + H - 1)] = (-1, I_DARK)


def plate(px, x0, y0, w, group):
    """Plaque hexagonale : bord noir, cerclage 2 px (haut / bas), fond a trame (haut / bas)."""
    s = hexa(x0, y0, w, PLATE_H, PLATE_D)
    half = y0 + PLATE_H // 2
    for (x, y) in inner(s, 3):
        px[(x, y)] = (group, I_MESH if mesh(x, y) else (I_FILL_HI if y < half else I_FILL_LO))
    for (x, y) in edge(inner(s)) | edge(inner(s, 2)):
        px[(x, y)] = (group, I_RIM_HI if y < half else I_RIM_LO)
    for p in edge(s):
        px[p] = (group, I_DARK)
    return s


def marks(px, x0, y0, w, group, arm=4, t=2):
    """Crochets aux 4 coins, hors de la plaque (sur le fond) : visibles sur la plaque choisie seulement."""
    X0, Y0_, X1, Y1 = x0 - 1, y0 - 1, x0 + w, y0 + PLATE_H
    for cx, sx in ((X0, 1), (X1, -1)):
        for cy, sy in ((Y0_, 1), (Y1, -1)):
            for a in range(arm):
                for k in range(t):
                    px[(cx + sx * a, cy + sy * k)] = (group, I_MARK)
                    px[(cx + sx * k, cy + sy * a)] = (group, I_MARK)


def tab(px):
    """Onglet au-dessus de la barre, ouvert sur elle : fond de plaque, bord argent, touche L."""
    x, y, w, h, d = TAB
    full = hexa(x, y, w, h, d)
    border = {p for p in edge(full) if p[1] < Y0}
    for p in full:
        if p[1] < Y0:
            px[p] = (-1, I_SILVER if p in border else I_PANEL)
    kx, ky = KEY
    key = ab.rounded(kx, ky, 10, 10, 1)
    for p in key:
        px[p] = (-1, I_SILVER)
    for p in edge(key):
        px[p] = (-1, I_DARK)
    for p in {(kx + 3, ky + j) for j in range(2, 8)} | {(kx + i, ky + 7) for i in range(4, 7)}:
        px[p] = (-1, I_PANEL)


# ------------------------------------------------------------------------------------------------ attaques
def roles():
    """Zone des attaques (rangees 16-23) : (x, y) -> (groupe, index) ; groupe -1 commun, k plaque k."""
    px = {}
    frame(px)
    tab(px)
    for k, (x0, y0) in enumerate(MOVE_PILLS):
        plate(px, x0, y0, MOVE_W, k)
        marks(px, x0, y0, MOVE_W, k)
    return px


def badge_slots():
    x0, y0 = BADGE
    return [((y0 - REGION_Y) // 8 + ty) * 32 + x0 // 8 + tx for ty in range(2) for tx in range(4)]


def box_slots():
    """Cases refaites a chaque changement d'attaque : badge et PP dans l'onglet."""
    px, py, pw, ph = PP_DST
    rows = range((BADGE[1] - REGION_Y) // 8, (py + ph - 1 - REGION_Y) // 8 + 1)
    return [r * 32 + c for r in rows for c in range(BADGE[0] // 8, (px + pw - 1) // 8 + 1)]


def _tiles(px, n_slots, row0, cols, special=(), pal_of=None):
    uniq, index, slots = [bytes(32)], {bytes(32): 0}, []
    for s in range(n_slots):
        ty, tx = divmod(s, cols)
        groups = {px[(tx * 8 + x, row0 * 8 + ty * 8 + y)][0] for y in range(8) for x in range(8)
                  if (tx * 8 + x, row0 * 8 + ty * 8 + y) in px}
        pills = groups - {-1}
        if len(pills) > 1:
            raise ValueError(f"case {s} : deux plaques {pills}")
        pal = pal_of(s, pills) if pal_of else (PAL_PILL0 + pills.pop() if pills else PAL_FRAME)
        raw = bytearray(32)
        if s not in special:
            for y in range(8):
                for x in range(8):
                    g_i = px.get((tx * 8 + x, row0 * 8 + ty * 8 + y))
                    if g_i:
                        raw[y * 4 + x // 2] |= g_i[1] << (4 * (x & 1))
        raw = bytes(raw)
        if raw not in index:
            index[raw] = len(uniq)
            uniq.append(raw)
        slots.append(pal << 12 | index[raw])
    return uniq, slots


def art():
    """(tuiles uniques [32 o], entree par case = palette << 12 | tuile unique) ; tuile 0 vide ; badge vide."""
    badge = set(badge_slots())
    return _tiles(roles(), SLOTS, REGION_ROW0, 32, badge,
                  lambda s, pills: PAL_BADGE if s in badge else (PAL_PILL0 + pills.pop() if pills else PAL_FRAME))


def blits():
    """Copies (sx0, sy0, dx0, dy0, w, h) fenetre bitmap du bas -> zone : 4 noms puis 4 PP (attaque choisie)."""
    names, pps = [], []
    for k, (px0, py0) in enumerate(MOVE_PILLS):
        qx, qy = (k & 1) * 128, (k >> 1) * 48
        names.append((qx + 64 - NAME_W // 2, qy + 10, px0 + (MOVE_W - NAME_W) // 2, py0 + 1 - REGION_Y,
                      NAME_W, PLATE_H - 2))
        dx, dy, w, h = PP_DST
        pps.append((qx + 51, qy + 26, dx, dy - REGION_Y, w, h))
    return names + pps


def plate_colours(c: int, selected: bool):
    """(cerclage haut, cerclage bas, fond haut, trame, crochets, fond bas) d'une plaque de couleur c."""
    if selected:
        return (ab.mix(c, WHITE, SEL_RIM_HI), ab.mix(c, WHITE, SEL_RIM_LO), ab.mix(c, BLACK, SEL_FILL_HI),
                ab.mix(c, BLACK, SEL_MESH), PINK, ab.mix(c, BLACK, SEL_FILL_LO))
    return ab.mix(c, WHITE, UNSEL_RIM_HI), c, PLATE, PLATE_MESH, BG, PLATE


def base_palette():
    base = [0] * 16
    for i, c in {**COLOURS, **ab.CAT_COLOURS}.items():
        base[i] = c
    return base


def free_indices(counts):
    """Deux index libres du badge (fond de l'onglet, puis son bord en rangee 0 du badge)."""
    free = next((i for i in range(1, 16) if not counts[i]), 1)
    free2 = next((i for i in range(free + 1, 16) if not counts[i]), free)
    return free, free2


def palettes(sel, types, badge_palette, badge_counts):
    """Palettes 10-15 (6 x 16 couleurs) et index libres du badge (fond, bord)."""
    base = base_palette()
    out = [list(badge_palette) if badge_palette else [0] * 16, list(base)]
    free, free2 = free_indices(badge_counts) if badge_palette else (1, 1)
    out[0][free2] = SILVER
    out[0][free] = PLATE
    for k in range(4):
        p = list(base)
        (p[I_RIM_HI], p[I_RIM_LO], p[I_FILL_HI], p[I_MESH], p[I_MARK],
         p[I_FILL_LO]) = plate_colours(types[k], k == sel)
        out.append(p)
    return out, (free, free2)


def render(bitmap: bytes, badges, sel: int, move_types=None):
    """Modele du rendu (reference des tests du programme ARM), comme attack_bar.render."""
    uniq, slots = art()
    buf = bytearray(b"".join(uniq[e & 0xFFF] for e in slots))
    bl = blits()
    for b in bl[:4]:
        ab._copy(bitmap, buf, *b)
    types, counts = [], []
    for b in badges:
        if b is None:
            types.append(ab.DIM)
            counts.append([0] * 16)
            continue
        c, n = ab.badge_colour([(x >> s) & 15 for x in b[0] for s in (0, 4)], b[1])
        types.append(c)
        counts.append(n)
    for k, t in enumerate(move_types or ()):
        if t is not None and t < len(ab.TYPE_COLOURS):
            types[k] = ab.TYPE_COLOURS[t]
    chosen = badges[sel]
    pals, (free, free2) = palettes(sel, types, chosen[1] if chosen else None, counts[sel])
    ab._copy(bitmap, buf, *bl[4 + sel])
    for k, s in enumerate(badge_slots()):
        for i in range(32):
            v = chosen[0][k * 32 + i] if chosen else 0
            f = free2 if k < 4 and i < 4 else free             # rangee 0 du badge = bord de l'onglet
            buf[s * 32 + i] = (v & 15 or f) | (v >> 4 or f) << 4
    return bytes(buf), pals


# ------------------------------------------------------------------------------------------------ commandes
MENU_ROW0, MENU_ROWS = 18, 6


def menu_roles(words):
    """Barre des commandes (rangees 18-23) : (x, y) -> (groupe, index) ; zone de texte du jeu = fond du bandeau."""
    px = {}
    frame(px)
    x, y, w, h, d = MSG
    s = hexa(x, y, w, h, d)
    for p in inner(s, 2):
        px[p] = (-1, I_PANEL)
    for p in edge(inner(s)):
        px[p] = (-1, I_DARK)
    for p in edge(s):
        px[p] = (-1, I_SILVER)
    c0, c1, r0, r1 = ZONE
    zone = {(xx, yy) for yy in range(r0 * 8, r1 * 8 + 8) for xx in range(c0 * 8, c1 * 8 + 8)}
    if not zone <= inner(s, 2):
        raise ValueError("zone de texte du jeu hors du bandeau")
    for k, (x0, y0) in enumerate(CMD_PILLS):
        plate(px, x0, y0, CMD_W, k)
        marks(px, x0, y0, CMD_W, k)
        r = oscfont.fit(words[k], LABEL_W)
        if r is None:
            raise ValueError(f"libelle {words[k]!r} hors police ou trop large")
        glyphs, tw = r
        lx, ly = x0 + (CMD_W - tw) // 2, y0 + labels.TEXT_DY
        for (gx, gy), v in glyphs.items():
            px[(lx + gx, ly + gy)] = (k, I_WHITE if v == oscfont.BODY else I_DARK)
    return px


def menu(lang: str = labels.FR):
    """Menu D de Noire / Blanche : (tuiles [tuile 0 vide comprise], cases (rangee, colonne, entree), palettes
    11-15 a la suite, selection [(decalage depuis la palette 11, couleur) x 6 par commande], teinte du bandeau)."""
    words = labels.commands(lang if lang in labels.COMMANDS else labels.DEFAULT)
    px = menu_roles(words)
    c0, c1, r0, r1 = ZONE
    zone = {(r - MENU_ROW0) * 32 + c for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}
    uniq, slots = _tiles(px, 32 * MENU_ROWS, MENU_ROW0, 32, zone)
    if len(uniq) > 128:
        raise ValueError(f"menu : {len(uniq)} tuiles (128 au plus)")
    cells = [(MENU_ROW0 + s // 32, s % 32, e) for s, e in enumerate(slots) if s not in zone]
    base = base_palette()
    pals = list(base)
    for k in range(4):
        p = list(base)
        (p[I_RIM_HI], p[I_RIM_LO], p[I_FILL_HI], p[I_MESH], p[I_MARK],
         p[I_FILL_LO]) = plate_colours(COMMAND_COLOURS[k], False)
        pals += p
    select = []
    for k in range(4):
        cols = plate_colours(COMMAND_COLOURS[k], True)
        select.append([(32 * (1 + k) + 2 * i, c) for i, c in zip(
            (I_RIM_HI, I_RIM_LO, I_FILL_HI, I_MESH, I_MARK, I_FILL_LO), cols)])
    return b"".join(uniq), cells, pals, select, PLATE
