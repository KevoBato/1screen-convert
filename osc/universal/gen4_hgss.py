# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Barre des attaques Gen 4 pour HeartGold / SoulSilver (sortie x7 et variante SoulSilver), EXPERIMENTALE.

La page des attaques de HG/SS est faite comme celle de Platine (memes sprites du bas : badge 32 x 16 de priorite 1,
nom 16 px au-dessus, PP a droite, curseur en 4 coins ; releve HG-X7-4) : le compositeur de Platine (gen4_wide,
modele gen4_bar) est repris tel quel, avec trois differences propres a HG/SS :

* place : l'ITCM est presque pleine (charge utile 1ScreenHGSS, ~1,9 Ko libres) et aucun overlay n'a de place apres
  lui pendant le combat. Le programme et ses donnees vont donc en RAM principale, dans le HAUT de l'arene principale
  du SDK : cette zone n'est jamais allouee par le jeu (arene relevee en combat : bas 0x023C0130, haut 0x023E0000,
  130 Ko jamais distribues) ; le haut de l'arene (litteral d'OS_GetInitArenaHi) est abaisse d'autant, et une entree
  d'autochargement y copie le bloc au demarrage. Le tas du jeu ne bouge pas.
* bascule : c'est le crochet 1ScreenHGSS (OneScreen_AutoBattle, appele par OneScreen_Frame dans la boucle
  principale) qui choisit l'ecran ; sur la page des attaques il montre l'ecran du bas en haut. Ici, quand la barre
  est affichee, le bit 15 de POWCNT1 est remis (moteur A, la scene, en haut) a la VBlank ET juste apres
  OneScreen_Frame (le `bl` de la boucle principale vise une enveloppe qui appelle OneScreen_Frame intact). Toute
  autre page (commandes x7, cibles, sac, equipe) : rien n'est touche, 1ScreenHGSS decide comme avant.
* touches : comme Platine, le `bl` de la mise a jour des touches du jeu (meme signature, gSystem +0x44 / +0x48 /
  +0x4C) vise l'accroche `key_hook` : L (details) y est relevee avant l'ajustement « L = A » des options, et retiree
  au jeu sur la page des attaques ; la croix n'a rien a traduire (la page des attaques est deja une grille 2 x 2 +
  ANNULER). L+R (echange) reste lu dans KEYINPUT.

