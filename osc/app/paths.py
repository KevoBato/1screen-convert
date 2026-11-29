# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Dossiers locaux de l'application (MACRO-04) : un seul dossier de donnees, choisi par le lanceur.

`OSC_DATA_DIR` (pose par le lanceur portable : `donnees-locales/` a cote de lui), sinon `donnees-locales/` a la
racine du moteur. Les preferences et les rapports de l'application y vont tous les deux : un seul dossier a
sauvegarder, a conserver lors d'une mise a jour ou a effacer. Le CLI garde ses propres dossiers (out/, reports/).
"""

from __future__ import annotations

import os
import pathlib

from ..pipeline import ENGINE_ROOT

REPORTS = "rapports"


def data_dir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("OSC_DATA_DIR") or ENGINE_ROOT / "donnees-locales")


def reports_dir() -> pathlib.Path:
    return data_dir() / REPORTS
