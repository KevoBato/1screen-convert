# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Declaration de l'adaptateur SoulSilver FR (`hgss_ss_1screen`) : EXPERIMENTAL, livre mais desactive par defaut.

Pourquoi un adaptateur distinct de `hgss_1screen` :
- `hgss_1screen` ne sert qu'IPKF, et ses etapes propres a OSC (ressources, correctifs de code, resident x8)
  sont epinglees sur des empreintes exactes de HeartGold FR : elles ne valent RIEN pour SoulSilver ;
- l'etape de l'amont (1ScreenHGSS 0.3, MIT), elle, est concue pour HG ET SS : l'amont trouve ses sites par la
  forme des instructions et verifie chaque adresse avant usage (`regions.py`), et il declare IPGF comme dump
  qu'il a lui-meme construit et teste (`rom.py`, KNOWN : SHA-1 ci-dessous).

Ce qui est donc declare ici, et seulement cela :
- un code de jeu exact : IPGF (SoulSilver, France) ;
- une seule etape : `upstream_patch` (la sortie historique 1ScreenHGSS), theme `soulsilver` de l'amont ;
- AUCUNE variante HeartGold (x1 a x8) : la regle `rules` n'admet qu'une variante EXPERIMENTALE qui ne change que
  `hook_patch_set` (correctif de la charge utile du hook, `hgss_hook`, AN-04 : `battle-cursor-shown`) ;
- statut EXPERIMENTAL : l'adaptateur est livre (`adapters.EXPERIMENTAL_BUILTIN`) mais absent du catalogue
  standard (`adapters.specs()`), et jamais utilise sans demande explicite : le registre refuse tout profil non
  experimental qui le vise, le contrat refuse toute sortie qualifiee ou par defaut, et le pipeline refuse la
  conversion sans `allow_experimental` (garde G1). Seul le profil livre `IPGF-ba78f6ff` (empreinte d'entree et
  de sortie exactes) peut etre converti ; tout autre dump IPGF est refuse (`ROM_UNKNOWN`).