Le crochet amont n'est pas modifie (son amont l'interdit) : seuls changent un mot d'OS_IrqHandler, le `bl` de la
boucle principale, le `bl` de la mise a jour des touches, le litteral du haut de l'arene et la liste
d'autochargement (une entree de plus).
"""
from __future__ import annotations

import dataclasses
import struct
import types

from . import armasm, gen4_wide as gw, swap

ARM9 = 0x02000000
PAYLOAD_MAGIC = b"1SGS"
PAYLOAD_VERSION = 36
PAYLOAD_ADDR = 0x01FF8620
CONFIG_OFF = 8                               # OneScreen_Config = charge utile + 8 (hook.json v36)
CONFIG_INDEX = {"pad_held": 0, "app_callback": 1, "ov12_lo": 3, "ov12_hi": 4}
FRAME = 0x01FFA6C8                           # OneScreen_Frame (hook.json v36)
MAIN_LOOP_SITE = 0x02000DB0                  # bl OneScreen_Frame de la boucle principale (onescreen.inject)
AUTOLOAD_LIST = 0xBA0
COMPRESSED_STATIC_END = 0xBB4
ENTRY = struct.Struct("<III")
ARENA_HI = 0x023E0000                        # haut de l'arene principale (OS_GetInitArenaHi, Nitro)
ALIGN = 0x100
FAMILY = "HeartGold"
STYLE = "hgss"                               # dessin de la barre (hgss_da.py, choix de l'utilisateur 2026-12-04)


class BarError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclasses.dataclass(frozen=True)
class Sites:
    payload_img: int                         # decalage de l'image de la charge utile dans l'ARM9
    config: dict
    irq_addr: int
    irq_off: int
    hi_literal: int                          # decalage du litteral du haut de l'arene principale
    list_off: int
    list_end: int
    key_site: int = -1                       # decalage du `bl` de la mise a jour des touches (gen4_wide.find_key_site)
    key_orig: int = 0                        # sa cible d'origine (Thumb | 1)


def thumb_bl(site: int, target: int) -> bytes:
    off = (target & ~1) - (site + 4)
    if not -(1 << 22) <= off < (1 << 22):
        raise BarError("BAR_SITE", "branchement hors de portee")
    return struct.pack("<HH", 0xF000 | ((off >> 12) & 0x7FF), 0xF800 | ((off >> 1) & 0x7FF))


def thumb_blx(site: int, target: int) -> bytes:
    """blx Thumb -> ARM de `site` vers `target` (cible alignee sur 4)."""
    off = target - ((site + 4) & ~3)
    if off % 4 or not -(1 << 22) <= off < (1 << 22):
        raise BarError("BAR_SITE", "blx hors de portee")
    return struct.pack("<HH", 0xF000 | ((off >> 12) & 0x7FF), 0xE800 | ((off >> 1) & 0x7FF))


def find_sites(header: bytes, arm9: bytes, overlays: dict) -> Sites:
    """Tous les sites, verifies ; BarError sinon (rien n'est produit)."""
    if len(arm9) < AUTOLOAD_LIST + 8 or struct.unpack_from("<I", arm9, COMPRESSED_STATIC_END)[0] != 0:
        raise BarError("BAR_LAYOUT", "ARM9 compresse ou trop court")
    list_addr, list_end = struct.unpack_from("<II", arm9, AUTOLOAD_LIST)
    lo, le = list_addr - ARM9, list_end - ARM9
    if not 0 < lo < le == len(arm9) or (le - lo) % ENTRY.size:
        raise BarError("BAR_LAYOUT", "liste d'autochargement inattendue (pas en fin d'ARM9)")
    entries = [ENTRY.unpack_from(arm9, lo + i * ENTRY.size) for i in range((le - lo) // ENTRY.size)]
    ram, size, bss = entries[-1]
    if ram != PAYLOAD_ADDR or bss:
        raise BarError("BAR_LAYOUT", "derniere entree : pas la charge utile 1ScreenHGSS")
    img = lo - size
    if arm9[img:img + 4] != PAYLOAD_MAGIC or struct.unpack_from("<I", arm9, img + 4)[0] != PAYLOAD_VERSION:
        raise BarError("BAR_LAYOUT", "charge utile 1ScreenHGSS v36 absente")
    words = struct.unpack_from("<24I", arm9, img + CONFIG_OFF)
    config = {k: words[i] for k, i in CONFIG_INDEX.items()}
    if not (ARM9 <= config["pad_held"] < 0x02400000 and ARM9 <= config["app_callback"] < 0x02400000
            and ARM9 < config["ov12_lo"] < config["ov12_hi"] < 0x02400000):
        raise BarError("BAR_LAYOUT", "configuration de la charge utile inattendue")
    if arm9[MAIN_LOOP_SITE - ARM9:MAIN_LOOP_SITE - ARM9 + 4] != thumb_bl(MAIN_LOOP_SITE, FRAME):
        raise BarError("BAR_SITE", "boucle principale : appel de OneScreen_Frame absent")
    lay = swap.analyse(header, arm9, overlays)
    # haut de l'arene principale : le litteral 0x023E0000 qui n'est PAS dans la reserve du bas de l'arene (ce
    # dernier suit le debut de l'arene, fin du plus grand overlay)
    top = max(r + s for r, s in overlays.values())
    hits = [i for i in range(0, lo, 4) if struct.unpack_from("<I", arm9, i)[0] == ARENA_HI]
    hi = [i for i in hits if not any(struct.unpack_from("<I", arm9, j)[0] == top for j in range(max(0, i - 8), i, 4))]
    if len(hi) != 1:
        raise BarError("BAR_SITE", f"haut de l'arene principale : {len(hi)} candidat(s)")
    key = gw.find_key_site(arm9, ARM9)
    if key is None or key[0] >= lo:
        raise BarError("BAR_SITE", "mise a jour des touches : signature absente ou ambigue")
    return Sites(img, config, lay.irq_addr, lay.irq_offset, hi[0], lo, le, key[0], key[1])


# --------------------------------------------------------------------------------------- programme
def rec_key(W: int) -> str:
    """Cle de tri des badges : rangee arrondie a 32 px, puis x (colonne de droite 1 px plus haute sur HG/SS)."""
    return f"""rec_key:
        ldr ip, ={W + gw.SPR:#x}
        add ip, ip, r0, lsl #3
        ldrb r0, [ip, #2]
        add r0, r0, #8
        mov r0, r0, lsr #5
        ldrsh ip, [ip]
        add ip, ip, #512
        add r0, ip, r0, lsl #16
        bx lr
"""


def entry(irq_addr: int, config: dict) -> str:
    """Entree de l'IRQ : combat (rappel VBlank de gSystem dans l'overlay 12, comme OneScreen_AutoBattle), page des
    attaques reconnue a la VBlank -> barre et moteur A en haut ; page de commandes (menu x7 du crochet, moteur A
    deja en haut) -> barre des commandes par-dessus, message du jeu dans le panneau ; sinon barre effacee et ecran
    laisse au crochet."""
    E, V, H = gw.EARLY_LINE, gw.VCOUNT_LINE, gw.HOLD
    return f"""
@ HeartGold / SoulSilver : barre des attaques (gen4_hgss)
entry:
        push {{r4-r11, lr}}
@ palettes reecrites une fois par image, avant la ligne {E} (comme Platine, ligne VCount {V})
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
        cmp r0, #{E}
        bhs no_vcount
        ldr r1, =G_EARLY
        ldr r2, [r1]
        cmp r2, #0
        bne no_vcount
        mov r2, #1
        str r2, [r1]
        bl write_pals
no_vcount:
@ L+R (front) : bascule manuelle, la barre s'efface jusqu'a la prochaine page de commandes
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
        mov r7, #0
        ldr r0, ={config["app_callback"]:#x}
        ldr r0, [r0]
        ldr r1, ={config["ov12_lo"]:#x}
        cmp r0, r1
        blo hg_battle
        ldr r1, ={config["ov12_hi"]:#x}
        cmp r0, r1
        movlo r7, #1
hg_battle:
        ldr r0, =G_DHOST
        str r7, [r0]
        mov r5, #0
        cmp r7, #0
        bne hg_in
        ldr r1, =STATE
        str r5, [r1, #4]
        b dec_store
hg_in:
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
        cmp r0, #3
        beq page_moves
        cmp r0, #2
        beq page_cmds
        ldr r3, [r2]
        add r3, r3, #1
        str r3, [r2]
        mov r5, #0
        cmp r3, #{H}
        bge dec_store
        ldr r1, =G_MODE
        ldr r1, [r1]
        cmp r1, #0
        movne r5, #5
        b dec_store
page_cmds:
        ldr r1, =STATE
        mov r3, #0
        str r3, [r1, #4]
page_moves:
        mov r3, #0
        str r3, [r2]
        mov r5, r0
        bl bar_guard
        cmp r0, #0
        moveq r5, #0
dec_store:
        cmp r7, #0
        ldreq r1, =G_UNK
        moveq r0, #0
        streq r0, [r1]
        ldr r1, =G_WANT
        str r5, [r1]
dec_apply:
        mov r0, r5
        bl hg_pow
        ldr r1, =STATE
        ldr r2, [r1, #4]
        cmp r2, #0
        movne r5, #0
        mov ip, #0x04000000
        ldr r0, [ip, #0x214]
        tst r0, #1
        beq leave
        cmp r5, #3
        cmpne r5, #2
        beq vb_page
        cmp r5, #5
        bne vb_off
        bl write_pals
        b leave
vb_page:
        mov r0, r5
        bl bar_step
        b leave
vb_off:
        bl bar_off
leave:
        pop {{r4-r11, lr}}
        push {{lr}}
        b {irq_addr + 4:#x}

@ boucle principale : OneScreen_Frame intact, puis l'ecran voulu par la barre (OneScreen_AutoBattle vient de
@ montrer l'ecran du bas) ; appele par blx depuis le Thumb, rend par bx lr
frame_entry:
        push {{r4, lr}}
        ldr ip, ={FRAME | 1:#x}
        blx ip
        ldr r0, =G_WANT
        ldr r0, [r0]
        bl hg_pow
        pop {{r4, lr}}
        bx lr

@ r0 = page voulue : 3 / 5 (barre) -> moteur A en haut ; avec L+R (manuel) -> moteur B en haut (page native
@ des attaques) ; autre valeur : rien. Detruit r0-r3, ip
hg_pow:
        cmp r0, #3
        cmpne r0, #5
        bxne lr
        ldr r1, =STATE
        ldr r1, [r1, #4]
        mov ip, #0x04000000
        add r3, ip, #0x300
        ldrh r0, [r3, #4]
        cmp r1, #0
        orreq r2, r0, #0x8000
        bicne r2, r0, #0x8000
        cmp r2, r0
        strneh r2, [r3, #4]
        bx lr

        .pool
"""


@dataclasses.dataclass(frozen=True)
class Plan:
    base: int                                # debut de la zone (nouveau haut de l'arene)
    end: int                                 # ancien haut de l'arene
    image: bytes                             # programme + donnees + details
    entry: int
    frame_entry: int
    spec: gw.Gen4Spec
    key_hook: int = 0


def _assemble(sites: Sites, base: int, rom):
    """Programme a `base`, puis donnees et details ; rend (image, symboles, spec)."""
    from . import gen4_details as gd
    from . import gen4_names as gn
    table = gn.entries(rom, FAMILY)
    probe_spec = gw.Gen4Spec(0, b"", 12, FAMILY, ddata=0)
    # tailles : programme (independant des adresses, a quelques litteraux pres -> marge), donnees, details
    data_blob, _ = gw.build_data(table, 0x02000000, style=STYLE)
    det_blob, _ = gw.build_details(rom, 0x02000000, gd.HEARTGOLD)
    prog_room = 0x3000
    data = (base + prog_room + 31) & ~31
    blob, lay = gw.build_data(table, data, style=STYLE)
    gw._LAYOUT_CACHE[(data, len(blob))] = lay
    ddata = (lay.end + 31) & ~31
    dblob, dlay = gw.build_details(rom, ddata, gd.HEARTGOLD)
    gw._DLAYOUT_CACHE[(ddata, len(dblob))] = dlay
    spec = gw.Gen4Spec(data, blob, 12, FAMILY, key_site=sites.key_site, key_orig=sites.key_orig, ddata=ddata,
                       dblob=dblob, dhost=12, style=STYLE)
    src = gw.source(sites.irq_addr, types.SimpleNamespace(ids=(12,), table=0, entries=0), spec, entry=entry(sites.irq_addr, sites.config), rec_key=rec_key(lay.work))
    prog, syms = armasm.assemble_symbols(src, base)
    if len(prog) > prog_room:
        raise BarError("BAR_SIZE", f"programme trop long : {len(prog)} o")
    del probe_spec, data_blob, det_blob
    image = bytearray(dlay.end - base)
    image[:len(prog)] = prog
    image[data - base:data - base + len(blob)] = blob
    image[ddata - base:ddata - base + len(dblob)] = dblob
    return bytes(image), syms, spec


def plan(header: bytes, arm9: bytes, overlays: dict, rom) -> tuple[Sites, Plan]:
    sites = find_sites(header, arm9, overlays)
    image, _syms, _spec = _assemble(sites, 0x02300000, rom)      # taille
    base = (ARENA_HI - len(image)) & ~(ALIGN - 1)
    image, syms, spec = _assemble(sites, base, rom)
    if base + len(image) > ARENA_HI:
        raise BarError("BAR_SIZE", "zone trop longue")
    return sites, Plan(base, ARENA_HI, image, syms["entry"], syms["frame_entry"], spec, syms["key_hook"])


def patch_arm9(arm9: bytes, sites: Sites, p: Plan) -> bytes:
    """ARM9 avec : image ajoutee avant la liste + une entree d'autochargement, haut de l'arene abaisse, `bl` de la
    boucle principale -> enveloppe, `bl` de la mise a jour des touches -> key_hook, premiere instruction
    d'OS_IrqHandler -> entree."""
    out = bytearray(arm9)
    lo = sites.list_off
    img = p.image + bytes(-len(p.image) % 4)
    new = bytearray(out[:lo]) + img + out[lo:] + ENTRY.pack(p.base, len(img), 0)
    struct.pack_into("<II", new, AUTOLOAD_LIST, ARM9 + lo + len(img), ARM9 + len(new))
    struct.pack_into("<I", new, sites.hi_literal, p.base)
    new[MAIN_LOOP_SITE - ARM9:MAIN_LOOP_SITE - ARM9 + 4] = thumb_blx(MAIN_LOOP_SITE, p.frame_entry)
    new[sites.key_site:sites.key_site + 4] = thumb_blx(ARM9 + sites.key_site, p.key_hook)
    if sites.irq_off >= lo:
        raise BarError("BAR_SITE", "gestionnaire d'interruptions dans une image d'autochargement non prevue")
    struct.pack_into("<I", new, sites.irq_off, swap.branch(sites.irq_addr, p.entry))
    return bytes(new)
