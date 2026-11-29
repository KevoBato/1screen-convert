# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Deux issues distinctes : un refus attendu, ou un echec du moteur."""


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
