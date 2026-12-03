# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Adaptateur HeartGold/SoulSilver : enveloppe `onescreen.rom.patch` sans le modifier.

L'amont signale ses degradations par de simples lignes de journal et produit
quand meme un build. Ici, elles deviennent bloquantes sauf si le profil les admet.
"""

from __future__ import annotations

import contextlib
import importlib.metadata
import re
import struct
import sys

from .. import resources, ui, vendor
from ..errors import EngineFailure, Refusal, describe_exception, scrub_paths
import hashlib

from . import AdapterOutput, hgss_code, hgss_movebar, hgss_resident, hgss_resources, hgss_spec
from .spec import StageTrace

NAME = hgss_spec.NAME
VERSION = hgss_spec.VERSION
SPEC = hgss_spec.SPEC

DEGRADATIONS = (
    ("template", re.compile(r"template not found")),
    ("intro", re.compile(r"scenes not found")),
    ("touch_lists", re.compile(r"keep the touch screen")),
    ("labels", re.compile(r"NOT BUILT")),
    ("app", re.compile(r"CODE DOES NOT MATCH")),
    ("battle_menus", re.compile(r"left to the touch screen")),
    ("x_menu", re.compile(r"NOT found")),
    ("no_hook", re.compile(r"skipped \(--no-hook\)")),
)


def _load():
    root = str(vendor.VENDOR_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    import onescreen
    from onescreen import labels, rom, themes
    return onescreen, rom, labels, themes


def find_degradations(lines) -> tuple[str, ...]:
    found = []
    for line in lines:
        found += [name for name, pattern in DEGRADATIONS
                  if pattern.search(line) and name not in found]
    return tuple(found)


class Hgss1ScreenAdapter:
    name = NAME

    def preflight(self, transform: dict) -> dict:
        vendor.verify()
        try:
            onescreen, rom, _labels, themes = _load()
            ndspy_version = importlib.metadata.version("ndspy")
        except ImportError as exc:
            raise EngineFailure("DEPENDENCY_MISSING",
                                f"Dependance indisponible : {exc.name or 'inconnue'}.") from exc
        versions = {
            "adapter_version": VERSION,
            "upstream": onescreen.__version__,
            "upstream_commit": vendor.UPSTREAM_COMMIT,
            "upstream_manifest_sha256": vendor.manifest_sha256(),
            "payload": rom.load_payload()[1]["payload_version"],
            "ndspy": ndspy_version,
        }
        for label, key, want, got in (
                ("1ScreenHGSS", "upstream_version", transform.get("upstream_version"),
                 versions["upstream"]),
                ("charge utile", "payload_version", transform.get("payload_version"),
                 versions["payload"]),
                ("ndspy", "ndspy_version", transform.get("ndspy_version"),
                 versions["ndspy"])):
            if want != got:
                raise Refusal("ENGINE_VERSION_MISMATCH",
                              f"Version de {label} : {got}, le profil exige {want}.",
                              field=key)
        if transform.get("theme") not in themes.THEMES:
            raise Refusal("PROFILE_OPTION_INVALID",
                          f"Theme inconnu : {transform.get('theme')!r}.")
        if not isinstance(transform.get("auto_battle"), bool):
            raise Refusal("PROFILE_OPTION_INVALID", "`auto_battle` doit etre un booleen.")
        layer = transform.get("ui_layer")
        if layer is not None:
            if ui.get_layer(layer) is None:
                raise Refusal("PROFILE_OPTION_INVALID", f"Couche inconnue : {layer!r}.")
            versions["ui_layer"] = layer
        resource_set = transform.get("resource_set")
        if resource_set is not None:
            if resource_set not in hgss_resources.RESOURCE_SETS:
                raise Refusal("PROFILE_OPTION_INVALID",
                              f"Jeu de ressources inconnu : {resource_set!r}.")
            versions["resource_set"] = resource_set
        code_patch_set = transform.get("code_patch_set")
        if code_patch_set is not None:
            if code_patch_set not in hgss_code.PATCH_SETS:
                raise Refusal("PROFILE_OPTION_INVALID",
                              f"Correctif de code inconnu : {code_patch_set!r}.")
            if layer is None:
                raise Refusal("PROFILE_OPTION_INVALID",
                              "Un correctif de code exige sa couche visuelle.")
            versions["code_patch_set"] = code_patch_set
        resident_patch_set = transform.get("resident_patch_set")
        if resident_patch_set in hgss_movebar.PATCH_SETS:
            try:
                hgss_movebar.check_options(transform, hgss_movebar.PATCH_SETS[resident_patch_set])
            except hgss_movebar.MoveBarError as exc:
                raise Refusal(exc.code, exc.message) from exc
            versions["resident_patch_set"] = resident_patch_set
        elif resident_patch_set is not None:
            chosen = hgss_resident.PATCH_SETS.get(resident_patch_set)
            if chosen is None:
                raise Refusal("PROFILE_OPTION_INVALID",
                              f"Correctif resident inconnu : {resident_patch_set!r}.")
            try:
                hgss_resident.check_options(transform, chosen)
                hgss_resident.load_blob(chosen)
                payload, meta = rom.load_payload()
                hgss_resident.check_hook(payload, meta, rom.inject.CONFIG_FIELDS, chosen)
            except hgss_resident.ResidentPatchError as exc:
                raise Refusal(exc.code, exc.message) from exc
            versions["resident_patch_set"] = resident_patch_set
        return versions

    @staticmethod
    def _code_patch(transform: dict):
        name = transform.get("code_patch_set")
        if name is None:
            return None
        chosen = hgss_code.PATCH_SETS.get(name)
        if chosen is None or transform.get("ui_layer") is None:
            raise EngineFailure("ADAPTER_FAILED", f"Correctif de code inutilisable : {name!r}.")
        return chosen

    @classmethod
    def _patch(cls, rom, labels, themes, data: bytes, log, transform: dict) -> bytes:
        chosen = cls._code_patch(transform)
        name = transform.get("ui_layer")
        if name is None:
            return rom.patch(data, log=log, auto_battle=transform["auto_battle"],
                             theme=transform["theme"])
        layer = ui.get_layer(name)
        if layer is None:
            raise EngineFailure("ADAPTER_FAILED", f"Couche inconnue : {name!r}.")
        code = contextlib.nullcontext() if chosen is None else hgss_code.applied(rom, labels, chosen)
        with layer.applied(labels, themes) as theme, code:
            out = rom.patch(data, log=log, auto_battle=transform["auto_battle"], theme=theme)
        if chosen is not None:
            hgss_code.verify(out, chosen)
        return out

    @staticmethod
    def _apply_resources(out: bytes, log, transform: dict) -> bytes:
        name = transform.get("resource_set")
        if name is None:
            return out
        chosen = hgss_resources.RESOURCE_SETS.get(name)
        if chosen is None:
            raise EngineFailure("ADAPTER_FAILED", f"Jeu de ressources inconnu : {name!r}.")
        try:
            patched, changes = resources.apply(out, chosen)
        except resources.ResourceError as exc:
            raise Refusal(exc.code, exc.message) from exc
        for index, before, after in changes:
            log(f"  Resource : {chosen.path} #{index}, {before} -> {after} bytes, in place")
        return patched

    @staticmethod
    def _apply_resident(out: bytes, log, transform: dict) -> bytes:
        """En dernier : le bloc ne s'ajoute qu'a une sortie de base d'empreinte exacte."""
        name = transform.get("resident_patch_set")
        if name is None:
            return out
        if name in hgss_movebar.PATCH_SETS:                  # barre des attaques (RAM, construite depuis la ROM)
            try:
                patched = hgss_movebar.apply(out, hgss_movebar.PATCH_SETS[name])
            except hgss_movebar.MoveBarError as exc:
                raise Refusal(exc.code, exc.message) from exc
            except (ValueError, KeyError, IndexError, struct.error) as exc:
                raise EngineFailure("ADAPTER_FAILED", f"Barre des attaques : {type(exc).__name__}.") from exc
            log(f"  Move bar : {name}, top of the main arena, main loop and IRQ handler hooked")
            return patched
        chosen = hgss_resident.PATCH_SETS.get(name)
        if chosen is None:
            raise EngineFailure("ADAPTER_FAILED", f"Correctif resident inconnu : {name!r}.")
        try:
            patched = hgss_resident.apply(out, chosen)
        except hgss_resident.ResidentPatchError as exc:
            raise Refusal(exc.code, exc.message) from exc
        except (ValueError, KeyError, IndexError, struct.error) as exc:
            raise EngineFailure("ADAPTER_FAILED",
                                f"Correctif resident : {type(exc).__name__}.") from exc
        log(f"  Resident : {name}, {chosen.blob_size} bytes at {chosen.load_addr:#010x}, "
            f"main loop {chosen.main_loop_site:#010x} -> {chosen.load_addr:#010x}")
        return patched

    def convert(self, data: bytes, transform: dict) -> AdapterOutput:
        _onescreen, rom, labels, themes = _load()
        lines = []
        try:
            out = self._patch(rom, labels, themes, data, lines.append, transform)
        except EngineFailure:
            raise
        except hgss_code.CodePatchError as exc:
            raise Refusal(exc.code, exc.message) from exc
        except (SystemExit, ValueError, KeyError, IndexError, struct.error,
                labels.LabelError) as exc:
            # L'amont signale aussi ses refus par SystemExit.
            raise EngineFailure("ADAPTER_FAILED",
                                f"1ScreenHGSS a echoue : {scrub_paths(exc)}", log=lines, detail=describe_exception(exc)) from exc
        except Exception as exc:
            # Non prevu par l'amont : son texte est repris sans chemin (rc.5), avec la derniere ligne de pile.
            raise EngineFailure("ADAPTER_CRASHED",
                                f"Erreur inattendue dans 1ScreenHGSS : {describe_exception(exc)}.",
                                log=lines, detail=describe_exception(exc)) from exc
        stages = [_trace("upstream_patch", out)]
        out = self._apply_resources(out, lines.append, transform)       # sans la cle : inchange
        if transform.get("resource_set") is not None:
            stages.append(_trace("resources", out))
        out = self._apply_resident(out, lines.append, transform)        # sans la cle : inchange
        if transform.get("resident_patch_set") is not None:
            stages.append(_trace("resident", out))
        return AdapterOutput(bytes(out), tuple(lines), find_degradations(lines), tuple(stages))


def _trace(stage: str, data: bytes) -> StageTrace:
    """Empreinte intermediaire : ce que l'etape a rendu, avant l'etape suivante."""
    return StageTrace(stage, hashlib.sha256(data).hexdigest(), len(data))
