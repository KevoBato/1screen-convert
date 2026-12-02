# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Declaration de l'adaptateur HeartGold FR (`hgss_1screen`) : tout ce que le coeur n'a pas a savoir.

Donnees seules, aucun import lourd : le catalogue et les modules residents se chargent a la demande.
Tout ce qui est ici etait deja dans le moteur, et n'y change pas de valeur :
- le marqueur de sortie convertie (charge utile `1SGS` et libelles `1SLB`), auparavant dans identify.py ;
- le nom de la sortie propre du profil, `1screenhgss-historique`, auparavant dans registry.py ;
- les zones ITCM (charge utile v36 et espace libre), auparavant dans hgss_resident.py et le contrat MACRO-01 ;
- les cles de variante, auparavant `registry.VARIANT_TRANSFORM_KEYS`.
Un seul code de jeu est servi : IPKF, le seul dont un dump a ete verifie. SoulSilver et les autres
regions ne sont PAS servis, meme si l'amont les connait.
"""

from __future__ import annotations

import struct

from .spec import AdapterSpec, DisplayPolicy, InputPolicy, Marker, MemoryRegion, ResidentModule

NAME = "hgss_1screen"
VERSION = "1"
BASE_OUTPUT_NAME = "1screenhgss-historique"
GAME_CODES = frozenset({"IPKF"})

# Marqueur de 1ScreenHGSS : la charge utile et ses libelles (repris tel quel de identify.py).
PAYLOAD_MAGIC = b"1SGS"
LABELS_MAGIC = b"1SLB"
MAX_PAYLOAD_VERSION = 0xFFFF

PAYLOAD_ADDR, PAYLOAD_SIZE, ITCM_END = 0x01FF8620, 29264, 0x02000000
REGIONS = (
    MemoryRegion("itcm-charge-utile", PAYLOAD_ADDR, PAYLOAD_ADDR + PAYLOAD_SIZE, "amont"),
    MemoryRegion("itcm-libre", PAYLOAD_ADDR + PAYLOAD_SIZE, ITCM_END, "libre"),
)

PROFILE_KEYS = frozenset({"adapter", "upstream_version", "payload_version", "ndspy_version", "theme",
                          "auto_battle", "allowed_degradations"})
VARIANT_KEYS = frozenset({"ui_layer", "resource_set", "code_patch_set", "resident_patch_set"})
STAGES = ("upstream_patch", "resources", "resident")
REQUIRED_STAGES = ("upstream_patch",)


def find_payload(arm9: bytes) -> int | None:
    """Version de la charge utile 1ScreenHGSS logee dans l'ARM9, si elle y est."""
    start = 0
    while (at := arm9.find(PAYLOAD_MAGIC, start)) >= 0:
        start = at + 1
        if at + 8 > len(arm9):
            return None
        version = struct.unpack_from("<I", arm9, at + 4)[0]
        if 0 < version <= MAX_PAYLOAD_VERSION and LABELS_MAGIC in arm9:
            return version
    return None


def catalog() -> dict:
    from .. import ui
    from . import hgss_code, hgss_movebar, hgss_resident, hgss_resources
    return {"ui_layer": frozenset(ui.LAYERS), "resource_set": frozenset(hgss_resources.RESOURCE_SETS),
            "code_patch_set": frozenset(hgss_code.PATCH_SETS),
            "resident_patch_set": frozenset(hgss_resident.PATCH_SETS) | frozenset(hgss_movebar.PATCH_SETS)}


def residents() -> tuple:
    from . import hgss_resident
    return tuple(ResidentModule(name, "itcm-libre", s.load_addr, s.blob_size)
                 for name, s in hgss_resident.PATCH_SETS.items())


def rules(contract) -> list[str]:
    """Regle propre : un correctif resident exige exactement les options de sa base, cette base est
    une sortie exacte du profil, et son empreinte de resultat est celle de la variante."""
    from . import hgss_movebar, hgss_resident
    bad = []
    for output in contract.outputs:
        t = dict(output.transform)
        if output.kind == "variante" and "code_patch_set" in t and "ui_layer" not in t:
            bad.append(f"{output.name} : un correctif de code exige sa couche visuelle")
        if output.kind != "variante" or "resident_patch_set" not in t:
            continue
        chosen = (hgss_resident.PATCH_SETS.get(t["resident_patch_set"])
                  or hgss_movebar.PATCH_SETS.get(t["resident_patch_set"]))
        if chosen is None:
            continue
        required = dict(chosen.requires)
        if {k: v for k, v in t.items() if k != "resident_patch_set"} != required:
            bad.append(f"{output.name} : le correctif resident exige exactement les options de sa base")
        base = [o for o in contract.outputs if o.kind == "variante" and dict(o.transform) == required]
        if not base or base[0].sha256 != chosen.base_sha256:
            bad.append(f"{output.name} : la base du correctif resident n'est pas une sortie exacte du profil")
        if chosen.result_sha256 != output.sha256:
            bad.append(f"{output.name} : l'empreinte du correctif resident et celle de la variante different")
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
        screens=2, shown="un seul ecran (celui du haut)",
        mechanism="POWCNT1 bit 15, ecrit par le hook 1ScreenHGSS v36 (OneScreen_SetSwap) et par le jeu",
        manual="accord L+R (hook amont, OneScreen_ReadKeys)",
        contexts=("routage par application (amont)", "combat (amont)", "evolution (amont)",
                  "appels du Pokegear (x8, experimental)",
                  "page des attaques : barre sur l'ecran du haut (x9, experimental)")),
    inputs=InputPolicy(physical="boutons natifs ; L et R ensemble reserves a la bascule",
                       touch="ecrans au stylet non couverts (Ruines d'Alpha, Pokeathlon, signature)"),
    base_output_name=BASE_OUTPUT_NAME,
    regions=REGIONS,
    residents=residents,
    markers=(Marker("1ScreenHGSS", find_payload),),
    rules=rules,
    mandatory_tests=("tests.test_adapter", "tests.test_variant", "tests.test_default_variant",
                     "tests.test_hgss_code", "tests.test_hgss_resident", "tests.sim.test_x8_resident_sim",
                     "tests.test_battle_grid_oracle"),
)
