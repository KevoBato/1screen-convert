# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Compositeur Gen 4 (Platine) : barre de combat sur l'ecran du haut, recomposee depuis les SPRITES du bas.

Platine dessine noms, PP, badges de type et libelles du combat en sprites (OAM du moteur B, tuiles OBJ en
0x06600000, mode 1D), pas dans une fenetre bitmap comme Noire / Noire 2. Ce module lit ces sprites, reconnait la
page (commandes ou attaques), et recompose leurs pixels dans une barre OSC opaque (« facon HGSS, sans
transparence ») dessinee sur BG2 du haut, libre pendant la saisie (releve PT-C2-1).

Roles reconnus par la geometrie, sans adresse de jeu :
- badge de type = sprite 32 x 16 de priorite 1 ; son nom = sprites a y - 16 dans la meme moitie ; ses PP =
  sprites a la meme hauteur, a droite du badge ;
- curseur = coins 16 x 16 d'une meme palette (le coin non retourne donne la case choisie) ;
- page de commandes = icone 32 x 32 de priorite 1 et aucun badge ; libelles = sprites 8/16 de haut restants.

Ce module est le MODELE (reference des tests du programme ARM) : `parse`, `classify`, `render_moves`,
`render_commands`.
"""
from __future__ import annotations

import dataclasses
import struct

from . import attack_bar as ab
from . import oscfont

SHAPES = {(0, 0): (8, 8), (0, 1): (16, 16), (0, 2): (32, 32), (0, 3): (64, 64), (1, 0): (16, 8), (1, 1): (32, 8),
          (1, 2): (32, 16), (1, 3): (64, 32), (2, 0): (8, 16), (2, 1): (8, 32), (2, 2): (16, 32), (2, 3): (32, 64)}

# palettes du haut (releve PT-C2-1 : BG3 256 couleurs n'utilise que 0-127, BG1 utilise 0, 10, 11)
PAL_BADGE, PAL_FRAME, PAL_PILL0 = 8, 9, 12
# couleurs du texte des sprites (releve PT-C2-1 / pt-att) -> index OSC
NAME_INK = {7: ab.I_WHITE, 8: ab.I_WHITE, 9: ab.I_DARK}         # noms : 7-8 corps (deux tons), 9 contour (releve encres-noms.png)
PP_INK = {1: ab.I_WHITE, 2: ab.I_DARK}                             # PP : 1 corps, 2 ombre
# libelles (commandes, ANNULER) : un triplet par bouton (corps, clair, contour) = 1-3, 4-6, 7-9, 10-12
LABEL_INK = {i: (ab.I_DARK if i % 3 == 0 else ab.I_WHITE) for i in range(1, 13)}


class Sprite:
    __slots__ = ("i", "x", "y", "w", "h", "tile", "pal", "prio", "hf", "vf")

    def __init__(self, i, x, y, w, h, tile, pal, prio, hf, vf):
        self.i, self.x, self.y, self.w, self.h = i, x, y, w, h
        self.tile, self.pal, self.prio, self.hf, self.vf = tile, pal, prio, hf, vf


def parse(oam: bytes):
    """OAM du moteur B (1 Ko) -> sprites visibles (y < 192), x signe sur 9 bits, sans les sprites affines."""
    out = []
    for i in range(128):
        a0, a1, a2 = struct.unpack_from("<3H", oam, 8 * i)
        if a0 & 0x300 != 0:                                         # affine ou desactive
            continue
        y = a0 & 0xFF
        if y >= 192:
            continue
        shape, size = a0 >> 14, a1 >> 14
        if shape == 3:
            continue
        w, h = SHAPES[(shape, size)]
        x = a1 & 0x1FF
        x = x - 512 if x >= 256 else x
        out.append(Sprite(i, x, y, w, h, a2 & 0x3FF, a2 >> 12, a2 >> 10 & 3, a1 >> 12 & 1, a1 >> 13 & 1))
    return out


# page des attaques : rangees du curseur (centre du coin haut gauche + 8) ; releves pt-att (case 0 : 31),
# pt-annuler (case vide du bas : 95), bouton ANNULER (bas de l'ecran, libelle a y 170)
ROW1_CY, CANCEL_CY, CANCEL_SPRITE_Y = 60, 130, 150
# libelle ANNULER recopie dans la boite blanche quand il est choisi : corps et clair en encre sombre, contour omis
CANCEL_INK = {i: ab.I_DARK for i in range(1, 13) if i % 3}


def cursor_sprites(sprites):
    corners = [s for s in sprites if (s.w, s.h) == (16, 16) and s.prio == 0]
    pals = {}
    for s in corners:
        pals.setdefault(s.pal, []).append(s)
    return next((g for g in pals.values() if len(g) == 4 and sorted((c.hf, c.vf) for c in g)
                 == [(0, 0), (0, 1), (1, 0), (1, 1)]), [])


def cancel_label(sprites):
    """Sprites du libelle ANNULER (bas de l'ecran, priorite 0, hors curseur)."""
    used = {s.i for s in cursor_sprites(sprites)}
    return [s for s in sprites if s.prio == 0 and s.i not in used and s.y >= CANCEL_SPRITE_Y]


def classify(sprites):
    """-> ("moves", cells, sel) | ("commands", labels, sel) | (None, None, None).
    cells : liste triee (rangee, colonne) de dict(badge, names, pps) ; sel : index de case, 4 = ANNULER, None."""
    badges = [s for s in sprites if (s.w, s.h) == (32, 16) and s.prio == 1]
    corners = [s for s in sprites if (s.w, s.h) == (16, 16) and s.prio == 0]
    pals = {}
    for s in corners:
        pals.setdefault(s.pal, []).append(s)
    cursor = next((g for g in pals.values() if len(g) == 4 and sorted((c.hf, c.vf) for c in g)
                   == [(0, 0), (0, 1), (1, 0), (1, 1)]), [])
    used = {s.i for s in cursor}
    if badges:
        cells = []
        # rangee arrondie a 32 px : HeartGold place la colonne de droite 1 px plus haut que celle de gauche
        for b in sorted(badges, key=lambda s: ((s.y + 8) // 32, s.x)):
            half = 0 if b.x < 128 else 128
            names = [s for s in sprites if s.y == b.y - 16 and half <= s.x < half + 128 and s.i not in used
                     and s.prio == 0]
            pps = [s for s in sprites if s.y == b.y and b.x + 32 <= s.x < half + 128 and s.prio == 0
                   and s.i not in used]
            cells.append(dict(badge=b, names=names, pps=pps))
        sel = None
        if cursor:                                                   # case sous le curseur (vide comprise), 4 = ANNULER
            tl = next(c for c in cursor if (c.hf, c.vf) == (0, 0))
            cx, cy = tl.x + 8, tl.y + 8
            sel = 4 if cy >= CANCEL_CY else (2 if cy >= ROW1_CY else 0) + (1 if cx + 8 >= 128 else 0)
        return "moves", cells, sel
    icon = [s for s in sprites if (s.w, s.h) == (32, 32) and s.prio == 1]
    if icon:
        labels = [s for s in sprites if s.prio == 0 and s.h == 16 and s.i not in used]
        groups = _groups(labels)
        return "commands", groups, _cmd_sel(groups, cursor)
    return None, None, None


def _groups(sprites):
    """Sprites contigus sur une meme ligne -> groupes [(x0, y, sprites)] tries par position."""
    out = []
    for s in sorted(sprites, key=lambda s: (s.y, s.x)):
        if out and out[-1][1] == s.y and out[-1][2][-1].x + out[-1][2][-1].w == s.x:
            out[-1][2].append(s)
        else:
            out.append((s.x, s.y, [s]))
    return out


# commandes de Platine : ATTAQUE (grand bouton du haut), puis SAC, FUITE, POKeMON en bas (gauche, centre, droite) ;
# index rendu = pastille de la grille 2 x 2 : 0 ATTAQUE, 1 SAC, 2 POKeMON, 3 FUITE
CMD_ORDER = ("ATTAQUE", "SAC", "POKEMON", "FUITE")


# Navigation 2 x 2 (ATTAQUE SAC / POKeMON FUITE) traduite en touches natives de Platine. Deplacements natifs releves en
# jeu (PT-G4-1, curseur du bas) : ATTAQUE : gauche -> SAC, droite / bas -> POKeMON ; SAC : haut -> ATTAQUE,
# droite -> FUITE ; FUITE : gauche -> SAC, droite -> POKeMON, haut -> ATTAQUE ; POKeMON : gauche -> FUITE,
# haut -> ATTAQUE, bas -> rien. Pour chaque choix (0 ATTAQUE, 1 SAC, 2 POKeMON, 3 FUITE) : touche native a envoyer
# pour (droite, gauche, haut, bas) de la grille 2 x 2 ; 0 = pas de case dans cette direction (touche avalee).
RIGHT, LEFT, UP, DOWN = 0x10, 0x20, 0x40, 0x80
CMD_REMAP = ((LEFT, 0, 0, RIGHT),        # ATTAQUE : droite -> SAC, bas -> POKeMON
             (0, UP, 0, RIGHT),          # SAC : gauche -> ATTAQUE, bas -> FUITE
             (LEFT, 0, UP, 0),           # POKeMON : droite -> FUITE, haut -> ATTAQUE
             (0, RIGHT, LEFT, 0))        # FUITE : gauche -> POKeMON, haut -> SAC


def remap_keys(sel, keys: int) -> int:
    """Touches (masque DS) vues par le jeu quand la barre de commandes est affichee avec le choix `sel`."""
    if sel is None or not 0 <= sel < 4:
        return keys
    out = keys & ~0xF0
    for i, bit in enumerate((RIGHT, LEFT, UP, DOWN)):
        if keys & bit:
            out |= CMD_REMAP[sel][i]
    return out


def cmd_role(group):
    x0, y, sp = group
    cx = x0 + sum(s.w for s in sp) // 2
    if y < 120:
        return 0                                                     # ATTAQUE
    return 1 if cx < 85 else (3 if cx < 170 else 2)                  # SAC, FUITE (centre), POKeMON (droite)


def _cmd_sel(groups, cursor):
    if not cursor:
        return None
    tl = next(c for c in cursor if (c.hf, c.vf) == (0, 0))
    br = next(c for c in cursor if (c.hf, c.vf) == (1, 1))
    cx, cy = (tl.x + br.x + 16) // 2, (tl.y + br.y + 16) // 2
    return 0 if cy < 120 else (1 if cx < 85 else (3 if cx < 170 else 2))


# ------------------------------------------------------------------------------------------------ pixels
def sprite_pixels(s: Sprite, obj: bytes, step: int = 32):
    """(x, y, index) des pixels non transparents d'un sprite 4 bits en mode 1D."""
    tw = s.w // 8
    for ty in range(s.h // 8):
        for tx in range(tw):
            base = s.tile * step + (ty * tw + tx) * 32
            for py in range(8):
                for px in range(8):
                    b = obj[base + py * 4 + px // 2] if base + py * 4 + px // 2 < len(obj) else 0
                    v = b >> 4 if px & 1 else b & 15
                    if v:
                        x, y = tx * 8 + px, ty * 8 + py
                        yield (s.w - 1 - x if s.hf else x) + s.x, (s.h - 1 - y if s.vf else y) + s.y, v


def ink(sprites, obj, colours):
    """Pixels d'encre d'un groupe : {(x, y): index OSC} (couleurs hors table ignorees) et boite englobante."""
    px = {}
    for s in sprites:
        for x, y, v in sprite_pixels(s, obj):
            if v in colours:
                px[(x, y)] = colours[v]
    if not px:
        return px, None
    xs, ys = [p[0] for p in px], [p[1] for p in px]
    return px, (min(xs), min(ys), max(xs), max(ys))


def blit_centred(buf, px, bbox, rect):
    """Pose `px` centre dans `rect` (x, y, w, h, coordonnees ecran), rogne au rectangle."""
    if not px:
        return
    x0, y0, x1, y1 = bbox
    rx, ry, rw, rh = rect
    dx = rx + (rw - (x1 - x0 + 1)) // 2 - x0
    dy = ry + (rh - (y1 - y0 + 1)) // 2 - y0
    for (x, y), v in px.items():
        X, Y = x + dx, y + dy
        if rx <= X < rx + rw and ry <= Y < ry + rh:
            ab.put_nib(buf, X, Y - ab.REGION_Y, v)


# ------------------------------------------------------------------------------------------------ art
def _remap(entry):
    pal, t = entry >> 12, entry & 0xFFF
    pal = {ab.PAL_BADGE: PAL_BADGE, ab.PAL_FRAME: PAL_FRAME}.get(pal, pal)
    return pal << 12 | t


def key_rect():
    """Touche de la languette (x, y, largeur, hauteur), placee comme sur la barre de Noire (attack_bar.roles)."""
    tx, th, _tw, _tht = ab.TAB
    return tx + 7, ab.Y0 - th + 3, 10, 9


# « L » de la touche : jambage de 5 px et pied de 4 px, centre dans l'interieur de la touche (8 x 7)
L_GLYPH = ((3, 2), (3, 3), (3, 4), (3, 5), (3, 6), (4, 6), (5, 6), (6, 6))


def tab_pixels():
    """Languette « L Info » au-dessus de la barre, a gauche (meme forme que celle de Noire), touche L : details
    tant que L est maintenue (retour utilisateur 2026-12-02 : « la languette L pour la description, visible, et
    qu'elle fonctionne avec la touche L »). Touche sombre a liseré clair, lettre blanche (theme HGSS)."""
    px = {p: v for p, v in ab.roles().items() if p[1] < ab.Y0}
    kx, ky, kw, kh = key_rect()
    key = ab.rounded(kx, ky, kw, kh, 1)
    for p in key:
        px[p] = (-1, ab.I_DARK)
    for p in ab.edge(key):
        px[p] = (-1, ab.I_LIGHT)
    for dx, dy in L_GLYPH:
        px[(kx + dx, ky + dy)] = (-1, ab.I_WHITE)
    return px


# Boite blanche (badge de type + PP) elargie d'un pixel de chaque cote par rapport a celle de Noire (attack_bar.BOX) :
# les PP du jeu font jusqu'a 51 px de large (« PP 34/35 », ombre comprise) et touchaient presque le bord (1 px de blanc
# a gauche ; retour utilisateur 2026-12-02 « les lettres PP touchent le bord du carre blanc »). Meme centre (le badge
# reste centre), 56 px de blanc au lieu de 54 : 2 px a gauche, 3 px a droite. Il reste 2 px de cadre a droite.
BOX = (ab.BOX[0] - 1, ab.BOX[1], ab.BOX[2] + 2, ab.BOX[3])
PP_RECT = (BOX[0] + 2, ab.Y0 + 22, BOX[2] - 4, 18)                 # zone de centrage des PP (marge de 1 px)
CANCEL_RECT = (BOX[0] + 2, ab.Y0 + BOX[1] + 2, BOX[2] - 4, BOX[3] - 4)


def box_pixels():
    """Boite blanche elargie : fond, contour sombre, liseré du haut (comme attack_bar.roles)."""
    bx, by, bw, bh = BOX
    panel = ab.rounded(bx, ab.Y0 + by, bw, bh, 2)
    px = {p: (-1, ab.I_PANEL) for p in panel}
    px.update({p: (-1, ab.I_DARK) for p in ab.edge(panel)})
    px.update({(x, ab.Y0 + by + 1): (-1, ab.I_RED) for x in range(bx + 3, bx + bw - 3)})
    return px


def moves_art():
    """Art de la barre des attaques : barre de Noire (y >= Y0), boite blanche elargie (box_pixels) + languette
    « L Info » (tab_pixels)."""
    px = {p: v for p, v in ab.roles().items() if p[1] >= ab.Y0}
    px.update(box_pixels())
    px.update(tab_pixels())
    return _art(px, set(ab.badge_slots()))


# fenetre 0 sur la page des attaques : la languette (sprites et BG1 masques dessous, comme sous la barre)
TAB_WINDOW = ((ab.TAB[0] << 8 | ab.TAB[0] + ab.TAB[2]), ((ab.Y0 - ab.TAB[1]) << 8 | ab.Y0))


def _art(px, badge):
    uniq, index, slots = [bytes(32)], {bytes(32): 0}, []
    for s in range(ab.SLOTS):
        ty, tx = divmod(s, 32)
        groups = {px[(tx * 8 + x, ab.REGION_Y + ty * 8 + y)][0] for y in range(8) for x in range(8)
                  if (tx * 8 + x, ab.REGION_Y + ty * 8 + y) in px}
        pills = groups - {-1}
        if len(pills) > 1:
            raise ValueError(f"case {s} : deux pastilles {pills}")
        pal = PAL_BADGE if s in badge else (PAL_PILL0 + pills.pop() if pills else PAL_FRAME)
        raw = bytearray(32)
        if s not in badge:
            for y in range(8):
                for x in range(8):
                    g_i = px.get((tx * 8 + x, ab.REGION_Y + ty * 8 + y))
                    if g_i:
                        raw[y * 4 + x // 2] |= g_i[1] << (4 * (x & 1))
        raw = bytes(raw)
        if raw not in index:
            index[raw] = len(uniq)
            uniq.append(raw)
        slots.append(pal << 12 | index[raw])
    return uniq, slots


# Couleurs de la refonte HGSS (menu D elargi valide, planche UI-WD-8), sur la construction de la barre de Noire
# (retour utilisateur 2026-12-01 : « les couleurs de la version HGSS etaient tres bien, on peut juste adapter au
# format de celle de Noire »).
def hx(s):
    return ab.bgr(s)


EDGE, FRAME_HG, FRAME_LO, GOLD_HI, GOLD_LO, PAPER, PAPER_LINE = (hx("#202028"), hx("#606068"), hx("#505058"),
                                                                 hx("#f8d868"), hx("#e8a038"), hx("#f8f8f8"),
                                                                 hx("#9898a0"))
# (haut, bas) des pastilles : normale vive, choisie pastel (ATTAQUE, SAC, POKeMON, FUITE)
HG_PILLS = (((hx("#e07888"), hx("#d85068")), (hx("#f0c8d0"), hx("#e8b0b8"))),
            ((hx("#e0a858"), hx("#d89028")), (hx("#f0d8c0"), hx("#e8d0a0"))),
            ((hx("#70b070"), hx("#48a048")), (hx("#c8e0c8"), hx("#b0d0b0"))),
            ((hx("#6098d0"), hx("#3878c8")), (hx("#c0d8e8"), hx("#a8c0e0"))))
THEME = {ab.I_DARK: EDGE, ab.I_FRAME: FRAME_HG, ab.I_LIGHT: GOLD_HI, ab.I_LOW: GOLD_LO, ab.I_WHITE: hx("#f8f8f8"),
         ab.I_PANEL: PAPER, ab.I_RED: GOLD_LO, ab.I_KEY: PAPER_LINE}
PP_INK_WHITE = {1: ab.I_DARK, 2: ab.I_KEY}                         # PP sur la boite blanche : encre sombre
EMPTY = hx("#808088")                                               # case d'attaque vide


def two_tone(top, bottom, selected):
    """(contour, ombre, fond, reflet) d'une pastille facon HGSS : haut clair, bas fonce, contour sombre."""
    return EDGE, ab.mix(bottom, EDGE, 40), bottom, top


def type_tones(c):
    """Ton haut / bas d'une couleur de type : bas = couleur, haut eclairci (comme les pastilles HGSS)."""
    return ab.mix(c, hx("#f8f8f8"), 70), c


def themed(row):
    out = list(row)
    for i, c in THEME.items():
        out[i] = c
    return out


# ---- commandes : art du menu D de Noire (data/wide_d_bar.json), recolore ; libelles dans la langue de la ROM
def _bar_json(lang: str = "fr"):
    from . import labels
    return labels.bar(lang)


# index des palettes 11 / 12 de la barre de Noire : 1 bord, 2 cadre, 3 cadre clair / bas, 4 panneau, 5 liseré du
# panneau, 6 / 5 blanc ; pastilles : (contour, ombre, fond, reflet) = 11:7-10 ATTAQUE, 11:11-14 SAC, 12:6-9 POKeMON,
# 12:10-13 FUITE
BAR_PILLS = ((0, 7), (0, 11), (1, 6), (1, 10))


def commands_palettes(sel):
    p11 = [0] * 16
    p12 = [0] * 16
    for p in (p11, p12):
        p[1], p[2] = EDGE, FRAME_HG
    p11[3], p12[3] = GOLD_HI, FRAME_LO
    p11[4] = p12[4] = PAPER
    p11[5] = GOLD_LO
    p11[6] = p12[5] = hx("#f8f8f8")
    for k, (row, i0) in enumerate(BAR_PILLS):
        top, bottom = HG_PILLS[k][1 if k == sel else 0]
        (p11, p12)[row][i0:i0 + 4] = list(two_tone(top, bottom, k == sel))
    return p11, p12


# ------------------------------------------------------------------------------------------------ rendu
def _base(art):
    uniq, slots = art
    return bytearray(b"".join(uniq[e & 0xFFF] for e in slots)), [_remap(e) for e in slots]


TEXT_DY = 6                                                          # haut des capitales dans la pastille (= libelles)
# styles de texte essayes (maquette closure02/maquette_pt_styles.py) : (bord, encre du corps, encre du bord)
TEXT_STYLES = {
    "ombre": (oscfont.SHADOW_EDGE, ab.I_WHITE, ab.I_DARK),        # = libelles ATTAQUE / FUITE (retenu)
    "contour": (oscfont.OUTLINE_EDGE, ab.I_WHITE, ab.I_DARK),
    "ombre-teintee": (oscfont.SHADOW_EDGE, ab.I_WHITE, ab.I_SHADE),
    "encre-sombre": (oscfont.SHADOW_EDGE, ab.I_DARK, ab.I_HI),
}
TEXT_STYLE = "ombre"


def draw_name(buf, text, rect, style=None, da=None):
    """Nom en police OSC (libelles du menu D), centre en largeur, ligne de base des libelles. False si hors police.
    `da` : dessin de la barre (encres du nom, DA.name_body / name_rim) ; None = OSC."""
    edge, body, rim = TEXT_STYLES[style or TEXT_STYLE]
    if da is not None and da.name != "osc":
        body, rim = da.name_body, da.name_rim
    rx, ry, rw, rh = rect
    r = oscfont.fit(text, rw - 6, edge=edge)
    if r is None:
        return False
    px, w = r
    x0 = rx + (rw - w) // 2 + (1 if edge is oscfont.OUTLINE_EDGE else 0)
    y0 = ry + TEXT_DY
    for (x, y), v in px.items():
        X, Y = x0 + x, y0 + y
        if rx <= X < rx + rw and ry <= Y < ry + rh:
            ab.put_nib(buf, X, Y - ab.REGION_Y, body if v == oscfont.BODY else rim)
    return True


NAME_BODY = (7, 8)                                                   # encres du corps des noms (police n 2 du jeu)


def name_hash(cell, obj: bytes) -> int:
    """Empreinte des pixels du nom d'une case (encres 7 et 8 de ses sprites), cf. gen4_names.pixel_hash."""
    from .gen4_names import pixel_hash
    return pixel_hash({(x, y) for s in cell["names"] for x, y, v in sprite_pixels(s, obj) if v in NAME_BODY})


def type_colour(osc_type: int) -> int:
    """Couleur OSC d'un type (index de attack_bar.TYPE_COLOURS) ; DIM si inconnu."""
    return ab.TYPE_COLOURS[osc_type] if 0 <= osc_type < len(ab.TYPE_COLOURS) else ab.DIM


def render_moves(sprites, obj: bytes, objpal: bytes, names=None, style=None, table=None, da=None):
    """Modele, page des attaques -> (tampon 256 tuiles, entrees de carte, palettes {rangee: 16 couleurs}) ou None.
    `table` : {empreinte: gen4_names.Entry} (table construite a la conversion) : nom reconnu -> nom de la ROM en
    police OSC et couleur de son type ; non reconnu -> pixels du nom du jeu recopies, couleur neutre (DIM).
    Sans table (maquettes) : `names` (4 noms) et couleur du badge. `da` : dessin de la barre (da_of), OSC par
    defaut."""
    d = da or da_of("osc")
    page, cells, sel = classify(sprites)
    if page != "moves":
        return None
    buf, slots = _base(moves_art_of(d))
    types, empty, counts, badge_pal = [], [], [], []
    for k in range(4):
        c = cells[k] if k < len(cells) else None
        if c is None:
            types.append(EMPTY)
            empty.append(True)
            counts.append([0] * 16)
            badge_pal.append(None)
            continue
        b = c["badge"]
        pal = [int.from_bytes(objpal[b.pal * 32 + 2 * i:][:2], "little") for i in range(16)]
        pix = [v for _, _, v in sprite_pixels(b, obj)]
        colour, n = ab.badge_colour(pix + [0] * (512 - len(pix)), pal)
        counts.append(n)
        badge_pal.append(pal)
        x0, py0 = d.pills[k]
        if table is not None:
            e = table.get(name_hash(c, obj))
            name = e.name if e else None
            colour = type_colour(e.osc_type) if e else ab.DIM
        else:
            name = names[k] if names and k < len(names) else None
        types.append(colour)
        empty.append(False)
        if not (name and draw_name(buf, name, (x0, ab.Y0 + py0, d.pw, d.ph), style, d)):
            px, bbox = ink(c["names"], obj, d.name_ink)
            blit_centred(buf, px, bbox, (x0 + 3, ab.Y0 + py0 + 1, d.pw - 6, d.ph - 2))
    s = sel if sel is not None and sel < len(cells) else None
    base = base_row_of(d)
    if s is not None:
        c = cells[s]
        px, bbox = ink(c["pps"], obj, d.pp_ink)
        blit_centred(buf, px, bbox, d.pp_rect)
        badge_row = list(badge_pal[s])
        free = next((i for i in range(1, 16) if not counts[s][i]), 1)
        free2 = free
        if d.badge_row0 >= 0:                                        # rangee 0 du badge = bord de l'onglet
            free2 = next((i for i in range(free + 1, 16) if not counts[s][i]), free)
            badge_row[free2] = d.badge_row0
        badge_row[free] = d.badge_bg
        bp = {(x - c["badge"].x, y - c["badge"].y): v for x, y, v in sprite_pixels(c["badge"], obj)}
        for k, slot in enumerate(d.badge_slots):
            ty, tx = divmod(k, 4)
            for y in range(8):
                for x in range(8):
                    v = bp.get((tx * 8 + x, ty * 8 + y), 0) or (free2 if k < 4 and y == 0 else free)
                    a = slot * 32 + y * 4 + x // 2
                    buf[a] = (buf[a] & 0xF0) | v if not x & 1 else (buf[a] & 0x0F) | v << 4
    else:                                                            # case vide ou ANNULER
        if d.fill_empty:                                             # boite pleine (panneau)
            for slot in d.badge_slots:
                buf[slot * 32:slot * 32 + 32] = bytes([ab.I_PANEL | ab.I_PANEL << 4]) * 32
        badge_row = list(base)                                       # cases du badge = palette du cadre
        if sel == 4:
            px, bbox = ink(cancel_label(sprites), obj, d.cancel_ink)
            blit_centred(buf, px, bbox, d.cancel_rect)
    hl = sel if sel is not None and sel < 4 else None                 # case mise en avant (vide comprise)
    rows = {PAL_BADGE: badge_row, PAL_FRAME: list(base)}
    for k in range(4):
        r = list(base)
        r[ab.I_OUTLINE], r[ab.I_SHADE], r[ab.I_FILL], r[ab.I_HI] = key_tones_of(d, types[k], k == hl, empty[k])
        r[ab.I_CUR], r[ab.I_CUROUT] = d.cursor_on if k == hl else (d.cursor_off,) * 2
        rows[PAL_PILL0 + k] = r
    return bytes(buf), slots, rows


def render_commands(sprites, obj: bytes, lang: str = "fr"):
    """Modele, page de commandes -> (tampon, entrees de carte, palettes) ou None. Art du menu D de Noire,
    libelles dans la langue `lang` (labels.py)."""
    page, groups, sel = classify(sprites)
    if page != "commands":
        return None
    sel = 0 if sel is None else sel                                  # curseur pas encore affiche : ATTAQUE (jeu)
    buf, slots, _ = render_commands_art(lang)
    p11, p12 = commands_palettes(sel)
    return bytes(buf), slots, {PAL_FRAME: p11, PAL_PILL0: p12}


def render_commands_art(lang: str = "fr"):
    """Art de la page de commandes (independant de la selection) -> (tampon, entrees, None)."""
    d = _bar_json(lang)
    tiles = bytes.fromhex(d["tiles"])
    buf = bytearray(ab.SLOTS * 32)
    slots = [0] * ab.SLOTS
    row_off = d["row0"] - ab.REGION_ROW0
    for k, e in enumerate(d["map"]):
        if e is None:
            continue
        ty, tx = divmod(k, d["cols"])
        s = (ty + row_off) * 32 + tx + d["col0"]
        t = (e & 0x3FF) - d["tile_base"]
        raw = bytearray(tiles[t * 32:t * 32 + 32])
        if e & 0x400:                                               # retournement horizontal
            raw = bytearray(((b & 15) << 4 | b >> 4) for r in range(8) for b in raw[r * 4:r * 4 + 4][::-1])
        if e & 0x800:
            raw = bytearray(b"".join(bytes(raw[r * 4:r * 4 + 4]) for r in range(7, -1, -1)))
        buf[s * 32:s * 32 + 32] = raw
        slots[s] = (PAL_FRAME if e >> 12 == d["pal_top"] else PAL_PILL0) << 12 | s
    return bytes(buf), slots, None


# ------------------------------------------------------------------------------------------------ details (Y)
# Panneau de details de Platine : construction de celui de Noire (attack_bar.panel_art / render_details), theme
# blanc facon HGSS : texte sombre a ombre grise sur fond blanc, libelles gris, cases claires, contour et jauges a la
# couleur du type (sans eclaircissement, le fond est clair). Palette : indices 9-14 de la palette du cadre (inutilises
# par la barre), badge = palette 8 (celle du badge de la boite).
PANEL_INK = (ab.I_DARK, ab.I_LABEL, ab.I_KEY)
PANEL_FIXED = {ab.I_LABEL: hx("#707078"), ab.I_CHIP: hx("#e8e8f0"), ab.I_CHIP_LINE: hx("#b8b8c0")}


def panel_accent(colour: int) -> int:
    return colour


def render_details(blob: bytes, move: int, badge_tiles: bytes, osc_type: int):
    """Modele du panneau (Y) : `badge_tiles` = 8 tuiles du badge telles que dans la boite (fond deja applique)
    -> (tampon 352 tuiles, {index: couleur} a ecrire dans la palette du cadre)."""
    buf, cols = ab.render_details(blob, move, 0, [(badge_tiles, None)], ab.I_PANEL, typ=type_colour(osc_type),
                                  ink=PANEL_INK, accent_of=panel_accent)
    cols = dict(cols)
    cols.update(PANEL_FIXED)
    return buf, cols


def panel_map():
    """Entrees de carte du panneau (rangees attack_bar.PANEL_ROW0..) : palette Gen 4 << 12 | case."""
    uniq, slots, _ = ab.panel_art()
    return [_remap(e) for e in slots]


# ------------------------------------------------------------------------------------------------ dessins
@dataclasses.dataclass(frozen=True)
class DA:
    """Dessin de la barre Gen 4, lu par le modele et par le programme ARM (gen4_wide) : « osc » (HeartGold /
    SoulSilver ; Platine jusqu'a rc.5), « platine » (platine_da.py, choix de l'utilisateur 2026-12-03) ou « hgss »
    (hgss_da.py, variantes HeartGold crossover-x9 / SoulSilver barre-attaques, choix de l'utilisateur 2026-12-04)."""
    name: str
    pills: tuple                             # coin de chaque touche, relatif a la barre (x, y)
    pw: int                                  # largeur, hauteur d'une touche (centrage du nom)
    ph: int
    pp_rect: tuple                           # PP du jeu centres dans ce rectangle (ecran)
    cancel_rect: tuple                       # libelle ANNULER choisi
    tab_window: tuple                        # fenetre 0 de la page des attaques (WIN0H, WIN0V)
    badge_slots: tuple                       # 8 cases du badge (rangee du haut, puis du bas)
    name_ink: dict                           # encres des noms recopies du jeu -> index
    pp_ink: dict
    cancel_ink: dict
    name_body: int                           # index du nom en police OSC : corps, ombre
    name_rim: int
    cursor_on: tuple                         # (crochets / curseur, contour) de la case choisie
    cursor_off: int                          # les memes index sur les autres cases
    badge_bg: int                            # fond du badge (index libre de sa palette)
    badge_row0: int                          # rangee 0 du badge (2e index libre), -1 : comme le fond
    fill_empty: bool                         # aucune attaque choisie : cases du badge remplies (sinon dessin garde)
    remap: bool = True                       # croix remappee en 2 x 2 sur la page de commandes (False : le menu
    #                                          du jeu est deja en 2 x 2, x7 de HeartGold / SoulSilver)


OSC = DA("osc", ab.PILLS, ab.PW, ab.PH, PP_RECT, CANCEL_RECT, TAB_WINDOW, tuple(ab.badge_slots()), NAME_INK,
         PP_INK_WHITE, CANCEL_INK, ab.I_WHITE, ab.I_DARK, (GOLD_HI, EDGE), FRAME_HG, PAPER, -1, True)


def _platine():
    from . import platine_da as p
    return DA("platine", p.PILLS, p.MOVE_W, p.KEY_H, p.PP_RECT, p.CANCEL_RECT, p.TAB_WINDOW,
              tuple(p.badge_slots()), {7: p.I_INK, 8: p.I_INK, 9: p.I_INK_SH}, {1: p.I_DARK, 2: p.I_INK_SH},
              CANCEL_INK, p.I_INK, p.I_INK_SH, p.CURSOR_ON, p.CURSOR_OFF, p.CREAM, p.EDGE, False)


def _hgss():
    from . import hgss_da as h
    return DA("hgss", h.PILLS, h.MOVE_W, h.KEY_H, h.PP_RECT, h.CANCEL_RECT, h.TAB_WINDOW,
              tuple(h.badge_slots()), {7: h.I_INK, 8: h.I_INK, 9: h.I_INK_SH}, {1: h.I_INK, 2: h.I_INK_SH},
              CANCEL_INK, h.I_INK, h.I_INK_SH, h.CURSOR_ON, h.CURSOR_OFF, h.PAPER, -1, False, False)


STYLES = ("osc", "platine", "hgss")


def da_of(name: str = "osc") -> DA:
    if name == "osc":
        return OSC
    if name == "platine":
        return _platine()
    if name == "hgss":
        return _hgss()
    raise ValueError(f"dessin inconnu : {name!r}")


def _module(d: DA):
    """Module du dessin `d` (hors OSC)."""
    if d.name == "platine":
        from . import platine_da as p
        return p
    if d.name == "hgss":
        from . import hgss_da as h
        return h
    raise ValueError(f"dessin inconnu : {d.name!r}")


def moves_art_of(d: DA):
    if d.name == "osc":
        return moves_art()
    return _module(d).moves_art()


def commands_art_of(d: DA, lang: str = "fr"):
    """(tampon 256 tuiles, entrees palette << 12 | case) de la page de commandes."""
    if d.name == "osc":
        buf, slots, _ = render_commands_art(lang)
        return buf, slots
    return _module(d).commands_art(lang)


def commands_palettes_of(d: DA, sel):
    """(palette 9, palette 12) de la page de commandes pour le choix `sel`."""
    if d.name == "osc":
        return commands_palettes(sel)
    return _module(d).commands_palettes(sel)


def base_row_of(d: DA):
    """Rangee de base des palettes de la page des attaques (cadre, touches, badge vide)."""
    if d.name == "osc":
        return themed(ab.palettes(-1, [0] * 4, None, [0] * 16)[0][1])
    return _module(d).base_row()


def key_tones_of(d: DA, colour: int, selected: bool, empty: bool = False):
    """Index 9-12 d'une touche de la page des attaques (OSC : contour, ombre, fond, reflet)."""
    if d.name == "osc":
        top, bottom = type_tones(colour)
        if selected:
            top, bottom = ab.mix(top, hx("#f8f8f8"), 150), ab.mix(bottom, hx("#f8f8f8"), 120)
        return two_tone(top, bottom, selected)
    m = _module(d)
    return m.key_tones(m.EMPTY if empty else colour, selected, empty)


def render_commands_da(sprites, obj: bytes, lang: str = "fr", da=None):
    """Comme render_commands, pour le dessin `da`."""
    d = da or OSC
    page, groups, sel = classify(sprites)
    if page != "commands":
        return None
    sel = 0 if sel is None else sel
    buf, slots = commands_art_of(d, lang)
    pa, pb = commands_palettes_of(d, sel)
    return bytes(buf), slots, {PAL_FRAME: pa, PAL_PILL0: pb}
