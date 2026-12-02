# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Barre des attaques (C13, Etat 1) sur l'ecran du haut de Noire 2 / Blanche 2, en surimpression sur la scene.

Dessin OSC original (maquette validee par l'utilisateur : etude-menu-noire/maquette_attaques.py, variante 5,
languette « L Info » a gauche), meme famille que la barre du menu D (cadre gris, panneau sombre a liseré rouge,
transparence 15/1) :
  * 4 pastilles 2 x 2 colorees selon le TYPE de l'attaque, curseur triangle a gauche de la choisie ;
  * boite a droite : badge de type + PP de l'attaque choisie ;
  * languette « L Info » au-dessus de la barre, a gauche.

Rien n'est propre a une langue ni a une ROM : noms, PP et badges sont ceux que le jeu vient de dessiner sur
l'ecran du bas (fenetre bitmap de BG2 du bas, sprites 32 x 16 des badges), recopies et recolores a l'execution ;
la couleur d'une pastille est celle du fond de son badge.

Zone : rangees 16-23 de BG2 du haut (y 128-191), 256 cases a tuiles UNIQUES (une image), composee dans un tampon
puis copiee en VRAM. Palettes du haut 10-15 (inutilisees par le jeu en combat) : 10 badge (copie de la palette
du sprite), 11 cadre / boite / languette, 12-15 une par pastille (meme disposition d'index partout).

Ce module donne l'art statique et un modele Python du rendu (reference des tests du programme ARM).
"""
from __future__ import annotations

import struct

W, Y0, H = 256, 144, 48                     # barre : y 144-191 (rangees 18-23)
REGION_ROW0, REGION_ROWS = 16, 8            # zone composee : rangees 16-23 (languette comprise)
REGION_Y = REGION_ROW0 * 8
SLOTS = 32 * REGION_ROWS
PILLS = ((10, 4), (106, 4), (10, 26), (106, 26))   # coin de chaque pastille, relatif a la barre
PW, PH = 84, 18
BOX = (196, 4, 56, 40)                      # boite de la barre Gen 4 (Platine, HG/SS : gen4_bar, gen4_wide)
# Gen 5 (retour utilisateur 2026-12-02 : « les lettres PP touchent le bord ») : boite elargie (3 px a gauche,
# 1 px a droite). Dans la fenetre du bas, le jeu dessine « PP xx/yy » de qx + 51 (Noire : jambage du 1er P) ou
# qx + 53 (Noire 2) a qx + 104 (ombre comprise), rangees qy + 28 .. qy + 38 ; recopie a x 196-249 / y 169-183,
# rien n'est rogne et il reste au moins 2 px de fond avant le contour, de chaque cote
BOX_G5 = (193, 4, 60, 40)
PP_DST = (196, 169, 54, 15)                 # Gen 5 : rectangle ou sont recopies les « PP xx/yy » du jeu
TAB = (4, 12, 56, 14)                       # languette : x, hauteur au-dessus de la barre, largeur, hauteur
BADGE = (208, 152)                          # badge 32 x 16 : cases 26-29, rangees 19-20
PAL_BADGE, PAL_FRAME, PAL_PILL0 = 10, 11, 12

# index de palette (memes dans les palettes 11-15)
I_DARK, I_FRAME, I_LIGHT, I_LOW, I_WHITE, I_PANEL, I_RED, I_KEY = range(1, 9)
I_OUTLINE, I_SHADE, I_FILL, I_HI, I_CUR, I_CUROUT = range(9, 15)
SHARED = (I_DARK, I_FRAME, I_LIGHT, I_LOW, I_WHITE, I_PANEL, I_RED, I_KEY)
FONT = {1: I_WHITE, 2: I_DARK}              # fenetre bitmap du jeu : 1 corps blanc, 2 ombre


def bgr(hexs: str) -> int:
    r, g, b = (int(hexs[i:i + 2], 16) for i in (1, 3, 5))
    return (r >> 3) | (g >> 3) << 5 | (b >> 3) << 10


COLOURS = {I_DARK: bgr("#26262c"), I_FRAME: bgr("#5a5a60"), I_LIGHT: bgr("#8c8c94"), I_LOW: bgr("#4a4a50"),
           I_WHITE: bgr("#ffffff"), I_PANEL: bgr("#38383c"), I_RED: bgr("#d84850"), I_KEY: bgr("#303036")}
CURSOR = bgr("#f0a030")
DIM = bgr("#46464c")                        # gris des pastilles non choisies ; aussi couleur d'un emplacement vide
WHITE, BLACK = 0x7FFF, 0

# Palette OSC des types (ordre des donnees d'attaques ; 17 = Fee dans les romhacks de 5e generation, 18 =
# Stellaire), calculee par etude-menu-noire/analyse_types.py (retour utilisateur 2026-12-01) : chaque couleur
# reste proche de la couleur officielle du type (CIEDE2000 <= 14, teinte OKLCH a +- 8 degres, luminosite
# bornee pour Normal, Tenebres, Spectre, Acier, Fee, Dragon, Combat) et l'ecart le plus faible entre deux
# types, sur les couleurs reellement affichees par la DS, est maximise : 18,0 en pastille non choisie, 19,9
# choisie (palette precedente : 11,4). Planches : analyse-types-palette.png, -matrice.png, -paires.png.
TYPE_COLOURS = tuple(bgr(h) for h in (
    "#adada5",  # Normal
    "#8c0000",  # Combat
    "#8c63ef",  # Vol
    "#b50094",  # Poison
    "#f7a500",  # Sol
    "#8c7b00",  # Roche
    "#b5d684",  # Insecte
    "#4a3963",  # Spectre
    "#adb5f7",  # Acier
    "#ff6300",  # Feu
    "#007bef",  # Eau
    "#00a500",  # Plante
    "#ffef00",  # Electrik
    "#ff5273",  # Psy
    "#a5ffff",  # Glace
    "#3900c6",  # Dragon
    "#6b4a31",  # Tenebres
    "#ffb5de",  # Fee
    "#008c84",  # Stellaire
))
UNSEL_DIM = 77                              # attenuation des pastilles non choisies (sur 256, vers DIM)


# ------------------------------------------------------------------------------------------------ dessin
def rounded(x, y, w, h, r):
    cut = {1: [(0, 0)], 2: [(0, 0), (1, 0), (0, 1)], 3: [(0, 0), (1, 0), (2, 0), (0, 1), (0, 2)]}[r]
    corners = set()
    for cx, cy in cut:
        corners |= {(x + cx, y + cy), (x + w - 1 - cx, y + cy), (x + cx, y + h - 1 - cy),
                    (x + w - 1 - cx, y + h - 1 - cy)}
    return {(i, j) for j in range(y, y + h) for i in range(x, x + w)} - corners


def edge(pts):
    return {(x, y) for x, y in pts
            if any((x + dx, y + dy) not in pts for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))}


# « Info » : lettres OSC 7 pixels de haut (I, n, f, o), corps ; l'ombre est ajoutee a droite / en bas
INFO = ("###.......##.....",
        ".#..###..#....##.",
        ".#..#..#.###.#..#",
        ".#..#..#.#...#..#",
        ".#..#..#.#...#..#",
        ".#..#..#.#...#..#",
        "###.#..#.#....##.")


def roles(box=BOX):
    """Zone en index de palette : (x, y) ecran -> (groupe, index) ; groupe -1 commun, k pastille k."""
    px = {}

    def put(pts, idx, group=-1):
        for p in pts:
            px[p] = (group, idx)

    outer = rounded(0, Y0, W, H, 3)
    put(outer, I_FRAME)
    put({(x, Y0 + 1) for x in range(3, W - 3)}, I_LIGHT)
    put({(x, Y0 + H - 2) for x in range(3, W - 3)}, I_LOW)
    put(edge(outer), I_DARK)
    tx, th, tw, tht = TAB                                       # languette, fondue dans le cadre
    tab = rounded(tx, Y0 - th, tw, tht, 2)
    put(tab, I_FRAME)
    put({(x, Y0 - th + 1) for x in range(tx + 3, tx + tw - 3)}, I_LIGHT)
    put({p for p in edge(tab) if p[1] < Y0}, I_DARK)
    kx, ky = tx + 7, Y0 - th + 3                                # touche « L »
    key = rounded(kx, ky, 10, 9, 1)
    put(key, I_KEY)
    put(edge(key), I_LIGHT)
    put({(kx + 3, ky + j) for j in range(2, 7)} | {(kx + i, ky + 6) for i in range(4, 7)}, I_WHITE)   # « L »
    body = {(kx + 13 + i, ky + 1 + j) for j, row in enumerate(INFO) for i, ch in enumerate(row) if ch == "#"}
    put({(x + dx, y + dy) for x, y in body for dx, dy in ((1, 0), (0, 1), (1, 1))} - body, I_DARK)
    put(body, I_WHITE)
    for k, (px0, py0) in enumerate(PILLS):
        y0 = Y0 + py0
        shape = rounded(px0, y0, PW, PH, 3)
        for (x, y) in shape:
            t = y - y0
            px[(x, y)] = (k, I_HI if t < PH // 2 - 1 else (I_SHADE if t >= PH - 3 else I_FILL))
        put({(x, y0 + 2) for x in range(px0 + 3, px0 + 22)}, I_WHITE, k)
        put(edge(shape), I_OUTLINE, k)
        cx, cy = px0 - 9, y0 + 4
        tri = {(cx + i, cy + j) for j in range(10) for i in range(7) if i <= min(j, 9 - j) + 1}
        put(tri, I_CUR, k)
        put(edge(tri), I_CUROUT, k)
    bx, by, bw, bh = box
    panel = rounded(bx, Y0 + by, bw, bh, 2)
    put(panel, I_PANEL)
    put(edge(panel), I_DARK)
    put({(x, Y0 + by + 1) for x in range(bx + 3, bx + bw - 3)}, I_RED)
    return px


def badge_slots():
    x0, y0 = BADGE
    return [((y0 - REGION_Y) // 8 + ty) * 32 + x0 // 8 + tx for ty in range(2) for tx in range(4)]


def art():
    """(tuiles uniques [32 o], entree par case = palette << 12 | tuile unique) ; tuile 0 vide."""
    px = roles(BOX_G5)
    badge = set(badge_slots())
    uniq, index, slots = [bytes(32)], {bytes(32): 0}, []
    for s in range(SLOTS):
        ty, tx = divmod(s, 32)
        groups = {px[(tx * 8 + x, REGION_Y + ty * 8 + y)][0] for y in range(8) for x in range(8)
                  if (tx * 8 + x, REGION_Y + ty * 8 + y) in px}
        pills = groups - {-1}
        if len(pills) > 1:
            raise ValueError(f"case {s} : deux pastilles {pills}")
        pal = PAL_BADGE if s in badge else (PAL_PILL0 + pills.pop() if pills else PAL_FRAME)
        raw = bytearray(32)
        if s not in badge:                                      # le badge est toujours ecrit en entier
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


def box_slots(box=BOX_G5):
    bx, by, bw, bh = box
    rows = range((Y0 + by - REGION_Y) // 8, (Y0 + by + bh - 1 - REGION_Y) // 8 + 1)
    return [r * 32 + c for r in rows for c in range(bx // 8, (bx + bw - 1) // 8 + 1)]


# ------------------------------------------------------------------------------------------------ details
# Etat 2 (L maintenue) : panneau au-dessus de la languette, rangees 5-15 (y 40-127), 352 cases a tuiles uniques.
# Dessin (retour utilisateur 2026-12-01, reference envoyee) : contour a la couleur du type de l'attaque, nom en
# haut a gauche, badge et icone de categorie en haut a droite, deux cases POUVOIR / PRECISION (libelle gris,
# valeur blanche alignee a droite, jauge fine a la couleur du type), description.
PANEL_ROW0, PANEL_ROWS = 5, 11
PANEL_Y = PANEL_ROW0 * 8
PANEL_SLOTS = 32 * PANEL_ROWS
PANEL = (4, 44, 248, 84)
P_BADGE = (176, 48)                         # badge 32 x 16 : cases 22-25, rangees 6-7
P_CAT = (216, 48)                           # icone de categorie 24 x 16 : cases 27-29, rangees 6-7
P_NAME = (10, 47)                           # origines des textes (coin de la cellule 12 x 15 du glyphe)
CHIPS = ((9, 65, 116, 18), (129, 65, 116, 18))
CHIP_TEXT_Y = 65
GAUGE_Y, GAUGE_X, GAUGE_W = 79, 4, 108      # 2 rangees, relatif au coin de la case
P_DESC_Y = 85
# palette 11, index 9-15 (hors pastilles) : 9-11 reecrits selon l'attaque choisie, 12-14 fixes
I_ICON, I_ICON_DK, I_ACCENT, I_LABEL, I_CHIP, I_CHIP_LINE = range(9, 15)
CAT_COLOURS = {I_LABEL: bgr("#a8a8b4"), I_CHIP: bgr("#2a2a30"), I_CHIP_LINE: bgr("#5c5c66")}
CATEGORY = ((bgr("#a0a0a8"), bgr("#505058")),                  # statut
            (bgr("#e06030"), bgr("#7a2810")),                  # physique
            (bgr("#4870d8"), bgr("#1c3070")))                  # speciale
GAUGE_K = ((150, 437), (100, 656))          # (plafond, 65536 / plafond) : puissance, precision


def accent(typ):
    """Contour et jauges du panneau : couleur du type eclaircie ; un type sombre (Tenebres) l'est davantage pour
    rester visible sur le panneau."""
    a = mix(typ, WHITE, 64)
    if (a & 31) + (a >> 5 & 31) + (a >> 10 & 31) < ACCENT_MIN:
        a = mix(typ, WHITE, 150)
    return a


ACCENT_MIN = 45                             # somme des composantes 5 bits sous laquelle le contour est eclairci


def gauge_length(v, which):
    top, k = GAUGE_K[which]
    if v <= 1 or v > (255 if which == 0 else 100):
        return 0
    return (min(v, top) * GAUGE_W * k) >> 16


def panel_roles():
    """Panneau sans textes : (x, y) ecran -> index (palette 11) ; badge et icone a part."""
    px = {}
    x, y, w, h = PANEL
    p = rounded(x, y, w, h, 3)
    for q in p:
        px[q] = I_PANEL
    e1 = edge(p)
    e2 = edge(p - e1)
    e3 = edge(p - e1 - e2)
    for ring, idx in ((e1, I_DARK), (e2, I_ACCENT), (e3, I_ACCENT)):
        for q in ring:
            px[q] = idx
    for cx, cy, cw, ch in CHIPS:
        c = rounded(cx, cy, cw, ch, 2)
        for q in c:
            px[q] = I_CHIP
        for q in edge(c):
            px[q] = I_CHIP_LINE
        for i in range(GAUGE_W):
            for j in range(2):
                px[(cx + GAUGE_X + i, GAUGE_Y + j)] = I_DARK
    return px


def category_icons():
    """3 icones OSC 24 x 16 (statut, physique, speciale), memes index (couleurs selon la categorie)."""
    icons = []
    for cat in range(3):
        body = rounded(0, 1, 24, 14, 2)
        px = {q: I_ICON for q in body}
        for q in edge(body):
            px[q] = I_ICON_DK
        cx, cy = 11.5, 7.5
        for yy in range(16):
            for xx in range(24):
                dx, dy = xx - cx, yy - cy
                r2 = dx * dx + dy * dy
                if cat == 0 and 6 <= r2 <= 14:                             # statut : anneau fin
                    px[(xx, yy)] = I_WHITE
                elif cat == 1 and (abs(dx) + abs(dy) <= 5 or (abs(dx) <= 0.5 or abs(dy) <= 0.5) and r2 <= 30):
                    px[(xx, yy)] = I_WHITE                                 # physique : eclat a quatre branches
                elif cat == 2 and (r2 <= 4 or 12 <= r2 <= 22):            # speciale : point et cercle
                    px[(xx, yy)] = I_WHITE
        icons.append(px)
    return icons


def panel_slots(pos, w):
    x0, y0 = pos
    return [((y0 - PANEL_Y) // 8 + ty) * 32 + x0 // 8 + tx for ty in range(2) for tx in range(w // 8)]


def panel_art():
    """(tuiles uniques, entree par case, tuiles des 3 icones [3 x 3 x 2 cases x 32 o])."""
    px = panel_roles()
    badge = set(panel_slots(P_BADGE, 32))
    uniq, index, slots = [bytes(32)], {bytes(32): 0}, []
    for s in range(PANEL_SLOTS):
        ty, tx = divmod(s, 32)
        raw = bytearray(32)
        if s not in badge:
            for yy in range(8):
                for xx in range(8):
                    v = px.get((tx * 8 + xx, PANEL_Y + ty * 8 + yy))
                    if v:
                        raw[yy * 4 + xx // 2] |= v << (4 * (xx & 1))
        raw = bytes(raw)
        if raw not in index:
            index[raw] = len(uniq)
            uniq.append(raw)
        slots.append((PAL_BADGE if s in badge else PAL_FRAME) << 12 | index[raw])
    icons = bytearray()
    for icon in category_icons():
        for ty in range(2):
            for tx in range(3):
                raw = bytearray(32)
                for yy in range(8):
                    for xx in range(8):
                        x, y = tx * 8 + xx, ty * 8 + yy
                        v = icon.get((x, y)) or px.get((P_CAT[0] + x, P_CAT[1] + y), 0)
                        raw[yy * 4 + xx // 2] |= v << (4 * (xx & 1))
                icons += raw
    return uniq, slots, bytes(icons)


def text_width(d, glyphs):
    return sum(d.glyph(g)[2] for g in glyphs)


def render_details(blob, move, sel, badges, free, typ=None, ink=None, accent_of=None):
    """Modele du panneau : bloc details, attaque `move`, badge de l'emplacement `sel` -> (tampon 352 tuiles,
    couleurs des index 9-11 de la palette 11 : icone, icone sombre, contour / jauges = couleur du type).
    `ink` = (texte, libelles, ombre), defaut (blanc, gris, sombre) ; `accent_of` : contour selon le type."""
    from . import details
    d = details.Blob(blob)
    uniq, slots, icons = panel_art()
    buf = bytearray(b"".join(uniq[e & 0xFFF] for e in slots))
    text_ink, label_ink, shadow_ink = ink or (I_WHITE, I_LABEL, I_DARK)

    def writer(body):
        def put(x, y, v):
            put_nib(buf, x, y - PANEL_Y, body if v == 1 else shadow_ink)
        return put

    white, grey = writer(text_ink), writer(label_ink)
    d.text(white, d.name(move), *P_NAME)
    cat, power, acc = d.info(move)
    for k, (lab, val, top) in enumerate(((d.off_lab1, power, 255), (d.off_lab2, acc, 100))):
        cx, cy, cw, _ = CHIPS[k]
        d.text(grey, d.string(lab), cx + 5, CHIP_TEXT_Y)
        num = d.number(val, top)
        d.text(white, num, cx + cw - 5 - text_width(d, num), CHIP_TEXT_Y)
        for i in range(gauge_length(val, k)):
            for j in range(2):
                put_nib(buf, cx + GAUGE_X + i, GAUGE_Y + j - PANEL_Y, I_ACCENT)
    d.text(white, d.desc(move), P_NAME[0], P_DESC_Y)
    chosen = badges[sel]
    for k, s in enumerate(panel_slots(P_BADGE, 32)):
        for i in range(32):
            v = chosen[0][k * 32 + i] if chosen else 0
            buf[s * 32 + i] = (v & 15 or free) | (v >> 4 or free) << 4
    cat = min(cat, 2)
    for k, s in enumerate(panel_slots(P_CAT, 24)):
        buf[s * 32:s * 32 + 32] = icons[(cat * 6 + k) * 32:(cat * 6 + k + 1) * 32]
    if typ is None:
        typ = DIM
        if chosen:
            typ = badge_colour([(x >> sh) & 15 for x in chosen[0] for sh in (0, 4)], chosen[1])[0]
    return bytes(buf), {I_ICON: CATEGORY[cat][0], I_ICON_DK: CATEGORY[cat][1], I_ACCENT: (accent_of or accent)(typ)}


# ------------------------------------------------------------------------------------------------ copies
def blits():
    """Copies (sx0, sy0, dx0, dy0, w, h) fenetre bitmap du bas -> zone : 4 noms puis 4 PP (attaque choisie)."""
    names, pps = [], []
    for k, (px0, py0) in enumerate(PILLS):
        qx, qy = (k & 1) * 128, (k >> 1) * 48
        # nom centre a qx + 64 dans la fenetre, recentre sur la pastille, rogne a l'interieur du contour
        names.append((qx + 64 - 42 + 3, qy + 10, px0 + 3, Y0 + py0 + 1 - REGION_Y, PW - 6, PH - 2))
        # « PP xx/yy » occupe qx + 51 (Noire) ou qx + 53 (Noire 2) .. qx + 104, rangees qy + 28 .. qy + 38 : seule
        # cette zone est recopiee (PP_DST), a 2 px du contour de BOX_G5 de chaque cote
        dx, dy, w, h = PP_DST
        pps.append((qx + 51, qy + 26, dx, dy - REGION_Y, w, h))
    return names + pps


# ------------------------------------------------------------------------------------------------ couleurs
def mix(a: int, b: int, t: int) -> int:
    """Melange BGR555 composante par composante : a + ((b - a) * t + 128) >> 8 (t sur 256)."""
    out = 0
    for sh in (0, 5, 10):
        ca, cb = a >> sh & 31, b >> sh & 31
        out |= (ca + (((cb - ca) * t + 128) >> 8)) << sh
    return out


def pill_colours(b: int, selected: bool):
    """(contour, ombre, fond, reflet) comme le menu D : vive et eclaircie si choisie, attenuee sinon."""
    if selected:
        return WHITE, b, mix(b, WHITE, 31), mix(b, WHITE, 128)
    fill = mix(b, DIM, UNSEL_DIM)
    return mix(b, BLACK, 166), mix(fill, BLACK, 64), fill, mix(fill, WHITE, 46)


def badge_colour(pixels, palette):
    """Couleur dominante d'un badge (index le plus frequent hors 0, 14 contour, 15 blanc) ; DIM si aucun."""
    counts = [0] * 16
    for c in pixels:
        counts[c] += 1
    best, n = 0, 0
    for i in range(1, 14):
        if counts[i] > n:
            best, n = i, counts[i]
    return palette[best] if n else DIM, counts