Ce qui a ete OBSERVE (MACRO-07, melonDS 1.1, ecran du haut seul, touches postees par un banc, aucun joueur
humain) est dans OBSERVED ; ce qui reste a verifier, dans NON_VERIFIED. Rien de cela n'est une validation complete.
"""

from __future__ import annotations

from . import hgss_hook
from .spec import AdapterSpec, DisplayPolicy, InputPolicy

NAME = "hgss_ss_1screen"
VERSION = "0-experimental"
BASE_OUTPUT_NAME = "1screenhgss-ss-historique"
GAME_CODES = frozenset({"IPGF"})
THEME = "soulsilver"
# Reference de l'AMONT (third_party/1screenhgss/onescreen/rom.py, KNOWN["IPGF"]) : le dump que l'auteur de
# 1ScreenHGSS dit avoir construit et teste. Ce n'est PAS une verification OSC ; un futur dump autorise de meme
# SHA-1 serait le cas le plus favorable, a confirmer par une campagne.
UPSTREAM_TESTED_SHA1 = "6ed98d446eb65861c71fc5f94bdc35691667f665"
UPSTREAM_TESTED_TITLE = "Pokemon Version Argent SoulSilver (France)"

PROFILE_KEYS = frozenset({"adapter", "upstream_version", "payload_version", "ndspy_version", "theme",
                          "auto_battle", "allowed_degradations"})
# Une variante ne change jamais l'adaptateur. `ui_layer` reste declarable mais sans valeur cataloguee : rien de
# HeartGold ne s'applique a SoulSilver. `hook_patch_set` (AN04-FIX) est la seule cle qu'une variante SoulSilver
# peut changer, et `rules` exige qu'elle soit seule.
VARIANT_KEYS = frozenset({"ui_layer", "hook_patch_set", "move_bar_set"})
SS_VARIANT_KEYS = frozenset({"hook_patch_set"})
# barre des attaques (hgss_movebar, experimental) : seule, sur la sortie du profil
SS_BAR_KEYS = frozenset({"move_bar_set"})
HG_ONLY_KEYS = frozenset({"ui_layer", "resource_set", "code_patch_set", "resident_patch_set"})
STAGES = ("upstream_patch", "move_bar")
REQUIRED_STAGES = ("upstream_patch",)
OBSERVED = (
    "conversion du dump IPGF-ba78f6ff : sortie 13faa035, deterministe, sans degradation",
    "demarrage, introduction, nom, un seul ecran affiche",
    "menu X apres le dialogue avec la mere : Sac, Dresseur, Options, Pokemon, Pokematos",
    "choix du starter, ecrans normalement tactiles pilotes aux boutons ; bascule L+R",
    "deplacements, transitions, PNJ, premier combat sauvage gagne",
    "4 sauvegardes et 3 reprises",
)
NON_VERIFIED = (
    "combat de dresseur, capture, fuite, objets en combat",
    "Centre Pokemon et Boutique",
    "Carte, Radio et appels du Pokematos",
    "sessions longues (20 min et plus), DeSmuME, materiel reel",
    "essai en main par une personne",
    "tout dump IPGF autre que IPGF-ba78f6ff",
)


def catalog() -> dict:
    from . import hgss_movebar
    return {"ui_layer": frozenset(),          # aucune couche HeartGold n'est valable pour SoulSilver
            "hook_patch_set": frozenset(hgss_hook.PATCH_SETS),
            "move_bar_set": frozenset(hgss_movebar.SS_PATCH_SETS)}


def rules(contract) -> list[str]:
    """Regle propre : seule variante admise, une variante EXPERIMENTALE qui ne change que `hook_patch_set` ;
    theme de l'amont `soulsilver`."""
    bad = []
    for output in contract.outputs:
        if output.kind == "variante":
            keys = set(dict(output.transform))
            if keys != SS_VARIANT_KEYS and keys != SS_BAR_KEYS:
                bad.append(f"{output.name} : seule une variante `hook_patch_set` est admise pour SoulSilver "
                           f"(aucune variante HeartGold), cles : {', '.join(sorted(keys)) or 'aucune'}")
            if output.status != "EXPERIMENTAL":
                bad.append(f"{output.name} : une variante SoulSilver reste EXPERIMENTAL")
            continue
        transform = dict(output.transform)
        if "theme" in transform and transform["theme"] != THEME:
            bad.append(f"{output.name} : theme {transform['theme']!r}, SoulSilver utilise {THEME!r} (amont)")
        hg_only = sorted(set(transform) & HG_ONLY_KEYS)
        if hg_only:
            bad.append(f"{output.name} : options propres a HeartGold : {', '.join(hg_only)}")
    return bad


SPEC = AdapterSpec(
    name=NAME,
    version=VERSION,
    game_codes=GAME_CODES,
    profile_keys=PROFILE_KEYS,
    variant_keys=VARIANT_KEYS,
    catalog=catalog,
    stages=STAGES,
    required_stages=REQUIRED_STAGES,
    display=DisplayPolicy(
        screens=2, shown="un seul ecran (celui du haut), comme l'amont (observe en MACRO-07, partiel)",
        mechanism="POWCNT1 bit 15, hook 1ScreenHGSS v36 de l'amont (observe sur SoulSilver, partiel)",
        manual="accord L+R (hook amont)",
        contexts=("routage par application (amont)", "combat (amont)", "evolution (amont)")),
    inputs=InputPolicy(physical="boutons natifs ; L et R ensemble reserves a la bascule (amont)",
                       touch="menus tactiles rediriges par l'amont ; gestes au stylet non couverts (retourner la carte)"),
    base_output_name=BASE_OUTPUT_NAME,
    markers=(),            # la charge utile 1ScreenHGSS est la meme : son marqueur est declare par hgss_1screen
    rules=rules,
    mandatory_tests=("tests.multi.test_soulsilver_adapter", "tests.multi.test_ss_battle_cursor"),
    synthetic=False,
    experimental=True,
)


def register() -> None:
    """Conserve pour compatibilite : l'adaptateur est desormais livre (EXPERIMENTAL_BUILTIN). Sans effet."""
    from . import spec_for
    spec_for(NAME)
