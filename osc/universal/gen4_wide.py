# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Compositeur Gen 4 (Platine) : barre de combat « facon HGSS, sans transparence » sur l'ecran du haut.

Platine dessine les noms, PP, badges de type et libelles du combat en SPRITES sur l'ecran du bas (OAM du moteur B,
tuiles OBJ en 0x06600000, 1D pas 32), pas dans une fenetre bitmap comme Noire. Ce programme (ARM, haut de l'ITCM,
greffe au gestionnaire d'interruptions comme la bascule automatique) :

* lit l'OAM du bas a chaque VBlank et reconnait la page par la geometrie (gen4_bar.classify : badge 32 x 16 de
  priorite 1 -> page des attaques ; icone 32 x 32 de priorite 1 -> page de commandes ; curseur = 4 coins 16 x 16) ;
* page de commandes : art du menu D (data/wide_d_bar.json) aux couleurs HGSS, libelles dans la langue de la ROM
  (labels.py), choix suivi sur le curseur du bas, le message du jeu (BG1) visible dans le panneau par la fenetre 0 ;
* page des attaques : chaque nom est reconnu a l'empreinte de ses pixels (gen4_names) -> nom de la ROM redessine
  en police OSC (oscfont, style des libelles ATTAQUE / FUITE) et couleur de son type ; nom non reconnu -> pixels du
  jeu recopies, couleur neutre ; PP, badge et curseur recopies du bas ;
* toute autre page de la saisie (cibles...), le sac et l'equipe (overlay 13) : echange plein ecran comme avant ;
  L+R : echange manuel (la barre s'efface).

Memoire : programme et etat dans l'ITCM (libre au-dessus de 0x01FF8680 sur Platine) ; donnees (table des noms,
police, art, tampon de composition) ajoutees a la fin de l'overlay 14 (saisie du combat), lu seulement quand il est
charge ; place libre jusqu'a l'overlay 16 (49 Ko). Haut de l'ecran : BG2 (vide en combat, releve PT-C2-1) en
priorite 0, tuiles au bloc 48 Ko, carte au bloc 4 Ko, verifiees vides avant usage (sinon echange plein ecran) et
remises a zero apres ; palettes 8, 9, 12-15 sauvees puis rendues ; fenetres 0 / 1 (inutilisees par le jeu)
cachent la boite de texte (BG1) et les sprites sous la barre ; palettes reecrites aussi a la ligne 136 (VCount).

