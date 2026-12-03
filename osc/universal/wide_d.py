# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Menu de commandes « D elargi » (celui de HGSS : message a gauche, quatre pastilles ATTAQUE / SAC / POKEMON /
FUITE a droite) sur l'ecran du haut de Noire / Blanche, legerement transparent.

Donnees : `data/wide_d_bar.json`, barre redessinee (T24, dessin OSC original valide par l'utilisateur sur maquette :
etude-menu-noire/maquette_d2.py + donnees_d2.py) : une seule barre de 32 x 6 cases (rangees 18-23 ; y 144-191) =
cadre gris, panneau de message sombre a gauche, 4 pastilles ATTAQUE / SAC / POKEMON / FUITE a droite ; 77 tuiles
uniques, 2 palettes (rangees 18-20 / 21-23) ; la selection reecrit 4 couleurs de la pastille choisie (+1 neutre) : vive et contour blanc, les autres attenuees.
La zone de texte du jeu (colonnes 1-14, rangees 19-22) n'a pas d'entree : le message du jeu y reste.
Les quatre libelles sont redessines a la conversion dans la langue de la ROM (labels.py : FIGHT / BAG / POKeMON /
RUN en anglais...) ; l'art fige en francais reste la reference (francais redessine identique a l'octet).

Sur Noire :
  * calque BG2 du haut (actif mais vide en combat) : tuiles au bloc 6 (96 Ko, libres), carte au bloc 20
    (40 Ko, libre), palettes BG 11 et 12 (aucune carte visible ne les utilise) ; BG2CNT, BLDCNT/BLDALPHA,
    palettes et defilement de BG2 sont sauves puis rendus ;
  * la boite de texte du jeu (BG1) est masquee partout dans la barre sauf la zone de texte (136 entrees de carte,
    rendues ensuite) ; le fond de la boite (BG1, palette 0, couleur 12, noir) prend la teinte du panneau ;
  * transparence legere et uniforme : BG1 et BG2 premieres cibles d'un seul melange alpha EVA 15 / EVB 1 ;
  * le jeu recopie ses palettes BG a chaque VBlank, apres nous : une interruption VCount (ligne 136, juste
    avant la zone) est activee pendant le menu, et les palettes 11-12 y sont reecrites ; DISPSTAT et IE rendus ;
  * navigation 2 x 2 par l'accroche de la lecture des touches (remappage de la croix, table NR-X7-1) ;
  * page de commandes = combat (93/94), BG0 du bas actif, BG3 eteint, BG0 du bas non defile ; sans BG0 du bas
    (animations, messages : fond Poke Ball seul) la scene reste en haut ;
  * page des attaques (BG0 du bas defile de 256) : barre des attaques (C13, attack_bar.py) sur BG2 du haut,
    rangees 16-23, sans echange : noms et PP recopies de la fenetre bitmap de BG2 du bas, badges de type
    (sprites 32 x 16) et curseur (sprite 4) lus dans l'OAM du bas, pastilles colorees par la couleur du badge,
    BG1 du haut cache, palettes 10-15 reecrites en VCount (ligne 40) ; L maintenue (Etat 2) : panneau de details
    de l'attaque choisie (rangees 6-15 ; id lu dans le Pokemon actif, textes et police du jeu tires de la ROM
    a la conversion, details.py, places a la fin d'un overlay de combat) ; fenetre bitmap non reconnue : echange
    plein ecran comme avant, l'invite repassant sur une ligne (carte de BG1 seulement) ;
  * sac, equipe (BG3 du bas) : echange plein ecran ; glissement entre les pages (defilement intermediaire) :
    la scene reste en haut ; L+R : le menu du bas plein ecran.
"""
from __future__ import annotations

import dataclasses
import json
import pathlib
import struct

from . import armasm

DATA = pathlib.Path(__file__).resolve().parent / "data" / "wide_d_bar.json"
TILES_ADDR, MAP_BLOCK, CHAR_BLOCK = 0x06018000, 20, 6
PAL_TOP, PAL_BOTTOM = 11, 12
EVA, EVB = 15, 1                           # 12/4 puis 14/2 trop transparents (utilisateur, Noire 2 sur herbes)
BOX_FILL = 0x05000000 + 12 * 2             # fond de la boite de texte du jeu (BG1 du haut, palette 0, couleur 12)
VCOUNT_LINE = 136                          # le jeu recopie ses palettes en VBlank : on les reecrit ici, avant y 144
@dataclasses.dataclass(frozen=True)
class Variant:
    """Ce qui change d'un jeu a l'autre : lecture des touches (site, ARM ou Thumb), fonction de defilement BG,
    fenetre de texte attendue, curseur du bas, navigation native, invites a couper."""
    name: str
    key_signature: bytes
    key_site: int                          # decalage du site dans la signature
    key_word: bytes                        # octets remplaces (4)
    key_kind: str                          # "arm" : movs r1,r0,lsr #16 ; "thumb" : lsl r0,#16 ; ldr r1,[r4,#0xC]
    bg_signature: bytes
    bg_kind: str                           # "arm" : ldr r7,=g apres la signature ; "thumb" : ldr r7,=g en +2
    guard: tuple                           # ((rangee, colonne, tuile), ...) de la fenetre de texte, hors zone
    remap: tuple                           # (droite, gauche, haut, bas) -> bit natif, par commande
    prompts: tuple                         # (fichier de a/0/0/2, entree) des invites « Que doit faire X ? »
    moves: tuple = ()                      # Etat 2 : (g - pointeur de la table d'overlays, +a, +client, +acteur,
                                           # +attaques, pas) : g = variable du module de combat, a la meme place
                                           # relative que le pointeur trouve par signature dans toutes les langues
                                           # (Noire 2 FR / Black 2 US Redux : -0x770, memes litteraux decales de
                                           # -0x20) ; C = [[g]+a], client Z = [C+client] avec [Z] == C, BPP = [Z+acteur]
    host: int = -1                         # Etat 2 : overlay de combat qui porte les donnees (a sa fin)
    battle: tuple = ()                     # overlays charges en combat (la place apres l'hote doit etre libre)
    texts: tuple = ()                      # Etat 2 : fichiers de a/0/0/2 (details.TEXTS_*)
    field: tuple = ()                      # (overlay du terrain, overlay du C-Gear) : terrain sans C-Gear = une
                                           # interface du bas a pris la main (menu X, sauvegarde) -> echange


# Noire / Blanche (releves NR-VRAM-2, NR-X7-1) : fenetre rangees 19-22, colonnes 1-30, tuiles 0x09 + 30 r + c - 1 ;
# garde hors de la zone masquee : (19,1) = 0x09 et (22,14) = 0x70. Navigation native : ATT 0 1 1 2, SAC 0 1 1 3,
# POKEMON 0 2 3 2, FUITE 3 3 1 2 (haut, bas, gauche, droite).
BW = Variant(
    "Black/White",
    bytes.fromhex("b010d0e1b000d3e1000081e1230620e0230600e00008a0e12038a0e1401003e2203003e28110e0e1c330e0e1200801e0"
                  "000003e00008a0e12018b0e1"), 56, bytes.fromhex("2018b0e1"), "arm",
    bytes.fromhex("f8402de90060a0e12c00a0e3960005e0"), "arm",
    ((19, 1, 0x09), (22, 14, 0x70)),
    ((0x20, 0, 0, 0x10), (0, 0x40, 0, 0x10), (0x20, 0, 0x40, 0), (0, 0x10, 0x20, 0)),
    ((15, 69), (15, 70), (86, 3)),
    # Pokemon actif (releve Noire FR, instantane black_attaques) : [[[0x021461E4]+0x214]+0xCC] ; overlays du combat
    # 10, 11, 93-96 (+196-198 sac / equipe) ; ov96 finit a 0x0218A760, ov93 commence a 0x021B6080
    (-0x754, 0x214, 0x10, 8, 0x104, 14), 96, (10, 11, 93, 94, 95, 96, 196, 197, 198), (202, 203, 204, 23, 24),
    (20, 29))
# Noire 2 / Blanche 2 : meme GFL compile en Thumb. Lecture des touches 0x0203DCAE (Noire 2 FR), site = `lsl r0,r0,#16 ;
# ldr r1,[r4,#0xC]` remplace par un blx ; defilement BG : push {r3-r7,lr} ; ldr r7,=g ; ... mov r5,#0x2C ; mul.
# Fenetre, curseur et navigation : PROVISOIRES (ceux de Noire), a confirmer au combat.
B2W2 = Variant(
    "Black 2/White 2",
    bytes.fromhex("0a8801880a43010b5140000b084000040" "10c402220200a40084052004010d243c04311400840" "0004e168000c"),
    38, bytes.fromhex("0004e168"), "thumb",
    bytes.fromhex("041c38682c25261c6e43"), "thumb",
    ((19, 1, 0x09), (22, 14, 0x70)),
    ((0x20, 0, 0, 0x10), (0, 0x40, 0, 0x10), (0x20, 0, 0x40, 0), (0, 0x10, 0x20, 0)),
    ((17, 70), (19, 69), (19, 70), (106, 3)),
    # Pokemon actif (releve N2 FR, instantane black2_attaques) : [[[0x02141130]+0x350]+0xCC] = BPP, attaques
    # a +0x104, 14 o chacune (u16 id, u8 PP, u8 PP max...) ; ov170 finit a 0x02181F20, ov167 commence a 0x021998E0
    (-0x770, 0x350, 0x10, 8, 0x104, 14), 170, (12, 27, 167, 168, 169, 170, 285, 286), (402, 403, 401, 23, 24),
    (35, 79))
VARIANTS = {"Black/White": BW, "Black 2/White 2": B2W2}
KEY_R, KEY_L, KEY_Y = 0x100, 0x200, 0x800
KEY_DETAILS = KEY_L                        # L maintenue (languette « L Info ») -> details ; L est retiree au jeu
                                           # tant que la barre est affichee (L=A des options n'agit pas) ; L+R = echange
PANEL_TILE0 = 384                          # tuiles du panneau de details : 0x0601B000


@dataclasses.dataclass(frozen=True)
class WideD:
    key_site: int                          # decalage dans l'ARM9 du site remplace par le bl / blx
    bg_ptr: int                            # pointeur global de la structure du moteur BG
    variant: Variant = BW
    details: int = 0                       # Etat 2 : adresse du bloc details.py (fin de l'overlay hote), 0 sinon
    scratch: int = 0                       # Etat 2 : tampon du panneau (bss de l'overlay hote)
    actor_global: int = 0                  # Etat 2 : adresse de la variable du module de combat (pointeur + moves[0])
    lang: str = "fr"                       # langue des libelles du menu (labels.lang_of du code du jeu)
    style: str = "osc"                     # "noire" : DA de Noire (noire_da.py, BW et B2W2) ; "osc" : barres OSC


def data(lang: str = "fr", style: str = "osc"):
    """(tuiles, cases, palettes, selection) du menu D, libelles dans la langue `lang` (labels.py) ; style "noire" :
    menu de noire_da.py (palettes 11-15, une par plaque)."""
    from . import labels
    if style == "noire":
        from . import noire_da
        return noire_da.menu(lang)[:4]
    d = labels.bar(lang)
    tiles = bytes(32) + bytes.fromhex(d["tiles"])                 # tuile 0 : transparente
    cells = []
    for slot, e in enumerate(d["map"]):
        if e is None:                                              # zone de texte du jeu
            continue
        n = (e & 0x3FF) - d["tile_base"] + 1
        pal = PAL_TOP if e >> 12 == d["pal_top"] else PAL_BOTTOM
        cells.append((d["row0"] + slot // d["cols"], d["col0"] + slot % d["cols"], pal << 12 | (e & 0xC00) | n))
    palettes = d["palettes"][0] + d["palettes"][1]
    return tiles, cells, palettes, d["select"]


def panel(style: str = "osc") -> int:
    """Teinte (BGR555) du panneau de message, donnee au fond de la boite du jeu."""
    if style == "noire":
        from . import noire_da
        return noire_da.PLATE
    return json.loads(DATA.read_text(encoding="utf-8"))["panel"]


def _bg_ptr(arm9: bytes, base: int, v: Variant):
    if arm9.count(v.bg_signature) != 1:
        return None
    at = arm9.find(v.bg_signature)
    if v.bg_kind == "arm":
        at += len(v.bg_signature)
        word = struct.unpack_from("<I", arm9, at)[0]
        if word & 0xFFFFF000 != 0xE59F7000:
            return None
        lit = at + 8 + (word & 0xFFF)
    else:                                                          # push {r3-r7,lr} ; ldr r7,=g juste avant
        push, ldr = struct.unpack_from("<HH", arm9, at - 4)
        if push != 0xB5F8 or ldr & 0xFF00 != 0x4F00:
            return None
        lit = ((at - 2 + 4) & ~3) + (ldr & 0xFF) * 4
    ptr = struct.unpack_from("<I", arm9, lit)[0] if lit + 4 <= len(arm9) else 0
    return ptr if base <= ptr < 0x02400000 and ptr % 4 == 0 else None


def prepare(arm9: bytes, base: int, family: str = "Black/White"):
    """WideD pour cet ARM9, ou None (famille sans variante, signatures absentes ou ambigues)."""
    v = VARIANTS.get(family)
    if v is None or arm9.count(v.key_signature) != 1:
        return None
    site = arm9.find(v.key_signature) + v.key_site
    if arm9[site:site + 4] != v.key_word:
        return None
    ptr = _bg_ptr(arm9, base, v)
    return WideD(site, ptr, v, style="noire") if ptr else None          # Noire / Blanche et Noire 2 / Blanche 2


def hook_word(spec: WideD, at: int, hook: int) -> bytes:
    """Les 4 octets a ecrire au site : bl (ARM) ou blx (Thumb -> ARM)."""
    if spec.variant.key_kind == "arm":
        return struct.pack("<I", bl(at, hook))
    off = hook - ((at + 4) & ~3)
    if off % 4 or not -(1 << 22) <= off < (1 << 22):
        raise ValueError("blx hors de portee")
    return struct.pack("<HH", 0xF000 | ((off >> 12) & 0x7FF), 0xE800 | ((off >> 1) & 0x7FF))


def _words16(values):
    values = list(values) + [0] * (len(values) % 2)
    return ", ".join(hex(values[k] | values[k + 1] << 16) for k in range(0, len(values), 2))


# ------------------------------------------------------------------------------------------------ programme
def source(irq_addr: int, auto, spec: WideD) -> str:
    tiles, cells, palettes, select = data(spec.lang, spec.style)
    pal_words, n_sel = len(palettes) // 2, len(select[0])
    ids = auto.ids
    id_tests = f"cmp r0, #{ids[0]}\n" + "".join(f"        cmpne r0, #{i}\n" for i in ids[1:])
    remap = ", ".join(hex(a | b << 8 | c << 16 | d << 24) for a, b, c, d in spec.variant.remap)
    (gr0, gc0, gt0), (gr1, gc1, gt1) = spec.variant.guard
    zone = [(r * 32 + c) * 2 for r, c, _ in cells]
    entries = [e for _, _, e in cells]
    sel_words = [off | col << 16 for pairs in select for off, col in pairs]
    bld = (EVB << 8 | EVA) << 16 | 0x3946
    bg2cnt = MAP_BLOCK << 8 | CHAR_BLOCK << 2
    pal_base = 0x05000000 + PAL_TOP * 32
    map_base = 0x06000000 + MAP_BLOCK * 0x800
    return f"""
