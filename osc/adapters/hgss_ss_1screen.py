# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Adaptateur SoulSilver FR (MACRO-07, experimental) : la classe HeartGold reutilisee, bornee a l'etape amont.

Aucune duplication du moteur : la conversion est celle de `Hgss1ScreenAdapter` (enveloppe de
`onescreen.rom.patch`, degradations bloquantes, trace d'etapes). Ce que cette classe AJOUTE :
- refus, avant toute transformation, des cles propres a HeartGold (couche visuelle, ressources, correctifs de
  code, resident x8) et de tout theme autre que `soulsilver` ;
- verification de l'en-tete de la ROM : code de jeu IPGF exige (arret sur version inconnue, meme si le registre
  a deja filtre) ; l'original n'est jamais modifie (les octets recus ne sont pas ecrits) ;
- la trace ne peut contenir que l'etape `upstream_patch` ;
- un seul correctif optionnel, par variante experimentale : `hook_patch_set` (`hgss_hook`), applique a la
  charge utile du hook AVANT injection, donc dans l'etape `upstream_patch`, puis verifie dans la sortie.
"""

from __future__ import annotations

from ..errors import EngineFailure, Refusal
import dataclasses
import hashlib

from . import AdapterOutput, hgss_hook, hgss_movebar, hgss_ss_spec
from .spec import StageTrace
from .hgss_1screen import Hgss1ScreenAdapter, _load

NAME = hgss_ss_spec.NAME
VERSION = hgss_ss_spec.VERSION
SPEC = hgss_ss_spec.SPEC
GAME_CODE_OFFSET = 0x0C       # en-tete Nintendo DS : code de jeu sur 4 octets ASCII


def game_code(data: bytes) -> str | None:
    if len(data) < GAME_CODE_OFFSET + 4:
        return None
    raw = data[GAME_CODE_OFFSET:GAME_CODE_OFFSET + 4]
    return raw.decode("ascii") if all(0x30 <= b <= 0x5A for b in raw) else None


class HgssSs1ScreenAdapter(Hgss1ScreenAdapter):
    name = NAME

    def preflight(self, transform: dict) -> dict:
        hg_only = sorted(k for k in transform if k in hgss_ss_spec.HG_ONLY_KEYS)
        if hg_only:
            raise Refusal("PROFILE_OPTION_INVALID",
                          f"Options propres a HeartGold refusees pour SoulSilver : {', '.join(hg_only)}.",
                          field=hg_only[0])
        if transform.get("theme") != hgss_ss_spec.THEME:
            raise Refusal("PROFILE_OPTION_INVALID",
                          f"SoulSilver utilise le theme {hgss_ss_spec.THEME!r} de l'amont.", field="theme")
        bar = transform.get("move_bar_set")
        if bar is not None and (bar not in hgss_movebar.SS_PATCH_SETS or "hook_patch_set" in transform):
            raise Refusal("PROFILE_OPTION_INVALID", f"Barre des attaques inconnue ou combinee : {bar!r}.",
                          field="move_bar_set")
        hook = transform.get("hook_patch_set")
        if hook is not None and hook not in hgss_hook.PATCH_SETS:
            raise Refusal("PROFILE_OPTION_INVALID", f"Correctif de la charge utile inconnu : {hook!r}.",
                          field="hook_patch_set")
        versions = super().preflight(transform)
        if hook is not None:
            payload, meta = _load()[1].load_payload()
            chosen = hgss_hook.PATCH_SETS[hook]
            if meta.get("payload_version") != chosen.payload_version:
                raise Refusal("ENGINE_VERSION_MISMATCH", "Charge utile : version inattendue pour ce correctif.",
                              field="hook_patch_set")
            try:
                hgss_hook.patched_payload(payload, chosen)
            except hgss_hook.HookPatchError as exc:
                raise Refusal(exc.code, exc.message) from exc
            versions["hook_patch_set"] = hook
        if bar is not None:
            versions["move_bar_set"] = bar
        versions["adapter_version"] = VERSION
        versions["adapter"] = NAME
        return versions

    def convert(self, data: bytes, transform: dict) -> AdapterOutput:
        code = game_code(data)
        if code not in hgss_ss_spec.GAME_CODES:
            raise Refusal("GAME_UNKNOWN",
                          f"Code de jeu {code or 'illisible'} : cet adaptateur ne sert que "
                          f"{', '.join(sorted(hgss_ss_spec.GAME_CODES))}.")
        if any(k in transform for k in hgss_ss_spec.HG_ONLY_KEYS):
            raise EngineFailure("ADAPTER_FAILED", "Option propre a HeartGold dans une conversion SoulSilver.")
        hook = transform.get("hook_patch_set")
        chosen = None if hook is None else hgss_hook.PATCH_SETS.get(hook)
        if hook is not None and chosen is None:
            raise EngineFailure("ADAPTER_FAILED", f"Correctif de la charge utile inconnu : {hook!r}.")
        if chosen is None:
            out = super().convert(data, transform)
        else:
            with hgss_hook.applied(_load()[1], chosen):
                out = super().convert(data, transform)
            try:
                hgss_hook.verify(out.data, chosen)
            except hgss_hook.HookPatchError as exc:
                raise Refusal(exc.code, exc.message) from exc
        if [s.stage for s in out.stages] != ["upstream_patch"]:
            raise EngineFailure("ADAPTER_FAILED", "Etape inattendue dans une conversion SoulSilver.")
        bar = transform.get("move_bar_set")
        if bar is None:
            return out
        chosen = hgss_movebar.SS_PATCH_SETS.get(bar)
        if chosen is None:
            raise EngineFailure("ADAPTER_FAILED", f"Barre des attaques inconnue : {bar!r}.")
        try:
            data = hgss_movebar.apply(out.data, chosen)
        except hgss_movebar.MoveBarError as exc:
            raise Refusal(exc.code, exc.message) from exc
        except (ValueError, KeyError, IndexError) as exc:
            raise EngineFailure("ADAPTER_FAILED", f"Barre des attaques : {type(exc).__name__}.") from exc
        trace = StageTrace("move_bar", hashlib.sha256(data).hexdigest(), len(data))
        return dataclasses.replace(out, data=data, log=out.log + ("  Move bar : top of the main arena",),
                                   stages=out.stages + (trace,))