Modele de reference des tests : gen4_bar.render_commands / render_moves (meme tampon, memes palettes).
"""
from __future__ import annotations

import dataclasses
import struct

from . import armasm

CHAR_ADDR = 0x06008000                       # BG2 du haut : bloc de tuiles 32 Ko (tuile 0 vide, case s = tuile 1 + s)
MAP_ADDR = 0x06001000                        # bloc de carte 4 Ko (256 x 256)
BG2CNT = 2 << 8 | 2 << 2                     # priorite 0, tuiles bloc 2, carte bloc 2, 16 couleurs, 256 x 256
PANEL_TILE0 = 257                            # panneau de details : tuiles 257 .. 608 (libres : 0x5160-0x10040)
TILES_USED = 257 + 352
WIN_PANEL = ((4 << 8 | 252), (44 << 8 | 128))   # fenetre 0 pendant Y : le panneau (sans sprites ni BG1)
WININ_PANEL = 0x2D << 8 | 0x2D
ROW0 = 16                                    # premiere rangee de la zone composee (attack_bar.REGION_ROW0)
PAL_ROWS = (8, 9, 12, 13, 14, 15)            # palettes BG du haut employees (libres en combat)
VCOUNT_LINE = 36                             # avant le panneau de details (y 44) : le jeu recopie parfois ses palettes apres notre VBlank
EARLY_LINE = 44                              # premiere ligne du panneau : reecriture des palettes avant elle
HOLD = 6                                     # images de page inconnue gardees avant l'echange (transitions)
OBJ_B, OBJ_B_END = 0x06600000, 0x06604000    # tuiles OBJ du bas (banque I, 16 Ko)
WIN_CMD = ((8 << 8 | 120), (152 << 8 | 184))  # fenetre 0 : zone du message (cases 1-14, rangees 19-22)
WIN_BAR = ((0 << 8 | 255), (144 << 8 | 192))  # fenetre 1 : la barre (la colonne 255 reste au jeu)
WININ = 0x2D << 8 | 0x3F                     # fenetre 1 : BG0, BG2, BG3, effets ; fenetre 0 : tout
WININ_MOVES = 0x2D << 8 | 0x2D               # page des attaques : fenetre 0 = languette L (sans sprites ni BG1)
WINOUT = 0x3F
KEY_L = 0x200                                # touche des details (L maintenue) ; retiree au jeu sur la page des attaques
KEY_DETAILS = KEY_L


@dataclasses.dataclass(frozen=True)
class Gen4Spec:
    """Barre Gen 4 : `data` = adresse du bloc de donnees (fin de l'overlay `host`), `blob` = ses octets."""
    data: int
    blob: bytes
    host: int = 14
    family: str = "Platinum"
    kind: str = "gen4"
    key_site: int = -1                       # decalage dans l'ARM9 du « bl » vers l'ajustement des touches, -1 : aucun
    key_orig: int = 0                        # cible d'origine de ce bl (bit 0 = Thumb)
    ddata: int = 0                           # details (L) : bloc a la fin de l'overlay `dhost`, 0 = pas de panneau
    dblob: bytes = b""
    dhost: int = 21
    style: str = "osc"                       # dessin de la barre (gen4_bar.DA) : "osc", "platine", "hgss"


# Fin de la mise a jour des touches de Platine (gSystem : maintenues +0x44, appuyees +0x48, repetees +0x4C) :
# str r0,[r1,#0x38] ; ldr r2,[r1,#0x3C] ; str r2,[r1,#0x48] ; str r0,[r1,#0x44] ; ldr r0,[r1,#0x40] ;
# str r0,[r1,#0x4C] puis « bl » vers l'ajustement selon le mode des boutons (L = A...). Ce bl devient un blx vers
# key_hook, qui appelle la fonction d'origine puis traduit la croix (r1 = gSystem a l'appel).
KEY_SIGNATURE = bytes.fromhex("8863ca6b8a644864086cc864")
KEY_FIELDS = (0x44, 0x48, 0x4C)


def find_key_site(arm9: bytes, base: int):
    """(decalage du bl, cible Thumb | 1) ou None (signature absente, ambigue, ou pas un bl Thumb)."""
    if arm9.count(KEY_SIGNATURE) != 1:
        return None
    at = arm9.find(KEY_SIGNATURE) + len(KEY_SIGNATURE)
    h1, h2 = struct.unpack_from("<HH", arm9, at)
    if h1 >> 11 != 0x1E or h2 >> 11 != 0x1F:
        return None
    off = (h1 & 0x7FF) << 12 | (h2 & 0x7FF) << 1
    off -= 1 << 23 if off & (1 << 22) else 0
    return at, (base + at + 4 + off) | 1


def hook_word(at: int, hook: int) -> bytes:
    """blx (Thumb -> ARM) de l'adresse `at` vers `hook`."""
    off = hook - ((at + 4) & ~3)
    if off % 4 or not -(1 << 22) <= off < (1 << 22):
        raise ValueError("blx hors de portee")
    return struct.pack("<HH", 0xF000 | ((off >> 12) & 0x7FF), 0xE800 | ((off >> 1) & 0x7FF))


# ------------------------------------------------------------------------------------------------ donnees
@dataclasses.dataclass(frozen=True)
class Layout:
    scratch: int
    work: int
    msrc: int
    mmap: int
    csrc: int
    cmap: int
    muniq: int
    cuniq: int
    cpal: int
    pillbase: int
    typepal: int
    font: int
    ntab: int
    end: int


SPR, NSPR, CUR, CELLS, NCELLS, NB, VARS = 0, 0x400, 0x404, 0x440, 0x480, 0x490, 0x530
WORK_SIZE = 0x600


def _art_tables(buf: bytes, slots):
    """Tampon 256 tuiles + entrees (palette << 12 | x) -> (tuiles uniques, sources, carte) ; entree 0 = vide."""
    uniq, index, src, mp = [bytes(32)], {bytes(32): 0}, [], []
    for s in range(256):
        raw = bytes(buf[s * 32:s * 32 + 32])
        if raw not in index:
            index[raw] = len(uniq)
            uniq.append(raw)
        src.append(index[raw])
        mp.append(0 if slots[s] == 0 and not any(raw) else (slots[s] >> 12) << 12 | (1 + s))
    return uniq, src, mp


def build_data(table, base: int, lang: str = "fr", style: str = "osc"):
    """(octets du bloc, Layout) : tampon, zone de travail, art des deux pages (libelles des commandes dans la langue
    `lang`, labels.py), palettes, police, table des noms ; dessin `style` (gen4_bar.DA)."""
    from . import attack_bar as ab
    from . import gen4_bar as g
    from . import gen4_names as gn
    from . import oscfont

    d = g.da_of(style)
    mbuf, mslots = g._base(g.moves_art_of(d))
    muniq, msrc, mmap = _art_tables(mbuf, mslots)
    cbuf, cslots = g.commands_art_of(d, lang)
    cuniq, csrc, cmap = _art_tables(cbuf, cslots)
    cpal = b"".join(struct.pack("<32H", *(lambda p: p[0] + p[1])(g.commands_palettes_of(d, sel))) for sel in range(4))
    base_row = g.base_row_of(d)
    tp = []
    for t in range(21):
        colour = g.EMPTY if t == 20 else g.type_colour(t)
        for selected in (0, 1):
            tp += list(g.key_tones_of(d, colour, bool(selected), t == 20))
    ntab, glyphs = gn.table_blob(table, pill_w=d.pw)
    font = b"".join(bytes(oscfont.rows(ch)) for ch in glyphs)

    parts = []
    off = 0

    def put(blob, align=4):
        nonlocal off
        pad = (-off) % align
        parts.append(bytes(pad))
        off += pad
        at = off
        parts.append(blob)
        off += len(blob)
        return base + at

    scratch = put(bytes(256 * 32), 32)
    work = put(bytes(WORK_SIZE), 4)
    msrc_a = put(struct.pack("<256H", *msrc))
    mmap_a = put(struct.pack("<256H", *mmap))
    csrc_a = put(struct.pack("<256H", *csrc))
    cmap_a = put(struct.pack("<256H", *cmap))
    muniq_a = put(b"".join(muniq))
    cuniq_a = put(b"".join(cuniq))
    cpal_a = put(cpal)
    pill_a = put(struct.pack("<16H", *base_row))
    tp_a = put(struct.pack(f"<{len(tp)}H", *tp))
    font_a = put(font)
    ntab_a = put(struct.pack("<I", len(table)) + ntab)
    lay = Layout(scratch, work, msrc_a, mmap_a, csrc_a, cmap_a, muniq_a, cuniq_a, cpal_a, pill_a, tp_a, font_a,
                 ntab_a, base + off)
    return b"".join(parts), lay


@dataclasses.dataclass(frozen=True)
class DLayout:
    oscd: int
    psrc: int
    pmap: int
    puniq: int
    picons: int
    cattab: int
    typeacc: int
    pscratch: int
    end: int


def build_details(rom, base: int, files=None):
    """(octets, DLayout) : bloc OSCD (gen4_details ; Platine par defaut) + art du panneau + tampon de composition."""
    from . import attack_bar as ab
    from . import gen4_bar as g
    from . import gen4_details as gd
    oscd = gd.build(rom) if files is None else gd.build(rom, files)
    uniq, slots, icons = ab.panel_art()
    src = [e & 0xFFF for e in slots]
    pmap = [(g._remap(e) >> 12) << 12 | (PANEL_TILE0 + k) for k, e in enumerate(slots)]
    cat = [f | d << 16 for f, d in ab.CATEGORY]
    acc = [g.panel_accent(g.EMPTY if t == 20 else g.type_colour(t)) for t in range(21)]
    parts, off = [], 0

    def put(blob, align=4):
        nonlocal off
        pad = (-off) % align
        parts.append(bytes(pad))
        off += pad
        at = off
        parts.append(blob)
        off += len(blob)
        return base + at

    a_oscd = put(oscd)
    a_src = put(struct.pack(f"<{len(src)}H", *src))
    a_map = put(struct.pack(f"<{len(pmap)}H", *pmap))
    a_uniq = put(b"".join(uniq))
    a_icons = put(bytes(icons))
    a_cat = put(struct.pack("<3I", *cat))
    a_acc = put(struct.pack(f"<{len(acc)}H", *acc))
    a_scr = put(bytes(ab.PANEL_SLOTS * 32), 32)
    return b"".join(parts), DLayout(a_oscd, a_src, a_map, a_uniq, a_icons, a_cat, a_acc, a_scr, base + off)


_DLAYOUT_CACHE: dict = {}


def dlayout_of(spec):
    return _DLAYOUT_CACHE.get((spec.ddata, len(spec.dblob)))


def layout_of(spec: Gen4Spec) -> Layout:
    return _LAYOUT_CACHE[(spec.data, len(spec.blob))]


_LAYOUT_CACHE: dict = {}


def prepare(rom, auto, host: int = 14, limit_ovl: int = 16, family: str = "Platinum", arm9: bytes = None,
            lang: str = None, style: str = None):
    """Gen4Spec pour cette ROM, ou None (fichiers absents, place insuffisante avant l'overlay `limit_ovl`).
    Sans site de lecture des touches reconnu, la barre reste mais la croix n'est pas traduite. Libelles des
    commandes : langue `lang`, sinon celle du code du jeu (labels.lang_of). Dessin `style` (gen4_bar.DA), sinon
    celui de la famille (Platine : DA de Platine)."""
    import ndspy.codeCompression
    from . import gen4_names as gn
    from . import labels
    if lang is None:
        lang = labels.lang_of(getattr(rom, "idCode", b""))
    if arm9 is None:
        arm9 = bytes(ndspy.codeCompression.decompress(rom.arm9))
    key = find_key_site(arm9, rom.arm9RamAddress)
    try:
        table = gn.entries(rom, family)
    except Exception:
        return None
    ovs = rom.loadArm9Overlays()
    h, lim = ovs.get(host), ovs.get(limit_ovl)
    if h is None or lim is None:
        return None
    base = (h.ramAddress + len(h.data) + h.bssSize + 31) & ~31
    if style is None:
        style = "platine" if family == "Platinum" else "osc"        # DA de Platine (choix utilisateur 2026-12-03)
    blob, lay = build_data(table, base, lang, style)
    if lay.end > lim.ramAddress or h.ramAddress >= lim.ramAddress:
        return None
    _LAYOUT_CACHE[(base, len(blob))] = lay
    ddata, dblob = 0, b""
    dh = ovs.get(21)
    if dh is not None and key:                                     # L lue par l'accroche des touches
        dbase = (dh.ramAddress + len(dh.data) + dh.bssSize + 31) & ~31
        try:
            dblob, dlay = build_details(rom, dbase)
        except Exception:                                          # textes, police ou donnees absents : pas de Y
            dblob, dlay = b"", None
        battle = [o for i, o in ovs.items() if i in (11, 12, 13, 14, 16)]
        if dlay is not None and all(o.ramAddress >= dlay.end or o.ramAddress + len(o.data) + o.bssSize <= dbase
                                    for o in battle):
            ddata = dbase
            _DLAYOUT_CACHE[(ddata, len(dblob))] = dlay
        else:
            dblob = b""
    return Gen4Spec(base, blob, host, family, key_site=key[0] if key else -1, key_orig=key[1] if key else 0,
                    ddata=ddata, dblob=dblob, style=style)


def extend_host(rom, spec: Gen4Spec):
    """Ajoute les blocs a la fin des overlays hotes (bss -> zeros explicites ; overlays stockes non compresses)."""
    import ndspy.code
    ovs = rom.loadArm9Overlays()
    for host, at, blob in ((spec.host, spec.data, spec.blob), (spec.dhost, spec.ddata, spec.dblob)):
        if not at:
            continue
        o = ovs[host]
        if o.compressed:
            import ndspy.codeCompression
            o.data = bytes(ndspy.codeCompression.decompress(o.data))
        pad = at - (o.ramAddress + len(o.data) + o.bssSize)
        o.data = bytes(o.data) + bytes(o.bssSize + pad) + blob
        o.bssSize = 0
        o.compressed = False
        rom.files[o.fileID] = o.save(compress=False)
    rom.arm9OverlayTable = ndspy.code.saveOverlayTable(ovs)


# ------------------------------------------------------------------------------------------------ programme
def _remap_source() -> str:
    """Croix remappee en 2 x 2 sur la page de commandes (r1 = gSystem, r4 libre)."""
    return f"""        ldr r0, =G_MODE
        ldr r0, [r0]
        cmp r0, #2
        bne kh_out
        ldr r0, =G_SEL
        ldr r0, [r0]
        cmp r0, #4
        bhs kh_out
        ldr r4, =REMAP
        add r4, r4, r0, lsl #2
{_remap_fields()}"""


def _remap_fields() -> str:
    out = []
    for off in KEY_FIELDS:
        out.append(f"""        ldr r0, [r1, #{off:#x}]
        mov r2, #0
        tst r0, #0x10
        ldrneb r3, [r4]
        orrne r2, r2, r3
        tst r0, #0x20
        ldrneb r3, [r4, #1]
        orrne r2, r2, r3
        tst r0, #0x40
        ldrneb r3, [r4, #2]
        orrne r2, r2, r3
        tst r0, #0x80
        ldrneb r3, [r4, #3]
        orrne r2, r2, r3
        bic r0, r0, #0xF0
        orr r0, r0, r2
        str r0, [r1, #{off:#x}]""")
    return "\n".join(out)


def _mask_fields(bits: int) -> str:
    """Retire `bits` des champs de touches du jeu (r1 = gSystem ; detruit r0)."""
    return "\n".join(f"""        ldr r0, [r1, #{off:#x}]
        bic r0, r0, #{bits:#x}
        str r0, [r1, #{off:#x}]""" for off in KEY_FIELDS)


def _bytes_words(values) -> str:
    """Octets -> mots `.word` (petit-boutiste ; l'assembleur n'a pas de `.byte`)."""
    v = list(values) + [0] * (-len(values) % 4)
    return ", ".join(hex(v[i] | v[i + 1] << 8 | v[i + 2] << 16 | v[i + 3] << 24) for i in range(0, len(v), 4))


def _wh_tables():
    from .gen4_bar import SHAPES
    w, h = [0] * 16, [0] * 16
    for (shape, size), (ww, hh) in SHAPES.items():
        w[shape << 2 | size], h[shape << 2 | size] = ww, hh
    return w, h


def _rec_key_platinum(W: int) -> str:
    return f"""rec_key:
        ldr ip, ={W + SPR:#x}
        add ip, ip, r0, lsl #3
        ldrb r0, [ip, #2]
        ldrsh ip, [ip]
        add ip, ip, #512
        add r0, ip, r0, lsl #16
        bx lr
"""


def _entry_platinum(irq_addr: int, auto, spec: Gen4Spec) -> str:
    """Entree de Platine : table des overlays du jeu, bascule automatique XOR L+R, puis barre."""
    ids = auto.ids
    return f"""
entry:
        push {{r4-r11, lr}}
@ palettes reecrites UNE fois par image, a la premiere interruption (VCount ligne {VCOUNT_LINE}, HBlank, minuterie...)
@ avant la ligne {EARLY_LINE} : le jeu recopie parfois ses palettes apres notre VBlank, et ne fait pas toujours
@ passer son IRQ VCount par OS_IrqHandler (acquis de Noire)
        mov ip, #0x04000000
        ldr r1, =G_MODE
        ldr r1, [r1]
        cmp r1, #0
        beq no_vcount
        ldr r0, [ip, #0x214]
        tst r0, #1
        ldrne r1, =G_EARLY
        movne r2, #0
        strne r2, [r1]
        bne no_vcount
        ldrh r0, [ip, #6]
        cmp r0, #{EARLY_LINE}
        bhs no_vcount
        ldr r1, =G_EARLY
        ldr r2, [r1]
        cmp r2, #0
        bne no_vcount
        mov r2, #1
        str r2, [r1]
        bl write_pals
no_vcount:
        mov ip, #0x04000000
        add r3, ip, #0x100
        ldrh r0, [r3, #0x30]
        and r0, r0, #0x300
        ldr r1, =STATE
        ldr r2, [r1]
        str r0, [r1]
        cmp r0, #0
        bne manual_done
        cmp r2, #0
        ldrne r2, [r1, #4]
        eorne r2, r2, #1
        strne r2, [r1, #4]
manual_done:
        mov r6, #0
        mov r7, #0
        mov r9, #0
        ldr r3, ={auto.table:#x}
        mov r4, #{auto.entries}
ov_loop:
        ldr ip, [r3, #4]
        ldr r0, [r3], #8
        cmp ip, #0
        beq ov_next
        cmp r0, #{ids[0]}
        moveq r6, #1
        cmp r0, #{spec.host}
        moveq r7, #1
        cmp r0, #{spec.dhost}
        moveq r9, #1
ov_next:
        subs r4, r4, #1
        bne ov_loop
        ldr r0, =G_DHOST
        str r9, [r0]
        mov r5, #0
        orrs r0, r6, r7
        beq dec_store
        mov r5, #1
        cmp r7, #0
        beq dec_store
        mov ip, #0x04000000
        ldr r0, [ip, #0x214]
        tst r0, #1
        bne classify_now
        ldr r1, =G_WANT
        ldr r5, [r1]
        b dec_apply
classify_now:
        bl classify
        ldr r2, =G_SEL
        str r1, [r2]
        ldr r2, =G_UNK
        cmp r0, #0
        bne page_known
        ldr r3, [r2]
        add r3, r3, #1
        str r3, [r2]
        mov r5, #1
        cmp r3, #{HOLD}
        bge dec_store
        ldr r1, =G_MODE
        ldr r1, [r1]
        cmp r1, #0
        moveq r5, #4
        movne r5, #5
        b dec_store
page_known:
        mov r3, #0
        str r3, [r2]
        mov r5, r0
        bl bar_guard
        cmp r0, #0
        moveq r5, #1
dec_store:
        cmp r7, #0
        ldreq r1, =G_UNK
        moveq r0, #0
        streq r0, [r1]
        ldr r1, =G_WANT
        str r5, [r1]
dec_apply:
        ldr r1, =STATE
        ldr r2, [r1, #4]
        cmp r5, #1
        eoreq r2, r2, #1
        mov ip, #0x04000000
        add r3, ip, #0x300
        ldrh r0, [r3, #4]
        and r6, r0, #0x8000
        ldr r4, [r1, #8]
        cmp r6, r4
        strne r6, [r1, #12]
        ldr r4, [r1, #12]
        cmp r2, #0
        eorne r4, r4, #0x8000
        str r4, [r1, #8]
        cmp r6, r4
        eorne r0, r0, #0x8000
        strneh r0, [r3, #4]
        ldr r0, [ip, #0x214]
        tst r0, #1
        beq leave
        ldr r1, =STATE
        ldr r1, [r1, #4]
        cmp r1, #0
        bne vb_off
        cmp r5, #4
        beq leave
        cmp r5, #5
        bne vb_page
        bl write_pals
        b leave
vb_page:
        cmp r5, #2
        blt vb_off
        mov r0, r5
        bl bar_step
        b leave
vb_off:
        bl bar_off
leave:
        pop {{r4-r11, lr}}
        push {{lr}}
        b {irq_addr + 4:#x}

"""


def source(irq_addr: int, auto, spec: Gen4Spec, entry: str | None = None, rec_key: str | None = None) -> str:
    """Texte du programme. `entry` / `rec_key` : variantes d'une autre famille (HeartGold) ; par defaut
    l'entree de Platine, inchangee."""
    from . import attack_bar as ab
    from . import gen4_bar as g
    lay = layout_of(spec)
    d = g.da_of(spec.style)
    wt, ht = _wh_tables()
    W = lay.work
    pills = ", ".join(f"{x}, {ab.Y0 + y - g.ab.REGION_Y + g.TEXT_DY - 3}" for x, y in d.pills)
    pill_rects = ", ".join(f"{x + 3}, {ab.Y0 + y + 1}, {d.pw - 6}, {d.ph - 2}" for x, y in d.pills)
    badge_slots = ", ".join(str(s * 32) for s in d.badge_slots)
    name_ink = [0] * 16
    for k, v in d.name_ink.items():
        name_ink[k] = v
    pp_ink = [0] * 16
    for k, v in d.pp_ink.items():
        pp_ink[k] = v
    cancel_ink = [0] * 16
    for k, v in d.cancel_ink.items():
        cancel_ink[k] = v
    fill_empty = f"""        ldr r5, ={(ab.I_PANEL | ab.I_PANEL << 4) * 0x01010101:#x}
        mov r6, #0
mr_fill:
        ldr r0, =BADGESLOT
        ldr r0, [r0, r6, lsl #2]
        ldr r1, ={lay.scratch:#x}
        add r0, r0, r1
        mov r1, #8
mr_fword:
        str r5, [r0], #4
        subs r1, r1, #1
        bne mr_fword
        add r6, r6, #1
        cmp r6, #8
        blt mr_fill
""" if d.fill_empty else ""
    free2 = f"""        ldr r2, =COUNTS
        mov r4, r10
bc_free2:
        add r4, r4, #1
        cmp r4, #16
        movge r4, r10
        bge bc_f2
        ldr r0, [r2, r4, lsl #2]
        cmp r0, #0
        bne bc_free2
bc_f2:
        ldr r0, ={d.badge_row0:#x}
        add r1, r7, r4, lsl #1
        strh r0, [r1]
""" if d.badge_row0 >= 0 else ""
    fill_reg = """        mov ip, r10
        cmp r11, #4
        cmplt r9, #4
        movlt ip, r4
        ands r2, r1, #15
        moveq r2, ip
        movs r3, r1, lsr #4
        moveq r3, ip
""" if d.badge_row0 >= 0 else """        ands r2, r1, #15
        moveq r2, r10
        movs r3, r1, lsr #4
        moveq r3, r10
"""
    ids = auto.ids
    head = entry if entry is not None else _entry_platinum(irq_addr, auto, spec)
    return head + f"""
@ ---------------------------------------------------------------- OAM du bas -> enregistrements (8 o chacun)
@ +0 x signe, +2 y, +3 forme << 2 | taille, +4 tuile, +6 pal | prio << 4 | hf << 6 | vf << 7, +7 utilise
oam_parse:
        push {{r4-r7, lr}}
        ldr r4, =0x07000400
        ldr r5, ={W + SPR:#x}
        mov r6, #0
        mov r7, #128
op_loop:
        ldrh r0, [r4]
        tst r0, #0x300
        bne op_next
        and r1, r0, #0xFF
        cmp r1, #192
        bhs op_next
        mov r2, r0, lsr #14
        cmp r2, #3
        beq op_next
        ldrh r3, [r4, #2]
        mov ip, r3, lsr #14
        orr ip, ip, r2, lsl #2
        strb r1, [r5, #2]
        strb ip, [r5, #3]
        mov r0, r3, lsl #23
        mov r0, r0, asr #23
        strh r0, [r5]
        ldrh r0, [r4, #4]
        ldr r1, =0x3FF
        and r1, r0, r1
        strh r1, [r5, #4]
        mov r1, r0, lsr #12
        mov r2, r0, lsr #10
        and r2, r2, #3
        orr r1, r1, r2, lsl #4
        tst r3, #0x1000
        orrne r1, r1, #0x40
        tst r3, #0x2000
        orrne r1, r1, #0x80
        strb r1, [r5, #6]
        mov r1, #0
        strb r1, [r5, #7]
        add r5, r5, #8
        add r6, r6, #1
op_next:
        add r4, r4, #8
        subs r7, r7, #1
        bne op_loop
        ldr r0, ={W + NSPR:#x}
        str r6, [r0]
        pop {{r4-r7, pc}}

        .pool

@ ---------------------------------------------------------------- page : r0 = 0 / 2 commandes / 3 attaques,
@ r1 = choix (0-3, 4 annuler, 0xFF aucun) ; cases dans CELLS (16 o : badge, n noms, 6 noms, n PP, 6 PP)
classify:
        push {{r4-r11, lr}}
        bl oam_parse
        ldr r4, ={W + SPR:#x}
        ldr r5, ={W + NSPR:#x}
        ldr r5, [r5]
        ldr r0, ={W + CUR:#x}
        mov r1, #0
        mov r2, #12
cl_clr:
        str r1, [r0], #4
        subs r2, r2, #1
        bne cl_clr
        mov r6, #0
        mov r7, #0
cur_loop:
        cmp r7, r5
        bge cur_done
        add r0, r4, r7, lsl #3
        ldrb r1, [r0, #3]
        cmp r1, #1
        bne cur_next
        ldrb r1, [r0, #6]
        tst r1, #0x30
        bne cur_next
        and r2, r1, #0xF
        ldr r3, ={W + CUR:#x}
        add r3, r3, r2
        ldrb ip, [r3, #32]
        cmp ip, #0
        addeq r6, r6, #1
        streqb r6, [r3, #32]
        ldrb ip, [r3]
        add ip, ip, #1
        strb ip, [r3]
        mov ip, r1, lsr #6
        mov r8, #1
        mov ip, r8, lsl ip
        ldrb r8, [r3, #16]
        orr r8, r8, ip
        strb r8, [r3, #16]
cur_next:
        add r7, r7, #1
        b cur_loop
cur_done:
        mvn r8, #0
        mov r9, #255
        mov r2, #0
pick:
        ldr r3, ={W + CUR:#x}
        add r3, r3, r2
        ldrb ip, [r3]
        cmp ip, #4
        bne pick_next
        ldrb ip, [r3, #16]
        cmp ip, #15
        bne pick_next
        ldrb ip, [r3, #32]
        cmp ip, r9
        movlo r9, ip
        movlo r8, r2
pick_next:
        add r2, r2, #1
        cmp r2, #16
        blt pick
        mov r10, #0
        mov r11, #0
        cmp r8, #0
        blt mark_done
        mov r7, #0
mark:
        cmp r7, r5
        bge mark_done
        add r0, r4, r7, lsl #3
        ldrb r1, [r0, #3]
        cmp r1, #1
        bne mark_next
        ldrb r1, [r0, #6]
        tst r1, #0x30
        bne mark_next
        and r2, r1, #0xF
        cmp r2, r8
        bne mark_next
        mov r2, #1
        strb r2, [r0, #7]
        and r2, r1, #0xC0
        cmp r2, #0
        cmpeq r10, #0
        moveq r10, r0
        and r2, r1, #0xC0
        cmp r2, #0xC0
        bne mark_next
        cmp r11, #0
        moveq r11, r0
mark_next:
        add r7, r7, #1
        b mark
mark_done:
        ldr r0, ={W + VARS:#x}
        str r10, [r0]
        str r11, [r0, #4]
@ badges (32 x 16, priorite 1), tries par (y, x)
        ldr r9, ={W + VARS + 0x10:#x}
        mov r6, #0
        mov r7, #0
bd_loop:
        cmp r7, r5
        bge bd_done
        add r0, r4, r7, lsl #3
        ldrb r1, [r0, #3]
        cmp r1, #6
        bne bd_next
        ldrb r1, [r0, #6]
        and r1, r1, #0x30
        cmp r1, #0x10
        bne bd_next
        cmp r6, #8
        bge bd_next
        strb r7, [r9, r6]
        add r6, r6, #1
bd_next:
        add r7, r7, #1
        b bd_loop
bd_done:
        mov r1, #1
bs_outer:
        cmp r1, r6
        bge bs_done
        ldrb r2, [r9, r1]
        mov r0, r2
        bl rec_key
        mov r10, r0
        mov r3, r1
bs_inner:
        cmp r3, #0
        ble bs_put
        sub ip, r3, #1
        ldrb r0, [r9, ip]
        mov r8, r0
        bl rec_key
        cmp r0, r10
        bls bs_put
        strb r8, [r9, r3]
        sub r3, r3, #1
        b bs_inner
bs_put:
        strb r2, [r9, r3]
        add r1, r1, #1
        b bs_outer
bs_done:
        cmp r6, #0
        beq not_moves
        cmp r6, #4
        movgt r6, #4
        ldr r0, ={W + NCELLS:#x}
        str r6, [r0]
        mov r8, #0
cell_loop:
        cmp r8, r6
        bge cells_done
        ldr r10, ={W + CELLS:#x}
        add r10, r10, r8, lsl #4
        ldr r9, ={W + VARS + 0x10:#x}
        ldrb r0, [r9, r8]
        strb r0, [r10]
        add r9, r4, r0, lsl #3
        ldrsh r11, [r9]
        mov r1, #0
        cmp r11, #128
        movge r1, #128
        mov r0, #0
        strb r0, [r10, #1]
        strb r0, [r10, #8]
        mov r7, #0
cs_loop:
        cmp r7, r5
        bge cs_done
        add r0, r4, r7, lsl #3
        ldrb r2, [r0, #7]
        cmp r2, #0
        bne cs_next
        ldrb r2, [r0, #6]
        tst r2, #0x30
        bne cs_next
        ldrsh r2, [r0]
        cmp r2, r1
        blt cs_next
        add r3, r1, #128
        cmp r2, r3
        bge cs_next
        ldrb r3, [r0, #2]
        ldrb ip, [r9, #2]
        sub ip, ip, #16
        cmp r3, ip
        bne cs_pp
        ldrb ip, [r10, #1]
        cmp ip, #6
        bge cs_next
        add r3, r10, ip
        strb r7, [r3, #2]
        add ip, ip, #1
        strb ip, [r10, #1]
        b cs_next
cs_pp:
        ldrb ip, [r9, #2]
        cmp r3, ip
        bne cs_next
        add ip, r11, #32
        cmp r2, ip
        blt cs_next
        ldrb ip, [r10, #8]
        cmp ip, #6
        bge cs_next
        add r3, r10, ip
        strb r7, [r3, #9]
        add ip, ip, #1
        strb ip, [r10, #8]
cs_next:
        add r7, r7, #1
        b cs_loop
cs_done:
        add r8, r8, #1
        b cell_loop
cells_done:
        ldr r0, ={W + VARS:#x}
        ldr r10, [r0]
        mov r1, #0xFF
        cmp r10, #0
        beq moves_cancel
        ldrsh r2, [r10]
        add r2, r2, #16
        ldrb r3, [r10, #2]
        add r3, r3, #8
        mov r1, #4
        cmp r3, #{g.CANCEL_CY}
        bge moves_cancel
        mov r1, #0
        cmp r3, #{g.ROW1_CY}
        movge r1, #2
        cmp r2, #128
        addge r1, r1, #1
moves_cancel:
        ldr r9, ={W + VARS + 0x20:#x}
        mov r6, #0
        strb r6, [r9]
        mov r7, #0
mc_loop:
        cmp r7, r5
        bge moves_out
        add r0, r4, r7, lsl #3
        ldrb r2, [r0, #7]
        cmp r2, #0
        bne mc_next
        ldrb r2, [r0, #6]
        tst r2, #0x30
        bne mc_next
        ldrb r2, [r0, #2]
        cmp r2, #{g.CANCEL_SPRITE_Y}
        blt mc_next
        cmp r6, #6
        bge mc_next
        add r6, r6, #1
        strb r7, [r9, r6]
        strb r6, [r9]
mc_next:
        add r7, r7, #1
        b mc_loop
moves_out:
        mov r0, #3
        pop {{r4-r11, pc}}
not_moves:
        mov r7, #0
icon_loop:
        cmp r7, r5
        bge icon_none
        add r0, r4, r7, lsl #3
        ldrb r1, [r0, #3]
        cmp r1, #2
        bne icon_next
        ldrb r1, [r0, #6]
        and r1, r1, #0x30
        cmp r1, #0x10
        beq icon_hit
icon_next:
        add r7, r7, #1
        b icon_loop
icon_none:
        mov r0, #0
        mov r1, #0xFF
        pop {{r4-r11, pc}}
icon_hit:
        ldr r0, ={W + VARS:#x}
        ldr r10, [r0]
        ldr r11, [r0, #4]
        mov r1, #0xFF
        cmp r10, #0
        cmpne r11, #0
        beq icon_out
        mov r1, #0
        ldrsh r2, [r10]
        ldrsh r3, [r11]
        add r2, r2, r3
        add r2, r2, #16
        mov r2, r2, asr #1
        ldrb r3, [r10, #2]
        ldrb ip, [r11, #2]
        add r3, r3, ip
        add r3, r3, #16
        mov r3, r3, asr #1
        cmp r3, #120
        blt icon_out
        mov r1, #1
        cmp r2, #85
        blt icon_out
        mov r1, #3
        cmp r2, #170
        movge r1, #2
icon_out:
        mov r0, #2
        pop {{r4-r11, pc}}

        .pool

@ r0 = index d'enregistrement -> r0 = cle de tri (y << 16) + x + 512 ; detruit ip
{rec_key if rec_key is not None else _rec_key_platinum(W)}
@ ---------------------------------------------------------------- pixels d'un sprite
@ r0 = enregistrement, r1 = fonction (r0 = x, r1 = y, r2 = valeur ; garde r4-r11) ; detruit r0-r3, ip
spr_pix:
        push {{r4-r11, lr}}
        ldr r2, =W_CB
        str r1, [r2]
        ldrb r1, [r0, #3]
        ldr r2, =WTAB
        ldrb r4, [r2, r1]
        ldr r2, =HTAB
        ldrb r5, [r2, r1]
        ldrsh r6, [r0]
        ldrb r7, [r0, #2]
        ldrh r8, [r0, #4]
        ldrb r9, [r0, #6]
        mov r10, #0
sp_y:
        cmp r10, r5
        bge sp_done
        mov r11, #0
sp_x:
        cmp r11, r4
        bge sp_ynext
        mov r0, r10, lsr #3
        mov r1, r4, lsr #3
        mul r2, r0, r1
        add r2, r2, r11, lsr #3
        add r2, r2, r8
        ldr r3, ={OBJ_B:#x}
        add r3, r3, r2, lsl #5
        and r0, r10, #7
        add r3, r3, r0, lsl #2
        and r0, r11, #7
        add r3, r3, r0, lsr #1
        ldr r0, ={OBJ_B_END:#x}
        cmp r3, r0
        bhs sp_xnext
        ldrb r2, [r3]
        tst r11, #1
        movne r2, r2, lsr #4
        ands r2, r2, #15
        beq sp_xnext
        tst r9, #0x40
        subne r0, r4, #1
        subne r0, r0, r11
        moveq r0, r11
        add r0, r0, r6
        tst r9, #0x80
        subne r1, r5, #1
        subne r1, r1, r10
        moveq r1, r10
        add r1, r1, r7
        ldr ip, =W_CB
        ldr ip, [ip]
        blx ip
sp_xnext:
        add r11, r11, #1
        b sp_x
sp_ynext:
        add r10, r10, #1
        b sp_y
sp_done:
        pop {{r4-r11, pc}}

@ r0 = liste (n, indices...), r1 = fonction : spr_pix sur chaque sprite de la liste
each_pix:
        push {{r4-r6, lr}}
        mov r4, r0
        mov r5, r1
        ldrb r6, [r4], #1
ep_loop:
        subs r6, r6, #1
        blt ep_done
        ldrb r0, [r4], #1
        ldr r1, ={W + SPR:#x}
        add r0, r1, r0, lsl #3
        mov r1, r5
        bl spr_pix
        b ep_loop
ep_done:
        pop {{r4-r6, pc}}

        .pool

@ ---------------------------------------------------------------- empreinte des noms
cb_min:
        cmp r2, #7
        cmpne r2, #8
        bxne lr
        ldr r3, =H_MIN
        ldr r2, [r3]
        cmp r0, r2
        strlt r0, [r3]
        ldr r2, [r3, #4]
        cmp r1, r2
        strlt r1, [r3, #4]
        bx lr

cb_sum:
        cmp r2, #7
        cmpne r2, #8
        bxne lr
        ldr r3, =H_MIN
        ldr r2, [r3]
        sub r0, r0, r2
        ldr r2, [r3, #4]
        sub r1, r1, r2
        orr r0, r0, r1, lsl #8
        ldr r2, ={0x9E3779B1:#x}
        mul r1, r0, r2
        eor r1, r1, r1, lsr #15
        ldr r2, ={0x85EBCA6B:#x}
        mul r0, r1, r2
        ldr r2, [r3, #8]
        add r2, r2, r0
        str r2, [r3, #8]
        bx lr

@ r0 = liste des noms -> r0 = empreinte (0 si aucun pixel)
name_hash:
        push {{r4, lr}}
        mov r4, r0
        ldr r3, =H_MIN
        mvn r1, #0x80000000
        str r1, [r3]
        str r1, [r3, #4]
        mov r1, #0
        str r1, [r3, #8]
        ldr r1, =cb_min
        bl each_pix
        mov r0, r4
        ldr r1, =cb_sum
        bl each_pix
        ldr r3, =H_MIN
        ldr r0, [r3, #8]
        pop {{r4, pc}}

@ r0 = empreinte -> r0 = entree de la table (adresse) ou 0
lookup:
        ldr r1, ={lay.ntab:#x}
        ldr r2, [r1], #4
lk_loop:
        subs r2, r2, #1
        blt lk_none
        ldr r3, [r1], #12
        cmp r3, r0
        bne lk_loop
        sub r0, r1, #12
        bx lr
lk_none:
        mov r0, #0
        bx lr

        .pool

@ ---------------------------------------------------------------- tampon de composition
@ r0 = x, r1 = y (relatif a la zone), r2 = valeur ; detruit r3, ip
put_nib:
        mov r3, r1, lsr #3
        add r3, r0, r3, lsl #8
        mov r3, r3, lsr #3
        and ip, r1, #7
        mov r3, r3, lsl #5
        add r3, r3, ip, lsl #2
        and ip, r0, #7
        add r3, r3, ip, lsr #1
        ldr ip, ={lay.scratch:#x}
        add r3, r3, ip
        ldrb ip, [r3]
        tst r0, #1
        andne ip, ip, #0x0F
        orrne ip, ip, r2, lsl #4
        andeq ip, ip, #0xF0
        orreq ip, ip, r2
        strb ip, [r3]
        bx lr

@ r0 = sources (256 demi-mots), r1 = tuiles uniques, r2 = destination (256 tuiles)
expand:
        push {{r4-r9, lr}}
        mov r9, #256
ex_loop:
        ldrh r3, [r0], #2
        add r3, r1, r3, lsl #5
        ldmia r3, {{r4-r8, ip, lr}}
        stmia r2!, {{r4-r8, ip, lr}}
        ldr r4, [r3, #28]
        str r4, [r2], #4
        subs r9, r9, #1
        bne ex_loop
        pop {{r4-r9, pc}}

@ r0 = source, r1 = destination, r2 = octets (multiple de 32)
copy32:
        push {{r4-r10}}
cp_loop:
        ldmia r0!, {{r3-r10}}
        stmia r1!, {{r3-r10}}
        subs r2, r2, #32
        bgt cp_loop
        pop {{r4-r10}}
        bx lr

        .pool

@ ---------------------------------------------------------------- encre recopiee, centree dans un rectangle
@ r0 = liste, r1 = table d'encres (16 o), r2 = rectangle (x, y, l, h : 4 mots)
ink_blit:
        push {{r4-r6, lr}}
        mov r4, r0
        ldr r3, =INK
        str r1, [r3]
        ldmia r2, {{r0-r2, ip}}
        stmib r3, {{r0-r2, ip}}
        mvn r0, #0x80000000
        mov r1, #0x80000000
        add r2, r3, #20
        str r0, [r2]
        str r0, [r2, #4]
        str r1, [r2, #8]
        str r1, [r2, #12]
        mov r0, r4
        ldr r1, =cb_bbox
        bl each_pix
        ldr r3, =INK
        ldr r0, [r3, #20]
        ldr r1, [r3, #28]
        cmp r0, r1
        bgt ib_done
        sub r2, r1, r0
        add r2, r2, #1
        ldr r1, [r3, #12]
        sub r2, r1, r2
        mov r2, r2, asr #1
        ldr r1, [r3, #4]
        add r2, r2, r1
        sub r2, r2, r0
        str r2, [r3, #36]
        ldr r0, [r3, #24]
        ldr r1, [r3, #32]
        sub r2, r1, r0
        add r2, r2, #1
        ldr r1, [r3, #16]
        sub r2, r1, r2
        mov r2, r2, asr #1
        ldr r1, [r3, #8]
        add r2, r2, r1
        sub r2, r2, r0
        str r2, [r3, #40]
        mov r0, r4
        ldr r1, =cb_plot
        bl each_pix
ib_done:
        pop {{r4-r6, pc}}

cb_bbox:
        ldr r3, =INK
        ldr ip, [r3]
        ldrb r2, [ip, r2]
        cmp r2, #0
        bxeq lr
        ldr r2, [r3, #20]
        cmp r0, r2
        strlt r0, [r3, #20]
        ldr r2, [r3, #24]
        cmp r1, r2
        strlt r1, [r3, #24]
        ldr r2, [r3, #28]
        cmp r0, r2
        strgt r0, [r3, #28]
        ldr r2, [r3, #32]
        cmp r1, r2
        strgt r1, [r3, #32]
        bx lr

cb_plot:
        push {{r4, lr}}
        ldr r3, =INK
        ldr ip, [r3]
        ldrb r2, [ip, r2]
        cmp r2, #0
        beq cp_out
        ldr ip, [r3, #36]
        add r0, r0, ip
        ldr ip, [r3, #40]
        add r1, r1, ip
        ldr ip, [r3, #4]
        cmp r0, ip
        blt cp_out
        ldr r4, [r3, #12]
        add ip, ip, r4
        cmp r0, ip
        bge cp_out
        ldr ip, [r3, #8]
        cmp r1, ip
        blt cp_out
        ldr r4, [r3, #16]
        add ip, ip, r4
        cmp r1, ip
        bge cp_out
        sub r1, r1, #{ROW0 * 8}
        bl put_nib
cp_out:
        pop {{r4, pc}}

        .pool

@ ---------------------------------------------------------------- nom en police OSC
@ r0 = case k, r1 = noms (n, puis n x (glyphe, x))
draw_osc:
        push {{r4-r11, lr}}
        ldr r2, =PILLPOS
        add r2, r2, r0, lsl #3
        ldmia r2, {{r10, r11}}
        mov r4, r1
        ldr r0, ={W + NB:#x}
        mov r1, #0
        mov r2, #39
do_clr:
        str r1, [r0], #4
        subs r2, r2, #1
        bne do_clr
        ldrb r5, [r4], #1
do_glyph:
        subs r5, r5, #1
        blt do_bits
        ldrb r6, [r4], #1
        ldrb r7, [r4], #1
        ldr r8, ={lay.font:#x}
        add r6, r6, r6, lsl #1
        add r8, r8, r6, lsl #2
        mov r9, #0
do_row:
        ldrb r0, [r8, r9]
        cmp r0, #0
        beq do_rnext
        ldr r1, ={W + NB:#x}
        add r2, r9, r9, lsl #1
        mov r3, r7, lsr #5
        add r2, r2, r3
        add r1, r1, r2, lsl #2
        and r3, r7, #31
        ldr r2, [r1]
        orr r2, r2, r0, lsl r3
        str r2, [r1]
        cmp r3, #27
        ble do_rnext
        rsb r3, r3, #32
        ldr r2, [r1, #4]
        orr r2, r2, r0, lsr r3
        str r2, [r1, #4]
do_rnext:
        add r9, r9, #1
        cmp r9, #12
        blt do_row
        b do_glyph
do_bits:
        mov r9, #0
db_row:
        mov r8, #0
db_word:
        ldr r0, ={W + NB:#x}
        add r1, r9, r9, lsl #1
        add r1, r1, r8
        add r0, r0, r1, lsl #2
        ldr r4, [r0]
        mov r5, r4, lsl #1
        cmp r8, #0
        ldrne r1, [r0, #-4]
        orrne r5, r5, r1, lsr #31
        cmp r9, #0
        beq db_noprev
        ldr r1, [r0, #-12]
        orr r5, r5, r1
        orr r5, r5, r1, lsl #1
        cmp r8, #0
        ldrne r1, [r0, #-16]
        orrne r5, r5, r1, lsr #31
db_noprev:
        bic r5, r5, r4
        mov r6, #0
db_bit:
        mov r7, #1
        tst r4, r7, lsl r6
        movne r2, #{d.name_body}
        bne db_put
        tst r5, r7, lsl r6
        beq db_bnext
        mov r2, #{d.name_rim}
db_put:
        add r0, r10, r8, lsl #5
        add r0, r0, r6
        add r1, r11, r9
        bl put_nib
db_bnext:
        add r6, r6, #1
        cmp r6, #32
        blt db_bit
        add r8, r8, #1
        cmp r8, #3
        blt db_word
        add r9, r9, #1
        cmp r9, #13
        blt db_row
        pop {{r4-r11, pc}}

        .pool

@ ---------------------------------------------------------------- page des attaques
@ r0 = choix -> tampon compose et palettes (PALBUF)
moves_render:
        push {{r4-r11, lr}}
        mov r11, r0
        ldr r0, ={lay.msrc:#x}
        ldr r1, ={lay.muniq:#x}
        ldr r2, ={lay.scratch:#x}
        bl expand
        ldr r0, ={W + NCELLS:#x}
        ldr r10, [r0]
        ldr r1, =G_MOVE
        mov r0, #0
        str r0, [r1]
        ldr r9, =CTYPES
        mov r0, #20
        str r0, [r9]
        str r0, [r9, #4]
        str r0, [r9, #8]
        str r0, [r9, #12]
        mov r8, #0
mr_cell:
        cmp r8, r10
        bge mr_cells_done
        ldr r4, ={W + CELLS:#x}
        add r4, r4, r8, lsl #4
        add r0, r4, #1
        bl name_hash
        bl lookup
        mov r5, #{19}
        mov r6, #0xFF
        orr r6, r6, #0xFF00
        cmp r0, #0
        ldrneb r5, [r0, #6]
        ldrneh r6, [r0, #4]
        str r5, [r9, r8, lsl #2]
        cmp r8, r11
        bne mr_notsel
        ldr r1, =G_MOVE
        cmp r0, #0
        ldrneh r2, [r0, #8]
        moveq r2, #0
        str r2, [r1]
mr_notsel:
        ldr r1, =0xFFFF
        cmp r6, r1
        beq mr_copy
        ldr r1, ={lay.ntab + 4:#x}
        ldr r2, ={lay.ntab:#x}
        ldr r2, [r2]
        add r2, r2, r2, lsl #1
        add r1, r1, r2, lsl #2
        add r1, r1, r6
        mov r0, r8
        bl draw_osc
        b mr_next
mr_copy:
        add r0, r4, #1
        ldr r1, =NAMEINK
        ldr r2, =PILLRECT
        add r2, r2, r8, lsl #4
        bl ink_blit
mr_next:
        add r8, r8, #1
        b mr_cell
mr_cells_done:
        ldr r7, =PALBUF
        mov r0, #0
        mov r1, #8
mr_zero:
        str r0, [r7], #4
        subs r1, r1, #1
        bne mr_zero
        sub r7, r7, #32
        ldr r0, ={g.ab.COLOURS[g.ab.I_PANEL]:#x}
        strh r0, [r7, #2]
        cmp r11, r10
        blt mr_content
        ldr r0, ={lay.pillbase:#x}
        mov r1, r7
        mov r2, #32
        bl copy32
{fill_empty}        cmp r11, #4
        bne mr_pals
        ldr r0, ={W + VARS + 0x20:#x}
        ldr r1, =CANCELINK
        ldr r2, =CANCELRECT
        bl ink_blit
        b mr_pals
mr_content:
        ldr r4, ={W + CELLS:#x}
        add r4, r4, r11, lsl #4
        add r0, r4, #8
        ldr r1, =PPINK
        ldr r2, =PPRECT
        bl ink_blit
        ldrb r0, [r4]
        ldr r1, ={W + SPR:#x}
        add r4, r1, r0, lsl #3
        bl badge_copy
mr_pals:
        ldr r0, ={lay.pillbase:#x}
        add r1, r7, #32
        mov r2, #32
        bl copy32
        mov r8, #0
mr_prow:
        ldr r0, ={lay.pillbase:#x}
        add r1, r7, #64
        add r1, r1, r8, lsl #5
        mov r2, #32
        bl copy32
        add r1, r7, #64
        add r1, r1, r8, lsl #5
        ldr r0, [r9, r8, lsl #2]
        mov r0, r0, lsl #1
        cmp r8, r11
        addeq r0, r0, #1
        ldr r2, ={lay.typepal:#x}
        add r2, r2, r0, lsl #3
        ldrh r0, [r2]
        strh r0, [r1, #{2 * ab.I_OUTLINE}]
        ldrh r0, [r2, #2]
        strh r0, [r1, #{2 * ab.I_SHADE}]
        ldrh r0, [r2, #4]
        strh r0, [r1, #{2 * ab.I_FILL}]
        ldrh r0, [r2, #6]
        strh r0, [r1, #{2 * ab.I_HI}]
        cmp r8, r11
        ldreq r0, ={d.cursor_on[0]:#x}
        ldreq r2, ={d.cursor_on[1]:#x}
        ldrne r0, ={d.cursor_off:#x}
        movne r2, r0
        strh r0, [r1, #{2 * ab.I_CUR}]
        strh r2, [r1, #{2 * ab.I_CUROUT}]
        add r8, r8, #1
        cmp r8, #4
        blt mr_prow
        ldr r0, ={lay.scratch:#x}
        ldr r1, ={CHAR_ADDR + 32:#x}
        mov r2, #{256 * 32}
        bl copy32
        pop {{r4-r11, pc}}

        .pool

@ r4 = enregistrement du badge choisi, r7 = PALBUF : tuiles du badge dans ses 8 cases, palette 8 (fond = panneau)
badge_copy:
        push {{r4-r11, lr}}
        ldr r0, =COUNTS
        mov r1, #0
        mov r2, #16
bc_clr:
        str r1, [r0], #4
        subs r2, r2, #1
        bne bc_clr
        ldrh r5, [r4, #4]
        ldr r6, ={OBJ_B:#x}
        add r6, r6, r5, lsl #5
        ldr r8, ={OBJ_B_END:#x}
        mov r9, #0
bc_count:
        add r0, r6, r9
        cmp r0, r8
        movhs r1, #0
        ldrlob r1, [r0]
        ldr r2, =COUNTS
        and r3, r1, #15
        ldr ip, [r2, r3, lsl #2]
        add ip, ip, #1
        str ip, [r2, r3, lsl #2]
        mov r3, r1, lsr #4
        ldr ip, [r2, r3, lsl #2]
        add ip, ip, #1
        str ip, [r2, r3, lsl #2]
        add r9, r9, #1
        cmp r9, #256
        blt bc_count
        mov r10, #1
        ldr r2, =COUNTS
bc_free:
        ldr r0, [r2, r10, lsl #2]
        cmp r0, #0
        beq bc_found
        add r10, r10, #1
        cmp r10, #16
        blt bc_free
        mov r10, #1
bc_found:
        ldrb r0, [r4, #6]
        and r0, r0, #15
        ldr r1, =0x05000600
        add r0, r1, r0, lsl #5
        mov r1, r7
        mov r2, #32
        bl copy32
{free2}        ldr r0, ={d.badge_bg:#x}
        add r1, r7, r10, lsl #1
        strh r0, [r1]
        mov r11, #0
bc_tile:
        ldr r0, =BADGESLOT
        ldr r0, [r0, r11, lsl #2]
        ldr r1, ={lay.scratch:#x}
        add r5, r1, r0
        mov r9, #0
bc_byte:
        add r0, r6, r11, lsl #5
        add r0, r0, r9
        cmp r0, r8
        movhs r1, #0
        ldrlob r1, [r0]
{fill_reg}        orr r2, r2, r3, lsl #4
        strb r2, [r5, r9]
        add r9, r9, #1
        cmp r9, #32
        blt bc_byte
        add r11, r11, #1
        cmp r11, #8
        blt bc_tile
        pop {{r4-r11, pc}}

        .pool

@ ---------------------------------------------------------------- signature de la page des attaques
@ r0 = choix -> r0 = signature (choix, cases, attributs et tuiles des sprites classes)
moves_sig:
        push {{r4-r9, lr}}
        mov r9, r0, lsl #24
        ldr r0, ={W + NCELLS:#x}
        ldr r8, [r0]
        add r9, r9, r8, lsl #20
        mov r7, #0
ms_cell:
        cmp r7, r8
        bge ms_done
        ldr r4, ={W + CELLS:#x}
        add r4, r4, r7, lsl #4
        ldrb r0, [r4]
        bl sig_one
        add r5, r4, #1
        bl sig_list
        add r5, r4, #8
        bl sig_list
        add r7, r7, #1
        b ms_cell
ms_done:
        mov r0, r9
        pop {{r4-r9, pc}}

@ r5 = liste -> r9 += signature de chaque sprite
sig_list:
        push {{r4-r6, lr}}
        ldrb r6, [r5], #1
sl_loop:
        subs r6, r6, #1
        blt sl_done
        ldrb r0, [r5], #1
        bl sig_one
        b sl_loop
sl_done:
        pop {{r4-r6, pc}}

@ r0 = index -> r9 = r9 * 33 + attributs + somme des mots de ses tuiles ; detruit r0-r3, ip
sig_one:
        push {{r4-r6, lr}}
        ldr r1, ={W + SPR:#x}
        add r4, r1, r0, lsl #3
        ldmia r4, {{r0, r1}}
        add r9, r9, r9, lsl #5
        add r9, r9, r0
        eor r9, r9, r1, ror #7
        ldrb r0, [r4, #3]
        ldr r2, =WTAB
        ldrb r5, [r2, r0]
        ldr r2, =HTAB
        ldrb r6, [r2, r0]
        mul r2, r5, r6
        mov r2, r2, lsr #1
        ldrh r0, [r4, #4]
        ldr r1, ={OBJ_B:#x}
        add r0, r1, r0, lsl #5
        ldr r3, ={OBJ_B_END:#x}
sg_loop:
        subs r2, r2, #4
        blt sg_done
        cmp r0, r3
        bhs sg_done
        ldr r1, [r0], #4
        add r9, r9, r1
        b sg_loop
sg_done:
        pop {{r4-r6, pc}}

        .pool

@ ---------------------------------------------------------------- etat de la barre
@ r0 = page voulue (2, 3) -> r0 = 1 si la barre peut s'afficher (deja active, ou zones VRAM vides)
bar_guard:
        ldr r1, =G_MODE
        ldr r1, [r1]
        cmp r1, #0
        movne r0, #1
        bxne lr
        mov ip, #0x04000000
        add ip, ip, #0x1000
        ldr r1, [ip]
        and r2, r1, #0x00300000
        cmp r2, #0
        bne bg_no
        tst r1, #0x10
        beq bg_no
        ldr r1, ={MAP_ADDR:#x}
        mov r2, #0x800
bg_map:
        ldr r3, [r1], #4
        cmp r3, #0
        bne bg_no
        subs r2, r2, #4
        bne bg_map
        ldr r1, ={CHAR_ADDR:#x}
        ldr r2, ={TILES_USED * 32}
bg_chr:
        ldr r3, [r1], #4
        cmp r3, #0
        bne bg_no
        subs r2, r2, #4
        bne bg_chr
        mov r0, #1
        bx lr
bg_no:
        mov r0, #0
        bx lr

        .pool

@ r0 = page (2 commandes, 3 attaques) ; choix dans G_SEL
bar_step:
        push {{r4-r11, lr}}
        mov r4, r0
        ldr r5, =G_MODE
        ldr r6, [r5]
        cmp r6, #0
        bne bs_active
        mov ip, #0x04000000
        ldrh r0, [ip, #0xC]
        ldr r1, =SAVE
        str r0, [r1]
        ldr r0, [ip]
        and r0, r0, #0x6000
        str r0, [r1, #4]
        ldrh r0, [ip, #4]
        str r0, [r1, #8]
        ldr r0, [ip, #0x210]
        str r0, [r1, #12]
        ldr r0, =0x05000100
        ldr r1, =PALSAVE
        mov r2, #64
        bl copy32
        ldr r0, =0x05000180
        ldr r1, =PALSAVE + 64
        mov r2, #128
        bl copy32
bs_active:
        cmp r6, r4
        beq bs_same
        bl det_hide
        str r4, [r5]
        ldr r0, =G_SIG
        mvn r1, #0
        str r1, [r0]
        cmp r4, #2
        ldreq r0, ={lay.cmap:#x}
        ldrne r0, ={lay.mmap:#x}
        ldr r1, ={MAP_ADDR + ROW0 * 64:#x}
        mov r2, #512
        bl copy32
        cmp r4, #2
        bne bs_same
        ldr r0, ={lay.csrc:#x}
        ldr r1, ={lay.cuniq:#x}
        ldr r2, ={CHAR_ADDR + 32:#x}
        bl expand
bs_same:
        mov ip, #0x04000000
        ldr r0, ={BG2CNT:#x}
        strh r0, [ip, #0xC]
        mov r0, #0
        strh r0, [ip, #0x18]
        strh r0, [ip, #0x1A]
        cmp r4, #2
        ldreq r0, ={WIN_CMD[0]:#x}
        ldrne r0, ={d.tab_window[0]:#x}
        strh r0, [ip, #0x40]
        ldr r0, ={WIN_BAR[0]:#x}
        strh r0, [ip, #0x42]
        cmp r4, #2
        ldreq r0, ={WIN_CMD[1]:#x}
        ldrne r0, ={d.tab_window[1]:#x}
        strh r0, [ip, #0x44]
        ldr r0, ={WIN_BAR[1]:#x}
        strh r0, [ip, #0x46]
        cmp r4, #2
        ldreq r0, ={WININ:#x}
        ldrne r0, ={WININ_MOVES:#x}
        strh r0, [ip, #0x48]
        mov r0, #{WINOUT}
        strh r0, [ip, #0x4A]
        ldr r0, [ip]
        orr r0, r0, #0x6000
        str r0, [ip]
        ldr r1, =SAVE
        ldr r1, [r1, #8]
        tst r1, #0x20
        bne bs_novc
        ldrh r0, [ip, #4]
        bic r0, r0, #0xFF00
        bic r0, r0, #0xA0
        orr r0, r0, #{VCOUNT_LINE << 8:#x}
        orr r0, r0, #0x20
        strh r0, [ip, #4]
        ldr r0, [ip, #0x210]
        orr r0, r0, #4
        str r0, [ip, #0x210]
bs_novc:
        ldr r0, =G_SEL
        ldr r0, [r0]
        cmp r4, #2
        bne bs_moves
        cmp r0, #4
        movge r0, #0
        ldr r1, ={lay.cpal:#x}
        add r0, r1, r0, lsl #6
        ldr r1, =PALBUF + 32
        mov r2, #64
        bl copy32
        ldr r0, =PALSAVE
        ldr r1, =PALBUF
        mov r2, #32
        bl copy32
        ldr r0, =PALSAVE + 96
        ldr r1, =PALBUF + 96
        mov r2, #96
        bl copy32
        b bs_pals
bs_moves:
        mov r6, r0
        bl moves_sig
        ldr r1, =G_SIG
        ldr r2, [r1]
        cmp r0, r2
        beq bs_det
        str r0, [r1]
        mov r0, r6
        bl moves_render
bs_det:
        ldr r0, =G_MODE
        ldr r0, [r0]
        cmp r0, #3
        bne bs_pals
        bl det_step
bs_pals:
        bl write_pals
        pop {{r4-r11, pc}}

        .pool

@ barre effacee : carte et tuiles remises a zero, registres et palettes rendus
bar_off:
        push {{r4, lr}}
        ldr r4, =G_MODE
        ldr r0, [r4]
        cmp r0, #0
        beq bo_done
        mov r0, #0
        str r0, [r4]
        ldr r1, =DSTATE
        str r0, [r1]
        ldr r1, ={MAP_ADDR:#x}
        mov r2, #0x800
bo_map:
        str r0, [r1], #4
        subs r2, r2, #4
        bne bo_map
        ldr r1, ={CHAR_ADDR:#x}
        ldr r2, ={TILES_USED * 32}
bo_chr:
        str r0, [r1], #4
        subs r2, r2, #4
        bne bo_chr
        mov ip, #0x04000000
        ldr r1, =SAVE
        ldr r0, [r1]
        strh r0, [ip, #0xC]
        ldr r0, [ip]
        bic r0, r0, #0x6000
        ldr r2, [r1, #4]
        orr r0, r0, r2
        str r0, [ip]
        ldr r2, [r1, #8]
        tst r2, #0x20
        bne bo_vc
        ldrh r0, [ip, #4]
        bic r0, r0, #0xFF00
        bic r0, r0, #0xA0
        and r2, r2, #0xFF00
        orr r0, r0, r2
        ldr r2, [r1, #8]
        and r2, r2, #0xA0
        orr r0, r0, r2
        strh r0, [ip, #4]
        ldr r0, [ip, #0x210]
        bic r0, r0, #4
        ldr r2, [r1, #12]
        and r2, r2, #4
        orr r0, r0, r2
        str r0, [ip, #0x210]
bo_vc:
        ldr r0, =PALSAVE
        ldr r1, =0x05000100
        mov r2, #64
        bl copy32
        ldr r0, =PALSAVE + 64
        ldr r1, =0x05000180
        mov r2, #128
        bl copy32
bo_done:
        pop {{r4, pc}}

@ palettes 8-9 et 12-15 du haut <- PALBUF ; detruit r0-r3, ip
write_pals:
        push {{r4-r10, lr}}
        ldr r0, =PALBUF
        ldr r1, =0x05000100
        mov r2, #64
        bl copy32
        ldr r0, =PALBUF + 64
        ldr r1, =0x05000180
        mov r2, #128
        bl copy32
        pop {{r4-r10, pc}}

{_det_source(spec) if spec.ddata else _det_stub()}

@ ---------------------------------------------------------------- touches : L (details) puis croix 2 x 2
@ appele en Thumb (blx) a la place du bl de l'ajustement des touches ; r1 = gSystem. Les touches maintenues sont
@ relevees AVANT l'ajustement du jeu (le mode « L = A » des options changerait L en A) ; sur la page des attaques,
@ L est retiree des champs du jeu (maintenues, appuyees, repetees) : elle ne sert qu'aux details, jamais a choisir.
@ L+R (echange) est lu dans KEYINPUT par l'interruption : non concerne. L'ajustement d'origine relit gSystem.
key_hook:
        push {{r1, r4, lr}}
        ldr r0, [r1, #0x44]
        ldr r2, =G_KEYS
        str r0, [r2]
        ldr r2, =G_MODE
        ldr r2, [r2]
        cmp r2, #3
        bne kh_orig
{_mask_fields(KEY_L)}
kh_orig:
        ldr ip, ={spec.key_orig:#x}
        blx ip
        pop {{r1}}
{_remap_source() if d.remap else "@ croix du jeu gardee (menu deja en 2 x 2)"}
kh_out:
        pop {{r4, lr}}
        bx lr

        .pool
        .align 4
REMAP:  .word {_bytes_words([b for row in g.CMD_REMAP for b in row])}
WTAB:   .word {_bytes_words(wt)}
HTAB:   .word {_bytes_words(ht)}
NAMEINK: .word {_bytes_words(name_ink)}
PPINK:  .word {_bytes_words(pp_ink)}
CANCELINK: .word {_bytes_words(cancel_ink)}
        .align 4
PILLPOS: .word {pills}
PILLRECT: .word {pill_rects}
PPRECT: .word {d.pp_rect[0]}, {d.pp_rect[1]}, {d.pp_rect[2]}, {d.pp_rect[3]}
CANCELRECT: .word {d.cancel_rect[0]}, {d.cancel_rect[1]}, {d.cancel_rect[2]}, {d.cancel_rect[3]}
BADGESLOT: .word {badge_slots}
STATE:  .word 0x300, 0, 1, 0
G_MODE: .word 0
G_WANT: .word 0
G_SEL:  .word 0xFF
G_UNK:  .word 0
G_SIG:  .word 0
G_MOVE: .word 0
G_EARLY: .word 0
G_KEYS: .word 0
G_DHOST: .word 0
DSTATE: .word 0, 0, 0, 0, 0, 0
NUMBUF: .word 0, 0
W_CB:   .word 0
H_MIN:  .word 0, 0, 0
INK:    .space 44
CTYPES: .space 16
COUNTS: .space 64
SAVE:   .space 16
PALSAVE: .space 192
PALBUF: .space 192
"""


def _det_stub() -> str:
    return """
det_step:
det_hide:
        bx lr
"""


def _det_source(spec) -> str:
    """Etat 2 (L maintenue) : panneau de details de l'attaque choisie (portage du panneau de Noire, wide_d), theme
    blanc ; donnees et tampon a la fin de l'overlay 21 (charge pendant tout le combat)."""
    from . import attack_bar as ab
    from . import gen4_bar as g
    d = dlayout_of(spec)
    D = d.oscd
    py = ab.PANEL_Y
    pbadge = ab.panel_slots(ab.P_BADGE, 32)
    pcat = ab.panel_slots(ab.P_CAT, 24)[0] * 32
    bar_badge = list(g.da_of(spec.style).badge_slots)
    lay = layout_of(spec)
    text, label, shadow = g.PANEL_INK
    badge_pairs = ", ".join(f"{b * 32}, {q * 32}" for b, q in zip(bar_badge, pbadge))
    return f"""
        .pool

@ panneau efface (carte des rangees du panneau a zero) ; garde r4-r11
det_hide:
        ldr r1, =DSTATE
        ldr r0, [r1]
        cmp r0, #0
        bxeq lr
        mov r0, #0
        str r0, [r1]
        ldr r1, ={MAP_ADDR + ab.PANEL_ROW0 * 64:#x}
        mov r2, #{ab.PANEL_SLOTS // 2}
dh_clr:
        str r0, [r1], #4
        subs r2, r2, #1
        bne dh_clr
        bx lr

@ Etat 2 : L maintenue, attaque reconnue, overlay 21 charge -> panneau ; garde r4-r11
det_step:
        push {{r4-r11, lr}}
        ldr r11, =DSTATE
        ldr r0, =G_KEYS
        ldr r0, [r0]
        tst r0, #{KEY_DETAILS:#x}
        beq dt_hide
        ldr r0, =G_DHOST
        ldr r0, [r0]
        cmp r0, #0
        beq dt_hide
        ldr r10, ={D:#x}
        ldr r0, [r10]
        ldr r1, =0x4443534F
        cmp r0, r1
        bne dt_hide
        ldr r0, =G_MOVE
        ldr r4, [r0]
        cmp r4, #0
        beq dt_hide
        ldrh r1, [r10, #4]
        cmp r4, r1
        bhs dt_hide
        ldr r0, =G_SEL
        ldr r5, [r0]
        add r6, r4, r5, lsl #16
        ldr r0, [r11]
        cmp r0, #0
        beq dt_draw
        ldr r0, [r11, #4]
        cmp r0, r6
        beq dt_show
dt_draw:
        str r6, [r11, #4]
        mov r0, r4
        bl ds_render
        ldr r0, [r11]
        cmp r0, #0
        bne dt_show
        ldr r0, ={d.pmap:#x}
        ldr r1, ={MAP_ADDR + ab.PANEL_ROW0 * 64:#x}
        mov r2, #{ab.PANEL_SLOTS * 2}
        bl copy32
        mov r0, #1
        str r0, [r11]
dt_show:
        ldr r1, =PALBUF + 32
        ldr r0, [r11, #12]
        strh r0, [r1, #{2 * ab.I_ICON}]
        ldr r0, [r11, #16]
        strh r0, [r1, #{2 * ab.I_ICON_DK}]
        ldr r0, [r11, #20]
        strh r0, [r1, #{2 * ab.I_ACCENT}]
        ldr r0, ={g.PANEL_FIXED[ab.I_LABEL]:#x}
        strh r0, [r1, #{2 * ab.I_LABEL}]
        ldr r0, ={g.PANEL_FIXED[ab.I_CHIP]:#x}
        strh r0, [r1, #{2 * ab.I_CHIP}]
        ldr r0, ={g.PANEL_FIXED[ab.I_CHIP_LINE]:#x}
        strh r0, [r1, #{2 * ab.I_CHIP_LINE}]
        mov ip, #0x04000000
        ldr r0, ={WIN_PANEL[0]:#x}
        strh r0, [ip, #0x40]
        ldr r0, ={WIN_PANEL[1]:#x}
        strh r0, [ip, #0x44]
        ldr r0, ={WININ_PANEL:#x}
        strh r0, [ip, #0x48]
        ldr r0, [ip]
        orr r0, r0, #0x2000
        str r0, [ip]
        b dt_out
dt_hide:
        bl det_hide
dt_out:
        pop {{r4-r11, pc}}

@ r0 = attaque -> panneau complet dans PSCRATCH puis en VRAM ; garde r4-r11
ds_render:
        push {{r4-r11, lr}}
        mov r4, r0
        ldr r8, ={D:#x}
        ldr r5, ={d.psrc:#x}
        ldr r6, ={d.pscratch:#x}
        mov r7, #{ab.PANEL_SLOTS}
dr_art:
        ldrh r0, [r5], #2
        ldr r1, ={d.puniq:#x}
        add r1, r1, r0, lsl #5
        mov r2, #8
dr_tile:
        ldr r3, [r1], #4
        str r3, [r6], #4
        subs r2, r2, #1
        bne dr_tile
        subs r7, r7, #1
        bne dr_art
        ldr r0, [r8, #16]
        add r0, r0, r8
        mov r1, r4, lsl #1
        ldrh r0, [r0, r1]
        ldr r1, [r8, #20]
        add r1, r1, r8
        add r0, r0, r1
        mov r1, #{ab.P_NAME[0]}
        mov r2, #{ab.P_NAME[1] - py}
        mov r3, #{text}
        bl ds_text
        ldr r9, [r8, #24]
        add r9, r9, r8
        add r9, r9, r4, lsl #2
        ldr r0, [r8, #28]
        add r0, r0, r8
        mov r1, #{ab.CHIPS[0][0] + 5}
        mov r2, #{ab.CHIP_TEXT_Y - py}
        mov r3, #{label}
        bl ds_text
        ldrb r0, [r9, #1]
        mov r1, #255
        bl ds_number
        ldr r0, =NUMBUF
        bl ds_width
        rsb r1, r0, #{ab.CHIPS[0][0] + ab.CHIPS[0][2] - 5}
        ldr r0, =NUMBUF
        mov r2, #{ab.CHIP_TEXT_Y - py}
        mov r3, #{text}
        bl ds_text
        ldrb r0, [r9, #1]
        mov r1, #0
        mov r2, #{ab.CHIPS[0][0] + ab.GAUGE_X}
        bl ds_gauge
        ldr r0, [r8, #32]
        add r0, r0, r8
        mov r1, #{ab.CHIPS[1][0] + 5}
        mov r2, #{ab.CHIP_TEXT_Y - py}
        mov r3, #{label}
        bl ds_text
        ldrb r0, [r9, #2]
        mov r1, #100
        bl ds_number
        ldr r0, =NUMBUF
        bl ds_width
        rsb r1, r0, #{ab.CHIPS[1][0] + ab.CHIPS[1][2] - 5}
        ldr r0, =NUMBUF
        mov r2, #{ab.CHIP_TEXT_Y - py}
        mov r3, #{text}
        bl ds_text
        ldrb r0, [r9, #2]
        mov r1, #1
        mov r2, #{ab.CHIPS[1][0] + ab.GAUGE_X}
        bl ds_gauge
        ldr r0, [r8, #12]
        add r0, r0, r8
        mov r1, r4, lsl #1
        ldrh r0, [r0, r1]
        ldr r1, [r8, #20]
        add r1, r1, r8
        add r0, r0, r1
        mov r1, #{ab.P_NAME[0]}
        mov r2, #{ab.P_DESC_Y - py}
        mov r3, #{text}
        bl ds_text
        ldr r5, =BADGEPAIRS
        mov r6, #8
dr_badge:
        ldmia r5!, {{r0, r1}}
        ldr r2, ={lay.scratch:#x}
        add r0, r0, r2
        ldr r2, ={d.pscratch:#x}
        add r1, r1, r2
        mov r2, #32
        bl copy32
        subs r6, r6, #1
        bne dr_badge
        ldrb r0, [r9]
        cmp r0, #2
        movgt r0, #2
        ldr r1, ={d.cattab:#x}
        ldr r1, [r1, r0, lsl #2]
        ldr r2, =DSTATE
        mov r3, r1, lsl #16
        mov r3, r3, lsr #16
        str r3, [r2, #12]
        mov r3, r1, lsr #16
        str r3, [r2, #16]
        ldr r1, ={d.picons:#x}
        mov r2, #192
        mla r0, r2, r0, r1
        mov r5, r0
        ldr r1, ={d.pscratch + pcat:#x}
        mov r2, #96
        bl copy_bytes
        add r0, r5, #96
        ldr r1, ={d.pscratch + pcat + 32 * 32:#x}
        mov r2, #96
        bl copy_bytes
        ldr r0, =G_SEL
        ldr r0, [r0]
        ldr r1, =CTYPES
        ldr r0, [r1, r0, lsl #2]
        ldr r1, ={d.typeacc:#x}
        mov r0, r0, lsl #1
        ldrh r0, [r1, r0]
        ldr r1, =DSTATE
        str r0, [r1, #20]
        ldr r0, ={d.pscratch:#x}
        ldr r1, ={CHAR_ADDR + PANEL_TILE0 * 32:#x}
        mov r2, #{ab.PANEL_SLOTS * 32}
        bl copy32
        pop {{r4-r11, pc}}

@ r0 = source, r1 = destination, r2 = octets (multiple de 4) ; detruit r0-r3
copy_bytes:
        ldr r3, [r0], #4
        str r3, [r1], #4
        subs r2, r2, #4
        bne copy_bytes
        bx lr

@ r0 = valeur, r1 = maximum (0, 1 ou plus que le maximum : « --- ») -> NUMBUF ; detruit r0-r3, ip
ds_number:
        cmp r0, #1
        bls dn_dash0
        cmp r0, r1
        bgt dn_dash0
        ldr r1, =NUMBUF
        ldr ip, ={D:#x}
        mov r2, #0
dn_hundreds:
        cmp r0, #100
        subge r0, r0, #100
        addge r2, r2, #1
        bge dn_hundreds
        mov r3, #0
dn_tens:
        cmp r0, #10
        subge r0, r0, #10
        addge r3, r3, #1
        bge dn_tens
        cmp r2, #0
        beq dn_no_hundreds
        add r2, r2, #36
        ldrb r2, [ip, r2]
        strb r2, [r1], #1
        b dn_write_tens
dn_no_hundreds:
        cmp r3, #0
        beq dn_ones
dn_write_tens:
        add r3, r3, #36
        ldrb r3, [ip, r3]
        strb r3, [r1], #1
dn_ones:
        add r0, r0, #36
        ldrb r0, [ip, r0]
        strb r0, [r1], #1
        mov r0, #0xFF
        strb r0, [r1]
        bx lr
dn_dash0:
        ldr r1, =NUMBUF
        ldr ip, ={D:#x}
        ldrb r0, [ip, #46]
        strb r0, [r1]
        strb r0, [r1, #1]
        strb r0, [r1, #2]
        mov r0, #0xFF
        strb r0, [r1, #3]
        bx lr

@ r0 = texte -> r0 = largeur (somme des avances) ; detruit r1-r3
ds_width:
        push {{r4, lr}}
        ldr r4, ={D:#x}
        ldr r1, [r4, #8]
        add r4, r4, r1
        mov r1, #0
dw_next:
        ldrb r2, [r0], #1
        cmp r2, #0xFF
        beq dw_end
        cmp r2, #0xFE
        beq dw_next
        mov r3, #48
        mla r2, r2, r3, r4
        ldrb r2, [r2, #2]
        add r1, r1, r2
        b dw_next
dw_end:
        mov r0, r1
        pop {{r4, pc}}

@ jauge : r0 = valeur, r1 = 0 puissance / 1 precision, r2 = x de depart ; garde r4-r11
ds_gauge:
        push {{r4-r11, lr}}
        cmp r0, #1
        bls dg_done
        cmp r1, #0
        moveq r3, #255
        movne r3, #100
        cmp r0, r3
        bgt dg_done
        cmp r1, #0
        moveq r3, #{ab.GAUGE_K[0][0]}
        ldreq r4, ={ab.GAUGE_K[0][1]}
        movne r3, #{ab.GAUGE_K[1][0]}
        ldrne r4, ={ab.GAUGE_K[1][1]}
        cmp r0, r3
        movgt r0, r3
        mov r3, #{ab.GAUGE_W}
        mul r5, r0, r3
        mul r0, r5, r4
        movs r5, r0, lsr #16
        beq dg_done
        mov r6, r2
        ldr r10, ={d.pscratch:#x}
        mov r7, #{ab.GAUGE_Y - py}
dg_row:
        mov r8, #0
dg_px:
        add ip, r6, r8
        mov lr, r7, lsr #3
        mov lr, lr, lsl #10
        and r3, r7, #7
        add lr, lr, r3, lsl #2
        mov r3, ip, lsr #3
        add lr, lr, r3, lsl #5
        mov r3, ip, lsr #1
        and r3, r3, #3
        add lr, lr, r3
        ldrb r3, [r10, lr]
        tst ip, #1
        andne r3, r3, #0x0F
        orrne r3, r3, #{ab.I_ACCENT << 4}
        andeq r3, r3, #0xF0
        orreq r3, r3, #{ab.I_ACCENT}
        strb r3, [r10, lr]
        add r8, r8, #1
        cmp r8, r5
        blt dg_px
        add r7, r7, #1
        cmp r7, #{ab.GAUGE_Y - py + 2}
        blt dg_row
dg_done:
        pop {{r4-r11, pc}}

@ r0 = texte (indices, 0xFE ligne, 0xFF fin), r1 = x, r2 = y (relatif au panneau), r3 = index du corps
@ -> r0 = x de fin ; ombre -> {shadow} ; garde r4-r11
ds_text:
        push {{r4-r11, lr}}
        mov r4, r0
        mov r5, r1
        orr r6, r2, r3, lsl #16
        ldr r3, =DSTATE
        str r1, [r3, #8]
        ldr r9, ={D:#x}
        ldr r0, [r9, #8]
        add r9, r9, r0
        ldr r10, ={d.pscratch:#x}
dt_next:
        ldrb r0, [r4], #1
        cmp r0, #0xFF
        beq dt_end
        cmp r0, #0xFE
        bne dt_glyph
        ldr r3, =DSTATE
        ldr r5, [r3, #8]
        add r6, r6, #12
        b dt_next
dt_glyph:
        mov r1, #48
        mla r11, r0, r1, r9
        ldrb r0, [r11]
        add r0, r5, r0
        mov r8, #0
dt_row:
        add r3, r11, #3
        add r3, r3, r8, lsl #1
        add r3, r3, r8
        ldrb r1, [r3]
        ldrb ip, [r3, #1]
        orr r1, ip, r1, lsl #8
        ldrb ip, [r3, #2]
        orr r1, ip, r1, lsl #8
        cmp r1, #0
        beq dt_rownext
        mov r2, #0
dt_col:
        rsb r3, r2, #11
        mov r3, r3, lsl #1
        mov r3, r1, lsr r3
        ands r3, r3, #3
        beq dt_colnext
        cmp r3, #1
        moveq r3, r6, lsr #16
        movne r3, #{shadow}
        add ip, r0, r2
        cmp ip, #256
        bge dt_colnext
        mov lr, r6, lsl #16
        add lr, r8, lr, lsr #16
        mov r7, lr, lsr #3
        and lr, lr, #7
        mov lr, lr, lsl #2
        add lr, lr, r7, lsl #10
        mov r7, ip, lsr #3
        add lr, lr, r7, lsl #5
        mov r7, ip, lsr #1
        and r7, r7, #3
        add lr, lr, r7
        ldrb r7, [r10, lr]
        tst ip, #1
        andne r7, r7, #0x0F
        orrne r7, r7, r3, lsl #4
        andeq r7, r7, #0xF0
        orreq r7, r7, r3
        strb r7, [r10, lr]
dt_colnext:
        add r2, r2, #1
        cmp r2, #12
        blt dt_col
dt_rownext:
        add r8, r8, #1
        cmp r8, #15
        blt dt_row
        ldrb r1, [r11, #2]
        add r5, r5, r1
        b dt_next
dt_end:
        mov r0, r5
        pop {{r4-r11, pc}}

        .pool
        .align 4
BADGEPAIRS: .word {badge_pairs}
"""


def build(irq_addr: int, auto, spec: Gen4Spec, base: int):
    """(programme ITCM, symboles)."""
    blob, syms = armasm.assemble_symbols(source(irq_addr, auto, spec), base)
    return blob, syms
