# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Preferences locales NON sensibles : jamais un chemin, jamais une empreinte, jamais un nom de fichier.

Seules deux cles existent : `journal_detaille` (booleen) et `derniere_sortie` (nom de sortie, par exemple
`crossover-x7`). Toute autre cle, ou valeur hors format, est ignoree a la lecture et refusee a l'ecriture.
Ecriture atomique (temporaire puis remplacement) dans le dossier local de l'application.

MACRO-04 : temporaire au nom unique (deux fenetres ouvertes ne se genent pas), retire si l'ecriture echoue.
Une erreur d'ecriture (dossier en lecture seule) leve OSError ; l'appelant la signale sans s'arreter.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import uuid

ALLOWED = {"journal_detaille": bool, "derniere_sortie": str}
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
FILE = "preferences.json"


def _valid(key, value) -> bool:
    kind = ALLOWED.get(key)
    if kind is None or not isinstance(value, kind):
        return False
    return kind is bool or bool(NAME_RE.match(value))


class Preferences:
    def __init__(self, directory: pathlib.Path):
        self.directory = pathlib.Path(directory)
        self.values = {}
        path = self.directory / FILE
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        if isinstance(raw, dict):
            self.values = {k: v for k, v in raw.items() if _valid(k, v)}

    def get(self, key, default=None):
        return self.values.get(key, default)

    def update(self, **changes) -> None:
        for key, value in changes.items():
            if not _valid(key, value):
                raise ValueError(f"preference refusee : {key}")
        values = {**self.values, **changes}
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = self.directory / f".{FILE}.{uuid.uuid4().hex}.tmp"
        try:
            tmp.write_text(json.dumps(values, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.directory / FILE)
        finally:
            tmp.unlink(missing_ok=True)
        self.values = values