def palettes(sel, types, badge_palette, badge_counts):
    """Palettes 10-15 (6 x 16 couleurs) et index libre du badge (fond = PANEL)."""
    base = [0] * 16
    for i, c in {**COLOURS, **CAT_COLOURS}.items():
        base[i] = c
    out = [list(badge_palette) if badge_palette else [0] * 16, list(base)]
    free = next((i for i in range(1, 16) if not badge_counts[i]), 1) if badge_palette else 1
    out[0][free] = COLOURS[I_PANEL]
    for k in range(4):
        p = list(base)
        p[I_OUTLINE], p[I_SHADE], p[I_FILL], p[I_HI] = pill_colours(types[k], k == sel)
        p[I_CUR], p[I_CUROUT] = (CURSOR, COLOURS[I_DARK]) if k == sel else (COLOURS[I_FRAME],) * 2
        out.append(p)
    return out, free


# ------------------------------------------------------------------------------------------------ modele
def nib(buf, x, y):
    b = buf[((y >> 3) * 32 + (x >> 3)) * 32 + (y & 7) * 4 + ((x & 7) >> 1)]
    return b >> 4 if x & 1 else b & 15


def put_nib(buf, x, y, v):
    a = ((y >> 3) * 32 + (x >> 3)) * 32 + (y & 7) * 4 + ((x & 7) >> 1)
    buf[a] = (buf[a] & 0x0F) | v << 4 if x & 1 else (buf[a] & 0xF0) | v


