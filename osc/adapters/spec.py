# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Contrat d'extension : ce qu'un adaptateur DECLARE, et que le coeur verifie sans rien savoir du jeu.

Le coeur (identification, registre, pipeline, rapport) ne connait aucune adresse, aucun hook, aucun
format propre a un jeu. Tout cela vit derriere l'adaptateur et se declare ici, en donnees :

    identite       codes de jeu servis, exactement (une famille ou une ressemblance ne suffit jamais)
    options        cles du profil, cles qu'une variante peut changer, catalogue des valeurs
    etapes         ordre des transformations ; chaque sortie d'adaptateur en rend la trace
    ecrans         politique mono-ecran et commandes (information, aucun effet sur le coeur)
    memoire        zones residentes et leur budget, propres a l'adaptateur
    marqueurs      signatures d'une sortie deja convertie (refus de reconversion)
    regles         controles de coherence propres a l'adaptateur (en plus des regles communes)
    tests          modules de tests obligatoires
    statut         synthetique (fixtures seulement) ou reel ; experimental ou non

Un adaptateur sans declaration (`register(nom, fabrique)`) reste accepte tel qu'avant : aucun des
controles ci-dessous ne s'applique a lui. C'est le chemin des tests historiques du moteur.
"""

from __future__ import annotations

import dataclasses
import re
from typing import Callable

GAME_CODE_RE = re.compile(r"^[0-9A-Z]{4}$")
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,40}$")
STAGE_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
SYNTHETIC_TITLE_PREFIX = "OSC-SYNTH"     # titre obligatoire d'une fixture synthetique


class SpecError(Exception):
    """Declaration d'adaptateur incoherente : l'adaptateur n'est pas enregistre."""


@dataclasses.dataclass(frozen=True)
class DisplayPolicy:
    screens: int                     # ecrans natifs du jeu
    shown: str                       # ce que la sortie affiche
    mechanism: str                   # comment l'ecran affiche est choisi
    manual: str                      # commande manuelle, s'il y en a une
    contexts: tuple[str, ...] = ()   # contextes geres automatiquement


@dataclasses.dataclass(frozen=True)
class InputPolicy:
    physical: str                    # boutons
    touch: str                       # ce qui reste tactile


@dataclasses.dataclass(frozen=True)
class MemoryRegion:
    name: str
    start: int
    end: int                         # exclu
    owner: str                       # "amont", "adaptateur" ou "libre"

    @property
    def size(self) -> int:
        return self.end - self.start


@dataclasses.dataclass(frozen=True)
class ResidentModule:
    name: str
    region: str
    start: int
    size: int


@dataclasses.dataclass(frozen=True)
class Marker:
    name: str
    detect: Callable[[bytes], int | None]     # ARM9 -> version de la charge utile, ou None


@dataclasses.dataclass(frozen=True)
class StageTrace:
    stage: str
    sha256: str
    size: int


@dataclasses.dataclass(frozen=True)
class AdapterSpec:
    name: str
    version: str
    game_codes: frozenset[str]
    profile_keys: frozenset[str]             # cles exigees dans le `transform` du profil
    variant_keys: frozenset[str]             # seules cles qu'une variante peut changer
    catalog: Callable[[], dict]              # cle -> valeurs connues (chargement paresseux)
    stages: tuple[str, ...]                  # ordre complet des etapes
    required_stages: tuple[str, ...]         # etapes toujours presentes
    display: DisplayPolicy
    inputs: InputPolicy
    base_output_name: str                    # nom reserve a la sortie propre du profil
    regions: tuple[MemoryRegion, ...] = ()
    residents: Callable[[], tuple] = lambda: ()      # modules residents livres, en ordre
    markers: tuple[Marker, ...] = ()
    rules: Callable | None = None            # regles propres : (contrat) -> [violations]
    mandatory_tests: tuple[str, ...] = ()
    synthetic: bool = False
    experimental: bool = False

    def accepts(self, game_code: str) -> bool:
        return game_code in self.game_codes

    def region(self, name: str) -> MemoryRegion | None:
        return next((r for r in self.regions if r.name == name), None)