entry:
        push {{r4-r11, lr}}
{_dbg_store(32, 0x1000)}
        mov ip, #0x04000000
        ldr r0, [ip, #0x214]
        tst r0, #4
        beq no_vcount
        ldr r1, =MSTATE
        ldr r1, [r1, #4]
        cmp r1, #0
        blne write_palettes
no_vcount:
        bl ab_palettes_early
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
        mov r5, #0
        mov r8, #0
        ldr r3, ={auto.ptr:#x}
        ldr r3, [r3]
        cmp r3, #0
        beq phase_done
        ldr r3, [r3, #{auto.ptr_off}]
        cmp r3, #0
        beq phase_done
        mov r4, #{auto.entries}
scan:
        ldr r6, [r3, #4]
        ldr r0, [r3], #8
        cmp r6, #0
        beq scan_next
        {id_tests}
        beq found
scan_next:
        subs r4, r4, #1
        bne scan
{_field_check(spec, auto)}
        b phase_done
found:
        add r6, ip, #0x1000
        ldr r6, [r6]
        tst r6, #0x100
        beq phase_done
        mov r5, #1
        tst r6, #0x800
        bne phase_done
        ldr r3, ={spec.bg_ptr:#x}
        ldr r3, [r3]
        cmp r3, #0
        beq phase_done
        ldr r3, [r3, #{4 * 0x2C + 0x14}]
        ldr r0, =0x1FF
        and r3, r3, r0
        cmp r3, #0x100
        bne not_moves
        bl ab_probe
        ldr r1, =ABSTATE
        str r0, [r1, #12]
        cmp r0, #0
        blne ab_has_badge
        cmp r0, #0
        moveq r8, #1
        movne r5, #4
        b phase_done
not_moves:
        cmp r3, #0
        movne r5, #0
        bne phase_done
        bl window
        cmp r0, #0
        movne r5, #3
phase_done:
        ldr r1, =STATE
        ldr r2, [r1, #4]
        mov r7, #0
        mov r9, #0
        cmp r5, #4
        bne not_ab
        cmp r2, #0
        moveq r9, #1
        b swap_logic
not_ab:
        cmp r5, #3
        bne not_menu
        cmp r2, #0
        moveq r7, #1
        b swap_logic
not_menu:
        cmp r5, #1
        eoreq r2, r2, #1
swap_logic:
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
        cmp r8, #0
        moveq r0, #0
        bleq unwrap_step
        cmp r7, #0
        moveq r0, #0
        bleq menu_step
        cmp r9, #0
        moveq r0, #0
        bleq ab_step
        cmp r7, #0
        movne r0, #1
        blne menu_step
        cmp r9, #0
        movne r0, #1
        blne ab_step
        cmp r8, #0
        movne r0, #1
        blne unwrap_step
leave:
        pop {{r4-r11, lr}}
        push {{lr}}
        b {irq_addr + 4:#x}

@ r0 = id d'overlay -> r0 = 1 s'il est charge (table GFL), 0 sinon ; detruit r1-r3
ov_present:
        ldr r1, ={auto.ptr:#x}
        ldr r1, [r1]
        cmp r1, #0
        beq ovp_no
        ldr r1, [r1, #{auto.ptr_off}]
        cmp r1, #0
        beq ovp_no
        mov r2, #{auto.entries}
ovp_loop:
        ldr r3, [r1, #4]
        cmp r3, #0
        beq ovp_next
        ldr r3, [r1]
        cmp r3, r0
        moveq r0, #1
        bxeq lr
ovp_next:
        add r1, r1, #8
        subs r2, r2, #1
        bne ovp_loop
ovp_no:
        mov r0, #0
        bx lr

@ r0 <- carte de BG1 du haut si la fenetre de texte est celle attendue, 0 sinon ; detruit r1-r3, ip
window:
        mov ip, #0x04000000
        ldr r2, [ip]
        ldrh r3, [ip, #0xA]
        and r0, r3, #0x1F00
        mov r0, r0, lsl #3
        mov r1, r2, lsr #27
        and r1, r1, #7
        add r0, r0, r1, lsl #16
        add r0, r0, #0x06000000
        ldr r2, ={(gr0 * 32 + gc0) * 2}
        ldrh r2, [r0, r2]
        ldr r3, =0x3FF
        and r2, r2, r3
        cmp r2, #{gt0}
        movne r0, #0
        bxne lr
        ldr r2, ={(gr1 * 32 + gc1) * 2}
        ldrh r2, [r0, r2]
        and r2, r2, r3
        cmp r2, #{gt1}
        movne r0, #0
        bx lr

@ r0 <- commande courante (0 ATTAQUE, 1 SAC, 2 POKEMON, 3 FUITE), lue sur le curseur du bas ; detruit r1, r2
selection:
        ldr r1, =0x07000420
        ldrh r0, [r1]
        and r0, r0, #0xFF
        cmp r0, #100
        movlt r0, #0
        bxlt lr
        ldrh r0, [r1, #10]
        ldr r2, =0x1FF
        and r0, r0, r2
        cmp r0, #100
        movlt r0, #1
        bxlt lr
        cmp r0, #200
        movlt r0, #3
        movge r0, #2
        bx lr

@ boite du jeu dans la zone : r6 = 0 sauver puis masquer, 1 masquer, 2 rendre ; detruit r0-r5, ip
bg1_zone:
        push {{lr}}
        bl window
        cmp r0, #0
        beq bz_done
        ldr r1, =ZONE
        ldr r2, =BG1SAVE
        mov r3, #{len(zone)}
bz_loop:
        ldrh r4, [r1], #2
        cmp r6, #0
        ldreqh r5, [r0, r4]
        streqh r5, [r2]
        cmp r6, #2
        ldreqh r5, [r2]
        movne r5, #0
        strh r5, [r0, r4]
        add r2, r2, #2
        subs r3, r3, #1
        bne bz_loop
bz_done:
        pop {{lr}}
        bx lr

@ r2 mots de [r0] vers [r1] ; detruit r0-r3
copy_words:
        ldr r3, [r0], #4
        str r3, [r1], #4
        subs r2, r2, #1
        bne copy_words
        bx lr

@ r0 = page de commandes voulue
menu_step:
        push {{lr}}
        ldr r1, =MSTATE
        ldr r2, [r1]
        cmp r0, #0
        bne ms_want
        mov r0, #0
        str r0, [r1, #4]
        cmp r2, #0
        beq ms_done
        str r0, [r1]
        mov ip, #0x04000000
        ldr r3, [r1, #8]
        strh r3, [ip, #0xC]
        ldr r3, [r1, #12]
        str r3, [ip, #0x50]
        ldr r3, [r1, #16]
        strh r3, [ip, #4]
        add r2, ip, #0x200
        ldr r0, [r2, #0x10]
        bic r0, r0, #4
        ldr r3, [r1, #20]
        and r3, r3, #4
        orr r0, r0, r3
        str r0, [r2, #0x10]
        ldr r3, ={spec.bg_ptr:#x}
        ldr r3, [r3]
        cmp r3, #0
        beq ms_pal
        ldr r2, [r3, #{2 * 0x2C + 0x14}]
        ldr r3, [r3, #{2 * 0x2C + 0x18}]
        ldr r0, =0x1FF
        and r2, r2, r0
        and r3, r3, r0
        orr r2, r2, r3, lsl #16
        str r2, [ip, #0x18]
ms_pal:
        ldr r0, =PALSAVE
        ldr r1, ={pal_base:#x}
        mov r2, #{pal_words}
        bl copy_words
        ldr r1, =MSTATE
        ldr r0, [r1, #24]
        ldr r1, ={BOX_FILL:#x}
        strh r0, [r1]
        mov r6, #2
        bl bg1_zone
        b ms_done
ms_want:
        cmp r2, #0
        bne ms_show
        mov r0, #1
        str r0, [r1]
        mov ip, #0x04000000
        ldrh r3, [ip, #0xC]
        str r3, [r1, #8]
        ldr r3, [ip, #0x50]
        str r3, [r1, #12]
        ldrh r3, [ip, #4]
        str r3, [r1, #16]
        add r3, ip, #0x200
        ldr r3, [r3, #0x10]
        str r3, [r1, #20]
        ldr r0, ={pal_base:#x}
        ldr r1, =PALSAVE
        mov r2, #{pal_words}
        bl copy_words
        ldr r0, ={BOX_FILL:#x}
        ldrh r0, [r0]
        ldr r1, =MSTATE
        str r0, [r1, #24]
        ldr r0, =TILES
        ldr r1, ={TILES_ADDR:#x}
        ldr r2, ={len(tiles) // 4}
        bl copy_words
        ldr r1, ={map_base:#x}
        mov r0, #0
        mov r2, #512
ms_clear:
        str r0, [r1], #4
        subs r2, r2, #1
        bne ms_clear
        ldr r1, ={map_base:#x}
        ldr r2, =ZONE
        ldr r3, =ENTRIES
        mov r4, #{len(zone)}
ms_map:
        ldrh r0, [r2], #2
        ldrh r5, [r3], #2
        strh r5, [r1, r0]
        subs r4, r4, #1
        bne ms_map
        mov r6, #0
        bl bg1_zone
ms_show:
        mov r6, #1
        bl bg1_zone
        bl write_palettes
        mov ip, #0x04000000
        ldrh r0, [ip, #4]
        and r0, r0, #0x18
        orr r0, r0, #{VCOUNT_LINE << 8:#x}
        orr r0, r0, #0x20
        strh r0, [ip, #4]
        add r1, ip, #0x200
        ldr r0, [r1, #0x10]
        orr r0, r0, #4
        str r0, [r1, #0x10]
        ldr r0, ={bg2cnt:#x}
        strh r0, [ip, #0xC]
        mov r0, #0
        str r0, [ip, #0x18]
        ldr r0, ={bld:#x}
        str r0, [ip, #0x50]
        ldr r0, [ip]
        orr r0, r0, #0x400
        str r0, [ip]
        ldr r1, =MSTATE
        mov r0, #1
        str r0, [r1, #4]
ms_done:
        pop {{lr}}
        bx lr

@ palettes 11-12 du menu + couleurs de la commande choisie + fond de la boite du jeu ; detruit r0-r4
write_palettes:
        push {{lr}}
        ldr r0, =PALDATA
        ldr r1, ={pal_base:#x}
        mov r2, #{pal_words}
        bl copy_words
        ldr r0, ={BOX_FILL:#x}
        ldr r1, ={panel(spec.style):#x}
        strh r1, [r0]
        bl selection
        ldr r1, =SELDATA
        mov r2, #{4 * n_sel}
        mla r1, r0, r2, r1
        ldr r2, ={pal_base:#x}
        mov r3, #{n_sel}
wp_sel:
        ldr r0, [r1], #4
        mov r4, r0, lsr #16
        mov r0, r0, lsl #16
        mov r0, r0, lsr #16
        strh r4, [r2, r0]
        subs r3, r3, #1
        bne wp_sel
        pop {{lr}}
        bx lr

@ invite sur une ligne quand la barre est cachee (page des attaques) : r0 = 1 la remettre sur une ligne, 0 la
@ rendre sur deux. La 2e ligne (rangees 21-22, colonnes 1..M) passe a la suite de la 1re (rangees 19-20, des la
@ colonne L+1) par la carte de BG1 seulement ; rendue des que le texte change (somme des tuiles), que la carte n'est
@ plus la notre ou que la page change. Garde r4-r11.
unwrap_step:
        push {{r4-r11, lr}}
        mov r10, r0
        ldr r11, =UNWRAP
        ldr r1, [r11]
        orrs r1, r1, r10
        beq uw_out
        bl window
        movs r9, r0
        beq uw_drop
        mov ip, #0x04000000
        ldr r0, [ip]
        mov r0, r0, lsr #24
        and r0, r0, #7
        mov r8, r0, lsl #16
        ldrh r1, [ip, #0xA]
        and r1, r1, #0x3C
        add r8, r8, r1, lsl #12
        add r8, r8, #0x06000000
        ldr r0, [r11]
        cmp r0, #0
        beq uw_try
        ldr r1, [r11, #8]
        ldrh r2, [r9, r1]
        ldr r3, [r11, #4]
        cmp r2, r3
        bne uw_drop
        cmp r10, #0
        beq uw_restore
        bl uw_sum
        ldr r1, [r11, #12]
        cmp r0, r1
        beq uw_out
uw_restore:
        ldr r0, =UWSAVE
        add r1, r9, #{19 * 64}
        mov r2, #64
        bl copy_words
uw_drop:
        mov r0, #0
        str r0, [r11]
        b uw_out
uw_try:
        cmp r10, #0
        beq uw_out
        ldr r0, ={(22 * 32 + 30) * 2}
        ldrh r6, [r9, r0]
        mov r0, r6, lsl #22
        add r0, r8, r0, lsr #17
        ldr r7, [r0]
        bl is_blank
        cmp r0, #0
        bne uw_out
        mov r4, #{21 * 64}
        bl last_col
        movs r10, r0
        beq uw_out
        cmp r10, #13
        bgt uw_out
        mov r4, #{19 * 64}
        bl last_col
        cmp r0, #0
        beq uw_out
        add r4, r0, #1
        add r0, r4, r10
        cmp r0, #31
        bgt uw_out
        add r0, r9, #{19 * 64}
        ldr r1, =UWSAVE
        mov r2, #64
        bl copy_words
        mov r5, #1
uw_move:
        add r0, r5, #{21 * 32}
        mov r0, r0, lsl #1
        ldrh r1, [r9, r0]
        strh r6, [r9, r0]
        add r0, r0, #64
        ldrh r2, [r9, r0]
        strh r6, [r9, r0]
        add r0, r4, r5
        sub r0, r0, #1
        add r0, r0, #{19 * 32}
        mov r0, r0, lsl #1
        strh r1, [r9, r0]
        add r0, r0, #64
        strh r2, [r9, r0]
        add r5, r5, #1
        cmp r5, r10
        ble uw_move
        add r0, r4, #{19 * 32}
        mov r0, r0, lsl #1
        str r0, [r11, #8]
        ldrh r0, [r9, r0]
        str r0, [r11, #4]
        bl uw_sum
        str r0, [r11, #12]
        mov r0, #1
        str r0, [r11]
uw_out:
        pop {{r4-r11, lr}}
        bx lr

@ r0 = adresse d'une tuile -> r0 = 0 si ses 8 mots valent r7 (vierge), 1 sinon ; detruit r1, r2
is_blank:
        mov r2, #8
ib_loop:
        ldr r1, [r0], #4
        cmp r1, r7
        movne r0, #1
        bxne lr
        subs r2, r2, #1
        bne ib_loop
        mov r0, #0
        bx lr

@ r4 = decalage de la rangee (octets), r8 = tuiles, r9 = carte -> r0 = derniere colonne (1-30) non vierge sur
@ cette rangee ou la suivante, 0 sinon ; detruit r1-r3, r5
last_col:
        push {{lr}}
        mov r5, #30
lc_loop:
        add r3, r4, r5, lsl #1
        ldrh r0, [r9, r3]
        mov r0, r0, lsl #22
        add r0, r8, r0, lsr #17
        bl is_blank
        cmp r0, #0
        bne lc_found
        add r3, r4, r5, lsl #1
        add r3, r3, #64
        ldrh r0, [r9, r3]
        mov r0, r0, lsl #22
        add r0, r8, r0, lsr #17
        bl is_blank
        cmp r0, #0
        bne lc_found
        subs r5, r5, #1
        bne lc_loop
lc_found:
        mov r0, r5
        pop {{lr}}
        bx lr

@ r0 = somme des mots des tuiles de la fenetre (entrees sauvees, rangees 19-22) ; r8 = tuiles ; detruit r1-r5
uw_sum:
        ldr r1, =UWSAVE
        mov r0, #0
        mov r4, #128
us_entry:
        ldrh r2, [r1], #2
        mov r2, r2, lsl #22
        add r2, r8, r2, lsr #17
        mov r5, #8
us_word:
        ldr r3, [r2], #4
        add r0, r0, r3
        subs r5, r5, #1
        bne us_word
        subs r4, r4, #1
        bne us_entry
        bx lr

@ remappage de la croix en page de commandes : r1 = touches (entree / sortie) ; garde r2-r12 sauf r0 ;
@ les touches sont gardees pour le programme (L = details) et L est retiree au jeu pendant la barre des attaques
remap_core:
        push {{r2, r3, lr}}
        ldr r2, =KEYS
        str r1, [r2]
        ldr r2, =ABSTATE
        ldr r2, [r2]
        cmp r2, #0
        bicne r1, r1, #{KEY_DETAILS:#x}
        ldr r2, =MSTATE
        ldr r2, [r2, #4]
        cmp r2, #0
        beq rc_done
        mov r3, r1
        bl selection
        and r2, r3, #0xF0
        bic r1, r3, #0xF0
        ldr r3, =REMAPTAB
        add r3, r3, r0, lsl #2
        tst r2, #0x10
        ldrneb r0, [r3]
        orrne r1, r1, r0
        tst r2, #0x20
        ldrneb r0, [r3, #1]
        orrne r1, r1, r0
        tst r2, #0x40
        ldrneb r0, [r3, #2]
        orrne r1, r1, r0
        tst r2, #0x80
        ldrneb r0, [r3, #3]
        orrne r1, r1, r0
rc_done:
        pop {{r2, r3, lr}}
        bx lr

@ accroche ARM (Noire) : remplace `movs r1, r0, lsr #16` ; r0 = touches << 16 -> r1 = touches remappees,
@ drapeaux comme movs ; garde r0, r2, r3
key_hook:
        push {{r0, lr}}
        mov r1, r0, lsr #16
        bl remap_core
        movs r1, r1
        pop {{r0, lr}}
        bx lr

@ accroche Thumb (Noire 2, appel par blx) : remplace `lsl r0, r0, #16 ; ldr r1, [r4, #0xC]` ; r0 = touches ->
@ r0 = touches remappees << 16, r1 = [r4 + 0xC] ; garde r2, r3 ; retour en Thumb par bx lr
key_hook_thumb:
        push {{lr}}
        mov r1, r0, lsl #16
        mov r1, r1, lsr #16
        bl remap_core
        mov r0, r1, lsl #16
        ldr r1, [r4, #0xC]
        pop {{lr}}
        bx lr
{_ab_code(spec)}
        .pool
STATE:  .word 0x300, 0, 1, 0
MSTATE: .word 0, 0, 0, 0, 0, 0, 0
UNWRAP: .word 0, 0, 0, 0
UWSAVE: .space 256
REMAPTAB: .word {remap}
PALDATA: .word {_words16(palettes)}
SELDATA: .word {", ".join(hex(w) for w in sel_words)}
PALSAVE: .space {4 * pal_words}
ZONE:   .word {_words16(zone)}
ENTRIES: .word {_words16(entries)}
BG1SAVE: .space {2 * len(zone) + 2 * (len(zone) % 2)}
{_ab_data(spec)}
TILES:
"""


# ------------------------------------------------------------------------------------- barre des attaques (C13)
AB_TILE0 = 128                             # tuiles de la barre des attaques : 0x06019000 (apres celles du menu D)
AB_TILES_ADDR = TILES_ADDR + AB_TILE0 * 32
DEBUG = __import__('os').environ.get('OSC_WIDE_D_DEBUG') == '1'   # labo : compteurs lus dans l'ITCM


FIELD_FRAMES = 6                           # images stables avant l'echange (pas d'eclair aux changements de carte)


def _field_check(spec, auto) -> str:
    """Hors combat : terrain charge sans le C-Gear (menu X, ecran de sauvegarde de Noire / Noire 2, dessines sur
    l'ecran du bas) pendant FIELD_FRAMES images -> r5 = 1 (echange, XOR L+R) ; garde ip."""
    if not spec.variant.field:
        return ""
    fid, cid = spec.variant.field
    return f"""        mov r0, #{fid}
        bl ov_present
        cmp r0, #0
        beq fc_reset
        mov r0, #{cid}
        bl ov_present
        cmp r0, #0
        bne fc_reset
        ldr r1, =FSTATE
        ldr r0, [r1]
        ldr r2, [ip, #0x214]
        tst r2, #1
        addne r0, r0, #1
        cmp r0, #{FIELD_FRAMES}
        movhs r0, #{FIELD_FRAMES}
        str r0, [r1]
        movhs r5, #1
        b phase_done
fc_reset:
        ldr r1, =FSTATE
        mov r0, #0
        str r0, [r1]"""


def _dbg_store(off: int, src: str) -> str:
    """Labo : DBG + off <- registre d'E/S `src` (decalage depuis 0x04000000, 16 bits) ; detruit r0, r1."""
    if not DEBUG:
        return ""
    base, rest = (0x04000000 + (src & ~0xFF), src & 0xFF)
    return "\n".join((f"        ldr r0, ={base:#x}", f"        ldrh r1, [r0, #{rest}]", "        ldr r0, =DBG",
                      f"        str r1, [r0, #{off}]"))


def _dbg(off: int) -> str:
    """Labo (OSC_WIDE_D_DEBUG=1) : compteur DBG + off incremente ; detruit r0, r1."""
    if not DEBUG:
        return ""
    return "\n".join(("        ldr r0, =DBG", f"        ldr r1, [r0, #{off}]", "        add r1, r1, #1",
                      f"        str r1, [r0, #{off}]"))


AB_EARLY = 44                              # au-dela : le panneau (y 44) serait faux sur cette image
AB_VCOUNT = 40                             # avant le panneau de details (y 51) et la languette (y 132)


def _bar_style(spec: WideD):
    """Module du dessin de la barre des attaques : noire_da (Noire / Blanche) ou attack_bar."""
    from . import attack_bar, noire_da
    return noire_da if spec.style == "noire" else attack_bar


def _ab_data(spec: WideD) -> str:
    from . import attack_bar as ab
    st = _bar_style(spec)
    uniq, slots = st.art()
    blits = [v for b in st.blits() for v in b]
    base = [0] * 16
    for i, c in {**st.COLOURS, **ab.CAT_COLOURS}.items():
        base[i] = c
    raw = b"".join(uniq)
    return f"""ABSTATE: .word 0, 0, 0, 0, 1, 0, 0{", 1" if st is not ab else ""}
ABSAVE: .word 0, 0, 0, 0, 0
BADGE_T: .word 0, 0, 0, 0, 0, 0, 0, 0
TYPES:  .word 0, 0, 0, 0
COUNTS: .space 64
ABPAL:  .space 192
MTYPES: .word 0xFFFFFFFF
TYPECOL: .word {_words16(ab.TYPE_COLOURS)}
BASEPAL: .word {_words16(base)}
ABBLITS: .word {_words16(blits)}
ABSLOT: .word {_words16(slots)}
ABUNIQ: .word {", ".join(hex(w) for w in struct.unpack(f"<{len(raw) // 4}I", raw))}
SCRATCH: .space {ab.SLOTS * 32}
KEYS:   .word 0
FSTATE: .word 0
DBG:    .word 0x4742444F, 0, 0, 0, 0, 0, 0, 0, 0
DSTATE: .word 0, 0, 0, 0, 0, 0
NUMBUF: .word 0
{_det_data() if spec.details else ""}"""


def _ab_pills_osc(ab, c) -> str:
    """Barres OSC (attack_bar) : palettes des pastilles, vive et contour blanc si choisie, attenuee sinon."""
    return f"""        sub r7, r5, #1
        ldr r0, [r9, r7, lsl #2]
        mov r8, r0
        ldr r1, =ABSTATE
        ldr r1, [r1, #20]
        cmp r1, r7
        bne abc_unsel
        ldr r1, ={ab.WHITE:#x}
        strh r1, [r6, #{2 * ab.I_OUTLINE}]
        strh r0, [r6, #{2 * ab.I_SHADE}]
        mov r2, #31
        bl mix
        strh r0, [r6, #{2 * ab.I_FILL}]
        mov r0, r8
        ldr r1, ={ab.WHITE:#x}
        mov r2, #128
        bl mix
        strh r0, [r6, #{2 * ab.I_HI}]
        ldr r0, ={ab.CURSOR:#x}
        strh r0, [r6, #{2 * ab.I_CUR}]
        ldr r0, ={c[ab.I_DARK]:#x}
        strh r0, [r6, #{2 * ab.I_CUROUT}]
        b abc_pnext
abc_unsel:
        ldr r1, ={ab.DIM:#x}
        mov r2, #{ab.UNSEL_DIM}
        bl mix
        strh r0, [r6, #{2 * ab.I_FILL}]
        mov r11, r0
        mov r0, r8
        mov r1, #0
        mov r2, #166
        bl mix
        strh r0, [r6, #{2 * ab.I_OUTLINE}]
        mov r0, r11
        mov r1, #0
        mov r2, #64
        bl mix
        strh r0, [r6, #{2 * ab.I_SHADE}]
        mov r0, r11
        ldr r1, ={ab.WHITE:#x}
        mov r2, #46
        bl mix
        strh r0, [r6, #{2 * ab.I_HI}]
        ldr r0, ={c[ab.I_FRAME]:#x}
        strh r0, [r6, #{2 * ab.I_CUR}]
        strh r0, [r6, #{2 * ab.I_CUROUT}]
"""


def _ab_plates(st) -> str:
    """Noire : palettes des plaques (r5 = 1-4, r6 = palette, r9 = TYPES) : la choisie allumee a sa couleur avec ses
    crochets roses, les autres sombres cerclees de leur couleur, crochets = fond (noire_da.plate_colours)."""
    def mix(idx, other, t):
        return f"""        mov r0, r8
        {"mov r1, #0" if other == 0 else f"ldr r1, ={other:#x}"}
        mov r2, #{t}
        bl mix
        strh r0, [r6, #{2 * idx}]
"""
    return f"""        sub r7, r5, #1
        ldr r8, [r9, r7, lsl #2]
        ldr r1, =ABSTATE
        ldr r1, [r1, #20]
        cmp r1, r7
        bne abc_unsel
{mix(st.I_RIM_HI, st.WHITE, st.SEL_RIM_HI)}{mix(st.I_RIM_LO, st.WHITE, st.SEL_RIM_LO)}{mix(st.I_FILL_HI, 0, st.SEL_FILL_HI)}{mix(st.I_MESH, 0, st.SEL_MESH)}{mix(st.I_FILL_LO, 0, st.SEL_FILL_LO)}        ldr r0, ={st.PINK:#x}
        strh r0, [r6, #{2 * st.I_MARK}]
        b abc_pnext
abc_unsel:
{mix(st.I_RIM_HI, st.WHITE, st.UNSEL_RIM_HI)}        strh r8, [r6, #{2 * st.I_RIM_LO}]
        ldr r0, ={st.PLATE:#x}
        strh r0, [r6, #{2 * st.I_FILL_HI}]
        strh r0, [r6, #{2 * st.I_FILL_LO}]
        ldr r0, ={st.PLATE_MESH:#x}
        strh r0, [r6, #{2 * st.I_MESH}]
        ldr r0, ={st.BG:#x}
        strh r0, [r6, #{2 * st.I_MARK}]
"""


def _ab_free2(st) -> str:
    """Noire : 2e index libre du badge (apres r2 = le 1er) -> ABSTATE + 28, couleur du bord de l'onglet ; r0 =
    ABSTATE, r10 = ABPAL ; garde r2 ; detruit r1, r3, ip (noire_da.free_indices, meme ordre d'ecriture)."""
    return f"""        mov r3, r2
        cmp r7, #0
        beq abf2_set
        ldr r1, =COUNTS
abf2_l:
        add r3, r3, #1
        cmp r3, #16
        movge r3, r2
        bge abf2_set
        ldr ip, [r1, r3, lsl #2]
        cmp ip, #0
        bne abf2_l
abf2_set:
        str r3, [r0, #28]
        ldr ip, ={st.SILVER:#x}
        mov r3, r3, lsl #1
        strh ip, [r10, r3]
"""


def _ab_badge_row0(st) -> str:
    """Noire : rangee 0 du badge (octets 0-3 des tuiles 0-3) : index 0 -> 2e index libre (bord de l'onglet) ;
    r6 = octet, r7 = valeur lue, r8 = octet ecrit, r2 = 1er index libre ; detruit r3."""
    return """        cmp r6, #128
        bhs abg_r0done
        and r3, r6, #31
        cmp r3, #4
        bhs abg_r0done
        ldr r3, =ABSTATE
        ldr r3, [r3, #28]
        and r8, r7, #15
        cmp r8, #0
        moveq r8, r3
        mov r7, r7, lsr #4
        cmp r7, #0
        moveq r7, r3
        orr r8, r8, r7, lsl #4
abg_r0done:
"""


def _ab_code(spec: WideD) -> str:
    """Barre des attaques : page des attaques du bas (BG0 du bas defile de 256) sans echange ; la fenetre
    bitmap de BG2 du bas (noms, PP), les badges (sprites 32 x 16) et le curseur (sprite 4) sont recopies et
    recolores sur BG2 du haut, rangees 16-23 (attack_bar.py)."""
    from . import attack_bar as ab
    st = _bar_style(spec)
    bld = (EVB << 8 | EVA) << 16 | 0x3946
    bg2cnt = MAP_BLOCK << 8 | CHAR_BLOCK << 2
    map_base = 0x06000000 + MAP_BLOCK * 0x800
    badge0 = st.badge_slots()[0] * 32
    box_row0 = min(st.box_slots()) // 32
    box_col0 = min(st.box_slots()) % 32
    box_rows = len({s // 32 for s in st.box_slots()})
    box_cols = len({s % 32 for s in st.box_slots()})
    c = st.COLOURS
    return f"""
        .pool

@ r0 <- fenetre bitmap du bas (32 x 12 tuiles a la suite, rangees 4-15 de BG2 du bas, 16 couleurs) ou 0 ;
@ detruit r1-r3, ip
ab_probe:
        mov ip, #0x04000000
        add ip, ip, #0x1000
        ldr r1, [ip]
        tst r1, #0x400
        beq abp_no
        ldrh r1, [ip, #0xC]
        tst r1, #0x80
        bne abp_no
        and r2, r1, #0x1F00
        mov r2, r2, lsl #3
        add r2, r2, #0x06200000
        add r2, r2, #0x100
        ldr r3, =0x3FF
        ldrh r0, [r2]
        and r0, r0, r3
        ldrh ip, [r2, #62]
        and ip, ip, r3
        sub ip, ip, r0
        cmp ip, #31
        bne abp_no
        add ip, r2, #0x2C0
        ldrh ip, [ip, #0x3E]
        and ip, ip, r3
        sub ip, ip, r0
        add ip, ip, #1
        cmp ip, #0x180
        bne abp_no
        and r1, r1, #0x3C
        mov r1, r1, lsl #12
        add r1, r1, #0x06200000
        add r0, r1, r0, lsl #5
        bx lr
abp_no:
        mov r0, #0
        bx lr

@ r0 = fenetre -> r0 = somme de ses mots ; detruit r1-r3
ab_sum:
        mov r1, r0
        mov r0, #0
        mov r2, #0xC00
as_loop:
        ldr r3, [r1], #4
        add r0, r0, r3
        subs r2, r2, #1
        bne as_loop
        bx lr

@ r0 <- 1 si un badge de type (sprite 32 x 16 du bas, y 40-127) est affiche, 0 sinon ; detruit r1-r3 (la page
@ des cibles des combats doubles a le defilement de la page des attaques mais aucun badge)
ab_has_badge:
        ldr r1, =0x07000400
        mov r3, #32
ahb_loop:
        ldrh r0, [r1]
        and r2, r0, #0x300
        cmp r2, #0x200
        beq ahb_next
        and r2, r0, #0xC000
        cmp r2, #0x4000
        bne ahb_next
        ldrh r2, [r1, #2]
        and r2, r2, #0xC000
        cmp r2, #0x8000
        bne ahb_next
        and r0, r0, #0xFF
        cmp r0, #40
        blt ahb_next
        cmp r0, #128
        movlt r0, #1
        bxlt lr
ahb_next:
        add r1, r1, #8
        subs r3, r3, #1
        bne ahb_loop
        mov r0, #0
        bx lr

@ badges (sprites 32 x 16 du bas) -> BADGE_T (tuiles, 4 emplacements) et BADGE_T + 16 (palettes) ;
@ r0 <- attaque choisie (sprite 4 du bas : x >= 64 colonne droite, y >= 55 rangee du bas) ; detruit r1-r3, ip
ab_scan:
        push {{r4-r7, lr}}
        ldr r4, =BADGE_T
        mov r0, #0
        mov r1, #8
asc_clr:
        str r0, [r4], #4
        subs r1, r1, #1
        bne asc_clr
        sub r4, r4, #32
        mov ip, #0x04000000
        add ip, ip, #0x1000
        ldr r5, [ip]
        mov r5, r5, lsr #20
        and r5, r5, #3
        add r5, r5, #5
        ldr r6, =0x07000400
        mov r7, #32
asc_loop:
        ldrh r0, [r6]
        and r1, r0, #0x300
        cmp r1, #0x200
        beq asc_next
        and r1, r0, #0xC000
        cmp r1, #0x4000
        bne asc_next
        ldrh r1, [r6, #2]
        and r2, r1, #0xC000
        cmp r2, #0x8000
        bne asc_next
        and r0, r0, #0xFF
        cmp r0, #40
        blt asc_next
        cmp r0, #128
        bge asc_next
        ldr r2, =0x1FF
        and r1, r1, r2
        cmp r1, #256
        bge asc_next
        mov r2, #0
        cmp r1, #64
        addge r2, r2, #1
        cmp r0, #80
        addge r2, r2, #2
        ldrh r0, [r6, #4]
        ldr r1, =0x3FF
        and r1, r0, r1
        mov r1, r1, lsl r5
        add r1, r1, #0x06600000
        str r1, [r4, r2, lsl #2]
        mov r0, r0, lsr #12
        ldr r1, =0x05000600
        add r1, r1, r0, lsl #5
        add r2, r2, #4
        str r1, [r4, r2, lsl #2]
asc_next:
        add r6, r6, #8
        subs r7, r7, #1
        bne asc_loop
        ldr r6, =0x07000420
        ldrh r0, [r6]
        and r0, r0, #0xFF
        ldrh r1, [r6, #2]
        ldr r2, =0x1FF
        and r1, r1, r2
        mov r2, #0
        cmp r1, #64
        blt asc_left
        cmp r1, #256
        addlt r2, r2, #1
asc_left:
        cmp r0, #55
        addge r2, r2, #2
        mov r0, r2
        pop {{r4-r7, lr}}
        bx lr

@ r0 = 1 barre voulue, 0 non ; garde r4-r11
ab_step:
        push {{r4-r11, lr}}
        ldr r11, =ABSTATE
        ldr r4, [r11]
        cmp r0, #0
        bne abs_want
        cmp r4, #0
        beq abs_out
        mov r0, #0
        str r0, [r11]
        ldr r1, =DSTATE
        str r0, [r1]
        mov ip, #0x04000000
        ldr r1, =ABSAVE
        ldr r3, [r1]
        strh r3, [ip, #0xC]
        ldr r3, [r1, #4]
        str r3, [ip, #0x50]
        ldr r3, [r1, #8]
        strh r3, [ip, #4]
        add r2, ip, #0x200
        ldr r0, [r2, #0x10]
        bic r0, r0, #4
        ldr r3, [r1, #12]
        and r3, r3, #4
        orr r0, r0, r3
        str r0, [r2, #0x10]
        ldr r0, [ip]
        ldr r3, [r1, #16]
        orr r0, r0, r3
        str r0, [ip]
        ldr r3, ={spec.bg_ptr:#x}
        ldr r3, [r3]
        cmp r3, #0
        beq abs_out
        ldr r2, [r3, #{2 * 0x2C + 0x14}]
        ldr r3, [r3, #{2 * 0x2C + 0x18}]
        ldr r0, =0x1FF
        and r2, r2, r0
        and r3, r3, r0
        orr r2, r2, r3, lsl #16
        str r2, [ip, #0x18]
        b abs_out
abs_want:
        cmp r4, #0
        bne abs_on
        mov ip, #0x04000000
        ldr r1, =ABSAVE
        ldrh r3, [ip, #0xC]
        str r3, [r1]
        ldr r3, [ip, #0x50]
        str r3, [r1, #4]
        ldrh r3, [ip, #4]
        str r3, [r1, #8]
        add r3, ip, #0x200
        ldr r3, [r3, #0x10]
        str r3, [r1, #12]
        ldr r3, [ip]
        and r3, r3, #0x200
        str r3, [r1, #16]
        ldr r1, ={map_base:#x}
        mov r0, #0
        mov r2, #512
abs_clear:
        str r0, [r1], #4
        subs r2, r2, #1
        bne abs_clear
        ldr r1, ={map_base + ab.REGION_ROW0 * 64:#x}
        ldr r2, =ABSLOT
        ldr r3, ={AB_TILE0}
        mov r4, #{ab.SLOTS}
abs_map:
        ldrh r0, [r2], #2
        and r0, r0, #0xF000
        orr r0, r0, r3
        strh r0, [r1], #2
        add r3, r3, #1
        subs r4, r4, #1
        bne abs_map
        mov r0, #1
        str r0, [r11]
        mvn r0, #0
        str r0, [r11, #4]
        str r0, [r11, #8]
abs_on:
{_dbg(16)}
{_dbg_store(24, 4)}
{_dbg_store(28, 0x210)}
        mov r0, #0
        str r0, [r11, #24]
        mov ip, #0x04000000
        ldrh r0, [ip, #4]
        and r0, r0, #0x18
        orr r0, r0, #{AB_VCOUNT << 8:#x}
        orr r0, r0, #0x20
        strh r0, [ip, #4]
        add r1, ip, #0x200
        ldr r0, [r1, #0x10]
        orr r0, r0, #4
        str r0, [r1, #0x10]
        ldr r0, ={bg2cnt:#x}
        strh r0, [ip, #0xC]
        mov r0, #0
        str r0, [ip, #0x18]
        ldr r0, ={bld:#x}
        str r0, [ip, #0x50]
        ldr r0, [ip]
        orr r0, r0, #0x400
        bic r0, r0, #0x200
        str r0, [ip]
        ldr r0, [r11, #12]
        bl ab_sum
        ldr r1, [r11, #4]
        cmp r0, r1
        str r0, [r11, #4]
        movne r10, #1
        moveq r10, #0
        bl ab_scan
        str r0, [r11, #20]
        {"bl ab_movetypes" if spec.details else ""}
        ldr r0, [r11, #20]
        mov r5, r0
        ldr r1, =BADGE_T
        mov r2, #8
abs_sig:
        ldr r3, [r1], #4
        add r5, r3, r5, ror #27
        subs r2, r2, #1
        bne abs_sig
        ldr r1, =MTYPES
        ldr r3, [r1]
        add r5, r3, r5, ror #27
        ldr r1, [r11, #8]
        cmp r5, r1
        str r5, [r11, #8]
        cmpeq r10, #0
        beq abs_det
        bl ab_render
abs_det:
        {"bl det_step" if spec.details else ""}
abs_out:
        pop {{r4-r11, lr}}
        bx lr

@ barre affichee : palettes 10-15 reecrites UNE fois par image, a la premiere interruption (VCount ligne
@ {AB_VCOUNT}, HBlank du jeu, minuteries...) qui arrive avant la ligne {AB_EARLY} ; en combat, le jeu ne fait pas toujours
@ passer son interruption VCount par OS_IrqHandler (mesure : 80 % des images) ; detruit r0-r3, ip
ab_palettes_early:
        ldr r1, =ABSTATE
        ldr r0, [r1]
        cmp r0, #0
        bxeq lr
        ldr r0, [r1, #24]
        cmp r0, #0
        bxne lr
        mov ip, #0x04000000
        ldrh r0, [ip, #6]
        cmp r0, #{AB_EARLY}
        bxhs lr
        mov r0, #1
        str r0, [r1, #24]
        b ab_write_palettes

@ palettes 10-15 de la barre (apres la recopie du jeu en VBlank) ; detruit r0-r3
ab_write_palettes:
        push {{lr}}
{_dbg(4)}
{_dbg_store(20, 6)}
        ldr r0, =ABPAL
        ldr r1, =0x05000140
        mov r2, #48
        bl copy_words
        pop {{lr}}
        bx lr

@ r10 = 1 : tout refaire (art, noms, boite) ; 0 : la boite et les couleurs seulement ; garde r4-r11
ab_render:
        push {{r4-r11, lr}}
{_dbg(8)}
        cmp r10, #0
        beq abr_box
        ldr r4, =SCRATCH
        ldr r5, =ABSLOT
        mov r6, #{ab.SLOTS}
abr_all:
        ldrh r0, [r5], #2
        bl ab_tile
        subs r6, r6, #1
        bne abr_all
        ldr r6, =ABBLITS
        mov r7, #4
abr_names:
        bl ab_blit
        add r6, r6, #12
        subs r7, r7, #1
        bne abr_names
abr_box:
        mov r7, #{box_row0}
abr_brow:
        ldr r4, =SCRATCH
        add r4, r4, r7, lsl #10
        add r4, r4, #{box_col0 * 32}
        ldr r5, =ABSLOT
        add r5, r5, r7, lsl #6
        add r5, r5, #{box_col0 * 2}
        mov r6, #{box_cols}
abr_bcol:
        ldrh r0, [r5], #2
        bl ab_tile
        subs r6, r6, #1
        bne abr_bcol
        add r7, r7, #1
        cmp r7, #{box_row0 + box_rows}
        bne abr_brow
        bl ab_colours
        ldr r0, =ABSTATE
        ldr r8, [r0, #20]
        ldr r6, =ABBLITS
        add r6, r6, #48
        mov r1, #12
        mla r6, r8, r1, r6
        bl ab_blit
        ldr r0, =SCRATCH
        ldr r1, ={badge0:#x}
        add r0, r0, r1
        bl ab_badge
        ldr r0, =SCRATCH
        ldr r1, ={AB_TILES_ADDR:#x}
        mov r2, #{ab.SLOTS * 8}
        bl copy_words
        pop {{r4-r11, lr}}
        bx lr

@ r0 = entree de case (palette << 12 | tuile unique), r4 = destination (avance de 32) ; detruit r0-r3
ab_tile:
        ldr r1, =ABUNIQ
        ldr r2, =0xFFF
        and r0, r0, r2
        add r1, r1, r0, lsl #5
        mov r2, #8
abt_l:
        ldr r3, [r1], #4
        str r3, [r4], #4
        subs r2, r2, #1
        bne abt_l
        bx lr

@ r6 = copie (sx0, sy0, dx0, dy0, w, h) de la fenetre bitmap vers le tampon : 1 -> blanc, 2 -> ombre ;
@ garde r4-r11
ab_blit:
        push {{r4-r11, lr}}
        ldr r0, =ABSTATE
        ldr r11, [r0, #12]
        ldrh r0, [r6]
        ldrh r1, [r6, #2]
        ldrh r2, [r6, #4]
        ldrh r3, [r6, #6]
        ldrh r4, [r6, #8]
        ldrh r5, [r6, #10]
        ldr r10, =SCRATCH
        mov r7, #0
abb_y:
        mov r8, #0
abb_x:
        add r9, r0, r8
        add ip, r1, r7
        mov lr, ip, lsr #3
        mov lr, lr, lsl #10
        and ip, ip, #7
        add lr, lr, ip, lsl #2
        mov ip, r9, lsr #3
        add lr, lr, ip, lsl #5
        mov ip, r9, lsr #1
        and ip, ip, #3
        add lr, lr, ip
        ldrb ip, [r11, lr]
        tst r9, #1
        movne ip, ip, lsr #4
        and ip, ip, #15
        cmp ip, #1
        moveq ip, #{ab.I_WHITE}
        beq abb_put
        cmp ip, #2
        moveq ip, #{ab.I_DARK}
        bne abb_next
abb_put:
        add r9, r2, r8
        add r6, r3, r7
        mov lr, r6, lsr #3
        mov lr, lr, lsl #10
        and r6, r6, #7
        add lr, lr, r6, lsl #2
        mov r6, r9, lsr #3
        add lr, lr, r6, lsl #5
        mov r6, r9, lsr #1
        and r6, r6, #3
        add lr, lr, r6
        ldrb r6, [r10, lr]
        tst r9, #1
        andne r6, r6, #0x0F
        orrne r6, r6, ip, lsl #4
        andeq r6, r6, #0xF0
        orreq r6, r6, ip
        strb r6, [r10, lr]
abb_next:
        add r8, r8, #1
        cmp r8, r4
        blt abb_x
        add r7, r7, #1
        cmp r7, r5
        blt abb_y
        pop {{r4-r11, lr}}
        bx lr

@ melange BGR555 : r0 = a, r1 = b, r2 = t (sur 256) -> r0 ; detruit r1, r3, ip ; garde r2
mix:
        push {{r4, r5, lr}}
        mov r4, #0
        mov r5, #0
mx_l:
        mov r3, r0, lsr r5
        and r3, r3, #31
        mov ip, r1, lsr r5
        and ip, ip, #31
        sub ip, ip, r3
        mul lr, ip, r2
        add lr, lr, #128
        add r3, r3, lr, asr #8
        orr r4, r4, r3, lsl r5
        add r5, r5, #5
        cmp r5, #15
        blt mx_l
        mov r0, r4
        pop {{r4, r5, lr}}
        bx lr

@ couleurs des types (fond des badges), palette 10 (badge choisi, index libre = panneau), palettes 11-15 ;
@ garde r4-r11
ab_colours:
        push {{r4-r11, lr}}
        ldr r4, =BADGE_T
        ldr r9, =TYPES
        ldr r10, =ABPAL
        mov r5, #0
abc_k:
        ldr r0, [r4, r5, lsl #2]
        ldr r1, =COUNTS
        mov r2, #0
        mov r3, #16
abc_z:
        str r2, [r1], #4
        subs r3, r3, #1
        bne abc_z
        ldr r6, ={ab.DIM:#x}
        cmp r0, #0
        beq abc_store
        ldr r1, =COUNTS
        mov r3, #256
abc_h:
        ldrb r2, [r0], #1
        and ip, r2, #15
        ldr r7, [r1, ip, lsl #2]
        add r7, r7, #1
        str r7, [r1, ip, lsl #2]
        mov ip, r2, lsr #4
        ldr r7, [r1, ip, lsl #2]
        add r7, r7, #1
        str r7, [r1, ip, lsl #2]
        subs r3, r3, #1
        bne abc_h
        mov r2, #0
        mov r3, #0
        mov ip, #1
abc_b:
        ldr r7, [r1, ip, lsl #2]
        cmp r7, r3
        movgt r3, r7
        movgt r2, ip
        add ip, ip, #1
        cmp ip, #14
        blt abc_b
        cmp r3, #0
        beq abc_store
        add r7, r4, #16
        ldr r7, [r7, r5, lsl #2]
        mov r2, r2, lsl #1
        ldrh r6, [r7, r2]
abc_store:
        ldr r1, =MTYPES
        ldrb r1, [r1, r5]
        cmp r1, #{len(ab.TYPE_COLOURS)}
        bhs abc_typed
        ldr r2, =TYPECOL
        mov r1, r1, lsl #1
        ldrh r6, [r2, r1]
abc_typed:
        str r6, [r9, r5, lsl #2]
        ldr r0, =ABSTATE
        ldr r1, [r0, #20]
        cmp r1, r5
        bne abc_nextk
        add r7, r4, #16
        ldr r7, [r7, r5, lsl #2]
        mov r2, #0
        mov r3, #0
abc_p10:
        cmp r7, #0
        ldrneh r2, [r7, r3]
        strh r2, [r10, r3]
        add r3, r3, #2
        cmp r3, #32
        blt abc_p10
        mov r2, #1
        cmp r7, #0
        beq abc_free
        ldr r1, =COUNTS
abc_f:
        ldr r3, [r1, r2, lsl #2]
        cmp r3, #0
        beq abc_free
        add r2, r2, #1
        cmp r2, #16
        blt abc_f
        mov r2, #1
abc_free:
        str r2, [r0, #16]
{_ab_free2(st) if st is not ab else ""}        ldr r3, ={c[ab.I_PANEL]:#x}
        mov r2, r2, lsl #1
        strh r3, [r10, r2]
abc_nextk:
        add r5, r5, #1
        cmp r5, #4
        blt abc_k
        mov r5, #0
abc_pal:
        add r6, r10, #32
        add r6, r6, r5, lsl #5
        ldr r0, =BASEPAL
        mov r1, r6
        mov r2, #8
        bl copy_words
        cmp r5, #0
        beq abc_pnext
{_ab_plates(st) if st is not ab else _ab_pills_osc(ab, c)}abc_pnext:
        add r5, r5, #1
        cmp r5, #5
        blt abc_pal
        pop {{r4-r11, lr}}
        bx lr

@ badge de l'attaque choisie (8 tuiles du sprite) -> r0 = 1re case du badge dans un tampon (4 x 2 cases, 32 par
@ rangee), index 0 -> index libre ; garde r4-r11
ab_badge:
        push {{r4-r8, lr}}
        mov r5, r0
        ldr r0, =ABSTATE
        ldr r1, [r0, #20]
        ldr r2, [r0, #16]
        ldr r3, =BADGE_T
        ldr r4, [r3, r1, lsl #2]
        mov r6, #0
abg_l:
        mov r7, #0
        cmp r4, #0
        ldrneb r7, [r4, r6]
        and r8, r7, #15
        cmp r8, #0
        moveq r8, r2
        mov r3, r7, lsr #4
        cmp r3, #0
        moveq r3, r2
        orr r8, r8, r3, lsl #4
{_ab_badge_row0(st) if st is not ab else ""}        mov r3, r6, lsr #5
        and r7, r6, #31
        cmp r3, #4
        addge r3, r3, #28
        add r7, r7, r3, lsl #5
        strb r8, [r5, r7]
        add r6, r6, #1
        cmp r6, #256
        blt abg_l
        pop {{r4-r8, lr}}
        bx lr
{_det_code(spec) if spec.details else ""}"""


def _det_data() -> str:
    from . import attack_bar as ab
    uniq, slots, icons = ab.panel_art()
    raw = b"".join(uniq)
    return f"""PSLOT:  .word {_words16(slots)}
PUNIQ:  .word {", ".join(hex(w) for w in struct.unpack(f"<{len(raw) // 4}I", raw))}
PICONS: .word {", ".join(hex(w) for w in struct.unpack(f"<{len(icons) // 4}I", icons))}
CATTAB: .word {", ".join(hex(f | d << 16) for f, d in ab.CATEGORY)}"""


def _det_code(spec: WideD) -> str:
    """Etat 2 (L maintenue) : panneau de details de l'attaque choisie, rendu dans la police du jeu a partir du
    bloc details.py (fin de l'overlay hote, en RAM pendant le combat)."""
    from . import attack_bar as ab
    _rel, a, client, actor, moves_off, stride = spec.variant.moves
    g = spec.actor_global
    map_base = 0x06000000 + MAP_BLOCK * 0x800
    pbadge = ab.panel_slots(ab.P_BADGE, 32)[0] * 32
    pcat = ab.panel_slots(ab.P_CAT, 24)[0] * 32
    py = ab.PANEL_Y
    return f"""
        .pool

@ r0 -> Z = 1 si r0 n'est pas un pointeur aligne de la RAM principale ; detruit r1
ds_ok:
        mov r1, r0, lsr #22
        cmp r1, #8
        bne ds_bad
        tst r0, #3
        bne ds_bad
        cmp r0, #0
        bx lr
ds_bad:
        cmp r0, r0
        bx lr

@ r0 <- BPP du Pokemon qui choisit son action (combats simples, doubles, triples) ou 0 si la chaine n'est pas
@ sure : C = [[g]+a], client du joueur Z = [C+client] avec [Z] == C, BPP = [Z+acteur] ; detruit r1, ip
ds_actor:
        push {{lr}}
        ldr r0, ={g:#x}
        ldr r0, [r0]
        bl ds_ok
        beq da_bad
        ldr r0, [r0, #{a}]
        bl ds_ok
        beq da_bad
        mov ip, r0
        ldr r0, [r0, #{client}]
        bl ds_ok
        beq da_bad
        ldr r1, [r0]
        cmp r1, ip
        bne da_bad
        ldr r0, [r0, #{actor}]
        bl ds_ok
        beq da_bad
        pop {{lr}}
        bx lr
da_bad:
        mov r0, #0
        pop {{lr}}
        bx lr

@ types des 4 attaques du Pokemon actif (donnees d'attaques) -> MTYPES (0xFF = inconnu : couleur du badge) ;
@ seulement si le bloc est la, la chaine valide et chaque emplacement avec attaque a son badge ; garde r4-r11
ab_movetypes:
        push {{r4-r8, lr}}
        ldr r7, =MTYPES
        mvn r0, #0
        str r0, [r7]
        ldr r4, ={spec.details:#x}
        ldr r0, [r4]
        ldr r1, =0x4443534F
        cmp r0, r1
        bne amt_out
        bl ds_actor
        cmp r0, #0
        beq amt_out
        add r5, r0, #{moves_off}
        ldrh r6, [r4, #4]
        ldr r3, [r4, #24]
        add r3, r3, r4
        ldr r8, =BADGE_T
        mov r1, #0
amt_check:
        mov r0, r1
        mov ip, #{stride}
        mla r2, r0, ip, r5
        ldrh r2, [r2]
        ldr r0, [r8, r1, lsl #2]
        cmp r2, #0
        moveq r2, #1
        movne r2, #0
        cmp r0, #0
        moveq r0, #1
        movne r0, #0
        cmp r0, r2
        bne amt_out
        add r1, r1, #1
        cmp r1, #4
        blt amt_check
        mov r1, #0
amt_loop:
        mov r0, r1
        mov ip, #{stride}
        mla r2, r0, ip, r5
        ldrh r2, [r2]
        cmp r2, #0
        beq amt_next
        cmp r2, r6
        bhs amt_next
        add r2, r3, r2, lsl #2
        ldrb r2, [r2, #3]
        strb r2, [r7, r1]
amt_next:
        add r1, r1, #1
        cmp r1, #4
        blt amt_loop
amt_out:
        pop {{r4-r8, lr}}
        bx lr

@ Etat 2 : L maintenue (sans R : L+R est l'echange d'ecrans) -> panneau de details au-dessus de la barre
@ (rangees 6-15) ; garde r4-r11
det_step:
        push {{r4-r11, lr}}
        ldr r11, =DSTATE
        ldr r0, =KEYS
        ldr r0, [r0]
        and r0, r0, #{KEY_DETAILS | KEY_R:#x}
        cmp r0, #{KEY_DETAILS:#x}
        bne ds_hide
        ldr r10, ={spec.details:#x}
        ldr r0, [r10]
        ldr r1, =0x4443534F
        cmp r0, r1
        bne ds_hide
        bl ds_actor
        cmp r0, #0
        beq ds_hide
        ldr r1, =ABSTATE
        ldr r5, [r1, #20]
        mov r1, #{stride}
        mla r2, r5, r1, r0
        add r2, r2, #{moves_off}
        ldrh r4, [r2]
        cmp r4, #0
        beq ds_hide
        ldrh r1, [r10, #4]
        cmp r4, r1
        bge ds_hide
        ldr r1, =ABSTATE
        ldr r1, [r1, #8]
        add r6, r4, r5, lsl #16
        eor r6, r6, r1
        ldr r0, [r11]
        cmp r0, #0
        beq ds_draw
        ldr r0, [r11, #4]
        cmp r0, r6
        beq ds_out
ds_draw:
        str r6, [r11, #4]
        mov r0, r4
        bl ds_render
        ldr r0, [r11]
        cmp r0, #0
        bne ds_out
        ldr r1, ={map_base + ab.PANEL_ROW0 * 64:#x}
        ldr r2, =PSLOT
        ldr r3, ={PANEL_TILE0}
        mov r7, #{ab.PANEL_SLOTS}
ds_map:
        ldrh r0, [r2], #2
        and r0, r0, #0xF000
        orr r0, r0, r3
        strh r0, [r1], #2
        add r3, r3, #1
        subs r7, r7, #1
        bne ds_map
        mov r0, #1
        str r0, [r11]
        b ds_out
ds_hide:
        ldr r0, [r11]
        cmp r0, #0
        beq ds_out
        mov r0, #0
        str r0, [r11]
        ldr r1, ={map_base + ab.PANEL_ROW0 * 64:#x}
        mov r2, #{ab.PANEL_SLOTS // 2}
ds_clr:
        str r0, [r1], #4
        subs r2, r2, #1
        bne ds_clr
ds_out:
        ldr r0, [r11]
        cmp r0, #0
        beq ds_ret
        ldr r1, =ABPAL
        add r1, r1, #32
        ldr r0, [r11, #12]
        strh r0, [r1, #{2 * ab.I_ICON}]
        ldr r0, [r11, #16]
        strh r0, [r1, #{2 * ab.I_ICON_DK}]
        ldr r0, [r11, #20]
        strh r0, [r1, #{2 * ab.I_ACCENT}]
ds_ret:
        pop {{r4-r11, lr}}
        bx lr

@ r0 = attaque -> panneau complet dans le tampon puis en VRAM ; garde r4-r11
ds_render:
        push {{r4-r11, lr}}
        mov r4, r0
{_dbg(12)}
        ldr r8, ={spec.details:#x}
        ldr r5, =PSLOT
        ldr r6, ={spec.scratch:#x}
        mov r7, #{ab.PANEL_SLOTS}
dr_art:
        ldrh r0, [r5], #2
        ldr r1, =PUNIQ
        ldr r2, =0xFFF
        and r0, r0, r2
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
        mov r3, #{ab.I_WHITE}
        bl ds_text
        ldr r9, [r8, #24]
        add r9, r9, r8
        add r9, r9, r4, lsl #2
        ldr r0, [r8, #28]
        add r0, r0, r8
        mov r1, #{ab.CHIPS[0][0] + 5}
        mov r2, #{ab.CHIP_TEXT_Y - py}
        mov r3, #{ab.I_LABEL}
        bl ds_text
        ldrb r0, [r9, #1]
        mov r1, #255
        bl ds_number
        ldr r0, =NUMBUF
        bl ds_width
        rsb r1, r0, #{ab.CHIPS[0][0] + ab.CHIPS[0][2] - 5}
        ldr r0, =NUMBUF
        mov r2, #{ab.CHIP_TEXT_Y - py}
        mov r3, #{ab.I_WHITE}
        bl ds_text
        ldrb r0, [r9, #1]
        mov r1, #0
        mov r2, #{ab.CHIPS[0][0] + ab.GAUGE_X}
        bl ds_gauge
        ldr r0, [r8, #32]
        add r0, r0, r8
        mov r1, #{ab.CHIPS[1][0] + 5}
        mov r2, #{ab.CHIP_TEXT_Y - py}
        mov r3, #{ab.I_LABEL}
        bl ds_text
        ldrb r0, [r9, #2]
        mov r1, #100
        bl ds_number
        ldr r0, =NUMBUF
        bl ds_width
        rsb r1, r0, #{ab.CHIPS[1][0] + ab.CHIPS[1][2] - 5}
        ldr r0, =NUMBUF
        mov r2, #{ab.CHIP_TEXT_Y - py}
        mov r3, #{ab.I_WHITE}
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
        mov r3, #{ab.I_WHITE}
        bl ds_text
        ldr r0, ={spec.scratch + pbadge:#x}
        bl ab_badge
        ldrb r0, [r9]
        cmp r0, #2
        movgt r0, #2
        ldr r1, =CATTAB
        ldr r1, [r1, r0, lsl #2]
        ldr r2, =DSTATE
        mov r3, r1, lsl #16
        mov r3, r3, lsr #16
        str r3, [r2, #12]
        mov r3, r1, lsr #16
        str r3, [r2, #16]
        ldr r1, =PICONS
        mov r2, #192
        mla r0, r2, r0, r1
        ldr r1, ={spec.scratch + pcat:#x}
        mov r2, #24
        bl copy_words
        ldr r1, ={spec.scratch + pcat + 32 * 32:#x}
        mov r2, #24
        bl copy_words
        ldr r0, =ABSTATE
        ldr r0, [r0, #20]
        ldr r1, =TYPES
        ldr r0, [r1, r0, lsl #2]
        mov r5, r0
        ldr r1, ={ab.WHITE:#x}
        mov r2, #64
        bl mix
        and r1, r0, #31
        mov r2, r0, lsr #5
        and r2, r2, #31
        add r1, r1, r2
        add r1, r1, r0, lsr #10
        cmp r1, #{ab.ACCENT_MIN}
        bge dr_accent
        mov r0, r5
        ldr r1, ={ab.WHITE:#x}
        mov r2, #150
        bl mix
dr_accent:
        ldr r1, =DSTATE
        str r0, [r1, #20]
        ldr r0, ={spec.scratch:#x}
        ldr r1, ={TILES_ADDR + PANEL_TILE0 * 32:#x}
        mov r2, #{ab.PANEL_SLOTS * 8}
        bl copy_words
        pop {{r4-r11, lr}}
        bx lr

@ r0 = valeur, r1 = maximum (0, 1 ou plus que le maximum : « --- ») -> NUMBUF (indices de glyphes, fin 0xFF) ;
@ detruit r0-r3, ip
ds_number:
        cmp r0, #1
        bls dn_dash0
        cmp r0, r1
        bgt dn_dash0
        ldr r1, =NUMBUF
        ldr ip, ={spec.details:#x}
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
        ldr ip, ={spec.details:#x}
dn_dash:
        ldrb r0, [ip, #46]
        strb r0, [r1]
        strb r0, [r1, #1]
        strb r0, [r1, #2]
        mov r0, #0xFF
        strb r0, [r1, #3]
        bx lr

@ r0 = largeur d'un texte (somme des avances) ; detruit r1-r3
ds_width:
        push {{r4, lr}}
        ldr r4, ={spec.details:#x}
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
        pop {{r4, lr}}
        bx lr

@ jauge : r0 = valeur, r1 = 0 puissance (plafond 150) / 1 precision (plafond 100), r2 = x de depart ; 2 rangees
@ a la couleur du type ; valeur 0, 1 ou hors limites : vide ; garde r4-r11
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
        ldr r10, ={spec.scratch:#x}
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
        pop {{r4-r11, lr}}
        bx lr

@ r0 = texte (indices de glyphes, 0xFE ligne, 0xFF fin), r1 = x, r2 = y (relatif au panneau), r3 = index du corps
@ -> r0 = x de fin ; ombre -> sombre ; garde r4-r11
ds_text:
        push {{r4-r11, lr}}
        mov r4, r0
        mov r5, r1
        orr r6, r2, r3, lsl #16
        ldr r3, =DSTATE
        str r1, [r3, #8]
        ldr r9, ={spec.details:#x}
        ldr r0, [r9, #8]
        add r9, r9, r0
        ldr r10, ={spec.scratch:#x}
dt_next:
        ldrb r0, [r4], #1
        cmp r0, #0xFF
        beq dt_end
        cmp r0, #0xFE
        bne dt_glyph
        ldr r3, =DSTATE
        ldr r5, [r3, #8]
        add r6, r6, #{12}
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
        movne r3, #{ab.I_DARK}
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
        pop {{r4-r11, lr}}
        bx lr
"""


def build(irq_addr: int, auto, spec: WideD, base: int):
    """(programme, adresse de l'accroche des touches selon la variante)."""
    blob, syms = armasm.assemble_symbols(source(irq_addr, auto, spec), base)
    return blob + data(spec.lang, spec.style)[0], syms["key_hook" if spec.variant.key_kind == "arm" else "key_hook_thumb"]


def bl(at: int, target: int) -> int:
    delta = target - (at + 8)
    if delta % 4 or not -(1 << 25) <= delta < (1 << 25):
        raise ValueError("bl hors de portee")
    return 0xEB000000 | ((delta >> 2) & 0xFFFFFF)


# Invites affichees avec le menu (archive a/0/0/2, `Variant.prompts`) : l'espace avant le nom du Pokemon devient un
# retour a la ligne, pour que le message tienne dans le panneau de gauche (« Que doit faire / Gruikui ? »), comme
# sur HGSS. Motif absent (langue sans espace) : chaine laissee.
PROMPT_ARCHIVE = "a/0/0/2"


def patch_prompts(rom, spec: WideD, log=lambda *_: None) -> int:
    import ndspy.narc
    from . import bwtext
    name, places = PROMPT_ARCHIVE, spec.variant.prompts
    narc = ndspy.narc.NARC(rom.getFileByName(name))
    done = 0
    for f, e in places:
        if f >= len(narc.files):
            continue
        data = bytes(narc.files[f])
        try:
            plain = bwtext.decode(data)[0][e][0]
        except (IndexError, struct.error):
            continue
        new = bwtext.break_before_name(plain)
        if new is None:
            continue
        narc.files[f] = bwtext.patch_entry(data, 0, e, new)
        done += 1
    if done:
        rom.setFileByName(name, narc.save())
    log(f"menu D elargi : {done} invite(s) sur deux lignes")
    return done