def render(bitmap: bytes, badges, sel: int, move_types=None):
    """Modele du rendu : `bitmap` = fenetre 32 x 12 tuiles du bas ; `badges[k]` = (256 octets des 8 tuiles,
    palette 16 couleurs) ou None ; `move_types[k]` = type de l'attaque (palette OSC) ou None (couleur du badge)
    -> (tampon 256 tuiles, palettes 10-15)."""
    uniq, slots = art()
    buf = bytearray(b"".join(uniq[e & 0xFFF] for e in slots))
    bl = blits()
    for sx0, sy0, dx0, dy0, w, h in bl[:4]:
        _copy(bitmap, buf, sx0, sy0, dx0, dy0, w, h)
    types, counts = [], []
    for b in badges:
        if b is None:
            types.append(DIM)
            counts.append([0] * 16)
            continue
        pixels = [(x >> s) & 15 for x in b[0] for s in (0, 4)]
        c, n = badge_colour(pixels, b[1])
        types.append(c)
        counts.append(n)
    for k, t in enumerate(move_types or ()):
        if t is not None and t < len(TYPE_COLOURS):
            types[k] = TYPE_COLOURS[t]
    chosen = badges[sel]
    pals, free = palettes(sel, types, chosen[1] if chosen else None, counts[sel])
    _copy(bitmap, buf, *bl[4 + sel])
    for k, s in enumerate(badge_slots()):
        for i in range(32):
            v = chosen[0][k * 32 + i] if chosen else 0
            lo, hi = v & 15 or free, v >> 4 or free
            buf[s * 32 + i] = lo | hi << 4
    return bytes(buf), pals


def _copy(src, dst, sx0, sy0, dx0, dy0, w, h):
    for y in range(h):
        for x in range(w):
            v = FONT.get(nib(src, sx0 + x, sy0 + y))
            if v:
                put_nib(dst, dx0 + x, dy0 + y, v)


def pack_halfwords(values):
    values = list(values) + [0] * (len(values) % 2)
    return struct.pack(f"<{len(values)}H", *values)