def check_spec(spec: AdapterSpec) -> None:
    """Coherence interne d'une declaration ; leve SpecError."""
    if not NAME_RE.match(spec.name):
        raise SpecError(f"nom d'adaptateur invalide : {spec.name!r}")
    if not spec.game_codes or any(not GAME_CODE_RE.match(c) for c in spec.game_codes):
        raise SpecError(f"{spec.name} : codes de jeu exacts exiges")
    if "adapter" not in spec.profile_keys:
        raise SpecError(f"{spec.name} : la cle `adapter` fait partie du profil")
    if not spec.variant_keys or spec.variant_keys & {"adapter"}:
        raise SpecError(f"{spec.name} : une variante ne change jamais l'adaptateur")
    if len(set(spec.stages)) != len(spec.stages) or any(not STAGE_RE.match(s) for s in spec.stages):
        raise SpecError(f"{spec.name} : etapes uniques et nommees exigees")
    if not spec.required_stages or any(s not in spec.stages for s in spec.required_stages):
        raise SpecError(f"{spec.name} : les etapes obligatoires font partie des etapes")
    order = [spec.stages.index(s) for s in spec.required_stages]
    if order != sorted(order):
        raise SpecError(f"{spec.name} : etapes obligatoires dans le desordre")
    if not spec.base_output_name or spec.base_output_name in ("",):
        raise SpecError(f"{spec.name} : nom de sortie de base exige")
    names = [r.name for r in spec.regions]
    if len(set(names)) != len(names):
        raise SpecError(f"{spec.name} : zones memoire en double")
    for r in spec.regions:
        if r.start < 0 or r.end <= r.start or r.owner not in ("amont", "adaptateur", "libre"):
            raise SpecError(f"{spec.name} : zone {r.name} invalide")
    ordered = sorted(spec.regions, key=lambda r: r.start)
    for a, b in zip(ordered, ordered[1:]):
        if b.start < a.end:
            raise SpecError(f"{spec.name} : zones {a.name} et {b.name} se chevauchent")
    if spec.synthetic and not spec.experimental:
        raise SpecError(f"{spec.name} : un adaptateur synthetique est toujours experimental")
    if len({m.name for m in spec.markers}) != len(spec.markers):
        raise SpecError(f"{spec.name} : marqueurs en double")


def check_trace(spec: AdapterSpec, trace: tuple[StageTrace, ...], final_sha256: str) -> list[str]:
    """La trace d'une conversion : etapes de CET adaptateur, dans l'ordre, obligatoires presentes,
    et la derniere empreinte est celle des octets rendus. Rend la liste des ecarts."""
    bad = []
    names = [t.stage for t in trace]
    foreign = [n for n in names if n not in spec.stages]
    if foreign:
        bad.append(f"etapes etrangeres a {spec.name} : {', '.join(foreign)}")
        return bad
    if len(set(names)) != len(names):
        bad.append("etape repetee")
    idx = [spec.stages.index(n) for n in names]
    if idx != sorted(idx):
        bad.append("etapes dans le desordre")
    missing = [s for s in spec.required_stages if s not in names]
    if missing:
        bad.append(f"etapes obligatoires absentes : {', '.join(missing)}")
    if not trace or trace[-1].sha256 != final_sha256:
        bad.append("la derniere etape n'est pas la sortie rendue")
    return bad


def resident_layout(spec: AdapterSpec, modules) -> list[str]:
    """Modules residents : chacun dans une zone `libre` de l'adaptateur, contigus, sans depassement."""
    bad = []
    by_region = {}
    for m in modules:
        region = spec.region(m.region)
        if region is None or region.owner != "libre":
            bad.append(f"{m.name} : zone {m.region} absente ou non libre")
            continue
        by_region.setdefault(region, []).append(m)
    for region, items in by_region.items():
        cursor = region.start
        for m in items:
            if m.start != cursor:
                bad.append(f"{m.name} : pas a la suite dans {region.name}")
            cursor = m.start + m.size
        if cursor > region.end:
            bad.append(f"{region.name} : budget depasse de {cursor - region.end} octets")
    return bad
