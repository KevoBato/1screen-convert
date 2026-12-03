# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Deux issues distinctes : un refus attendu, ou un echec du moteur."""

import os
import re
import traceback

# rc.5 : une erreur imprevue garde son type, son message et sa derniere ligne de pile, mais jamais un chemin
# (dossier personnel, nom d'utilisateur) : un testeur peut copier le detail dans un rapport public.
_PATHS = (
    re.compile(r"""[A-Za-z]:[\\/][^\s'"<>|]*"""),                      # C:\... ou D:/...
    re.compile(r"""\\\\[^\s'"<>|]+"""),                                # \\serveur\partage
    re.compile(r"""(?<![\w.])~?/(?:[^\s/'"<>|]+/)+[^\s'"<>|]*"""),     # /home/... ~/...
)
DETAIL_LIMIT = 240


def scrub_paths(text) -> str:
    """Le texte, chaque chemin remplace par <chemin>, caracteres non imprimables remplaces, borne en longueur."""
    text = str(text)
    for rx in _PATHS:
        text = rx.sub("<chemin>", text)
    text = "".join(ch if ch.isprintable() else " " for ch in text).strip()
    return text[:DETAIL_LIMIT]


def describe_exception(exc: BaseException) -> str:
    """« Type: message (fichier.py:ligne fonction) », sans chemin : assez pour aider a distance."""
    kind = type(exc).__name__
    message = scrub_paths(exc)
    frames = traceback.extract_tb(exc.__traceback__) if exc.__traceback__ is not None else []
    where = ""
    if frames:
        last = frames[-1]
        where = f" ({os.path.basename(last.filename)}:{last.lineno} {last.name})"
    return scrub_paths(f"{kind}: {message}{where}" if message else f"{kind}{where}")


class Refusal(Exception):
    """Le moteur refuse d'agir. Rien n'a ete produit."""

    def __init__(self, code: str, message: str, **details):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


class EngineFailure(Exception):
    """Une etape a echoue apres le debut du travail. Ce qui avait ete publie est retire."""

    def __init__(self, code: str, message: str, **details):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


class RegistryError(Exception):
    """Un profil est invalide : le registre entier est refuse."""
