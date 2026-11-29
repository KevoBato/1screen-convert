# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Module D : une strategie de transformation par famille de jeux, et le registre des adaptateurs.

Un adaptateur n'ecrit aucun fichier. Il recoit des octets, rend des octets, et
decrit ce qu'il a fait. Ajouter une famille revient a ajouter un adaptateur et
ses profils, sans toucher au pipeline.

Deux facons d'enregistrer un adaptateur :
- `register_spec(spec, fabrique)` : adaptateur DECLARE (`spec.AdapterSpec`). Le coeur verifie alors son
  code de jeu, ses cles, l'ordre de ses etapes et ses zones residentes ;
- `register(nom, fabrique)` : forme historique, sans declaration ; aucun controle supplementaire.
Un nom ou un code de jeu ne peut appartenir qu'a un seul adaptateur declare : aucune ambiguite.
Les adaptateurs synthetiques (fixtures) ne sont jamais dans le catalogue par defaut.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol

from .spec import AdapterSpec, SpecError, StageTrace, check_spec


@dataclass(frozen=True)
class AdapterOutput:
    data: bytes
    log: tuple[str, ...]
    degradations: tuple[str, ...]
    stages: tuple[StageTrace, ...] = ()     # trace des etapes, exigee des adaptateurs declares


class Adapter(Protocol):
    name: str

    def preflight(self, transform: dict) -> dict:
        """Verifie versions et options, et les rend. Ne touche pas a la ROM."""

    def convert(self, data: bytes, transform: dict) -> AdapterOutput:
        """Rend l'image convertie. Leve EngineFailure en cas d'echec."""


def _hgss_1screen() -> Adapter:
    from .hgss_1screen import Hgss1ScreenAdapter
    return Hgss1ScreenAdapter()


def _hgss_ss_1screen() -> Adapter:
    from .hgss_ss_1screen import HgssSs1ScreenAdapter
    return HgssSs1ScreenAdapter()


_FACTORIES: dict[str, Callable[[], Adapter]] = {}      # forme historique, sans declaration
_SPECS: dict[str, AdapterSpec] = {}
_SPEC_FACTORIES: dict[str, Callable[[], Adapter]] = {}
_BUILTINS_LOADED = False
BUILTIN = ("hgss_1screen",)
# Livres mais EXPERIMENTAUX : enregistres pour que leurs profils soient coherents, absents du catalogue standard
# (`specs()`), et jamais utilises sans demande explicite (registre, contrat et pipeline : garde G1).
EXPERIMENTAL_BUILTIN = ("hgss_ss_1screen",)


def _builtins() -> None:
    """Le catalogue par defaut : les adaptateurs reels livres avec le moteur, et eux seuls."""
    global _BUILTINS_LOADED
    if _BUILTINS_LOADED:
        return
    _BUILTINS_LOADED = True
    from . import hgss_spec, hgss_ss_spec
    register_spec(hgss_spec.SPEC, _hgss_1screen)
    register_spec(hgss_ss_spec.SPEC, _hgss_ss_1screen)


def register_spec(spec: AdapterSpec, factory: Callable[[], Adapter]) -> None:
    _builtins()
    check_spec(spec)
    if spec.name in _SPECS or spec.name in _FACTORIES:
        raise SpecError(f"adaptateur deja enregistre : {spec.name}")
    for other in _SPECS.values():
        shared = spec.game_codes & other.game_codes
        if shared:
            raise SpecError(f"{spec.name} et {other.name} revendiquent {', '.join(sorted(shared))}")
        if spec.base_output_name == other.base_output_name:
            raise SpecError(f"{spec.name} et {other.name} : meme nom de sortie de base")
    _SPECS[spec.name] = spec
    _SPEC_FACTORIES[spec.name] = factory


def unregister_spec(name: str) -> None:
    _builtins()
    if name in BUILTIN or name in EXPERIMENTAL_BUILTIN:
        raise SpecError("un adaptateur livre ne se retire pas")
    _SPECS.pop(name, None)
    _SPEC_FACTORIES.pop(name, None)


def register(name: str, factory: Callable[[], Adapter]) -> None:
    _builtins()
    if name in _SPECS:
        raise SpecError(f"{name} est un adaptateur declare : il ne se remplace pas")
    _FACTORIES[name] = factory


def unregister(name: str) -> None:
    _FACTORIES.pop(name, None)


def spec_for(name: str) -> AdapterSpec | None:
    _builtins()
    return _SPECS.get(name)


def specs(include_synthetic: bool = False, include_experimental: bool = False) -> tuple[AdapterSpec, ...]:
    """Le catalogue STANDARD par defaut : ni fixtures synthetiques, ni adaptateurs reels experimentaux."""
    _builtins()
    return tuple(s for s in _SPECS.values()
                 if (include_synthetic if s.synthetic else (include_experimental or not s.experimental)))


def for_game_code(game_code: str) -> AdapterSpec | None:
    """L'unique adaptateur declare qui sert ce code, ou aucun."""
    found = [s for s in specs(include_synthetic=True, include_experimental=True) if s.accepts(game_code)]
    return found[0] if len(found) == 1 else None


def markers():
    """Signatures de sortie de tous les adaptateurs declares, pour l'identification."""
    return tuple(m for s in specs(include_synthetic=True, include_experimental=True) for m in s.markers)


def get_adapter(name: str) -> Adapter | None:
    _builtins()
    factory = _SPEC_FACTORIES.get(name) or _FACTORIES.get(name)
    return factory() if factory else None
