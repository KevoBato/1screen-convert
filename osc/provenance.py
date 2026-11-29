# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Module F : d'ou vient une conversion, sans chemin ni secret.

Une donnee indisponible vaut UNKNOWN : un rapport ne devine jamais.

MACRO-04 (defaut J, demontre) : Git n'est interroge que si la racine du moteur porte SON PROPRE depot (.git).
Sans cela, `git status` remontait au premier depot parent et appliquait sa configuration : un dossier
portable copie dans un depot etranger executait la commande `core.fsmonitor` de ce depot. Un dossier portable
(sans .git) lit a la place son fichier de construction BUILD-INFO.json : identifiant de la candidate et
commit de base, etat PACKAGED. Les cles du rapport ne changent pas.
"""

from __future__ import annotations

import json
import pathlib
import platform
import re
import subprocess

from . import __version__

ENGINE_ROOT = pathlib.Path(__file__).resolve().parent.parent
UNKNOWN = "UNKNOWN"
PACKAGED = "PACKAGED"
BUILD_INFO = "BUILD-INFO.json"
GIT_TIMEOUT_SECONDS = 5
_SOURCE_RE = re.compile(r"^[A-Za-z0-9._@+-]{1,96}$")


def _own_repository(root: pathlib.Path) -> bool:
    return (pathlib.Path(root) / ".git").exists()


def _git(root: pathlib.Path, *args) -> str | None:
    if not _own_repository(root):         # jamais un depot parent
        return None
    # --no-optional-locks : lire l'etat du depot ne doit pas ecrire dans son index.
    command = ["git", "--no-optional-locks", "-C", str(root), *args]
    try:
        done = subprocess.run(command, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=GIT_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def build_info(root: pathlib.Path = ENGINE_ROOT) -> dict | None:
    """Fichier de construction d'un dossier portable : lu comme donnee, jamais execute."""
    try:
        data = json.loads((pathlib.Path(root) / BUILD_INFO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    source = data.get("source") if isinstance(data, dict) else None
    return data if isinstance(source, str) and _SOURCE_RE.match(source) else None


def git_commit(root: pathlib.Path = ENGINE_ROOT) -> str:
    if _own_repository(root):
        return _git(root, "rev-parse", "HEAD") or UNKNOWN
    info = build_info(root)
    return info["source"] if info else UNKNOWN


def git_state(root: pathlib.Path = ENGINE_ROOT) -> str:
    """CLEAN ou DIRTY : la liste des fichiers ne quitte pas le depot. PACKAGED pour un dossier portable."""
    if not _own_repository(root):
        return PACKAGED if build_info(root) else UNKNOWN
    status = _git(root, "status", "--porcelain")
    if status is None:
        return UNKNOWN
    return "DIRTY" if status else "CLEAN"


def collect(versions: dict, profile=None, root: pathlib.Path = ENGINE_ROOT) -> dict:
    return {
        "osc_version": __version__,
        "python_version": platform.python_version(),
        "git_commit": git_commit(root),
        "git_state": git_state(root),
        "adapter": profile.adapter if profile else UNKNOWN,
        "adapter_version": versions.get("adapter_version", UNKNOWN),
        "profile_sha256": (profile.source_sha256 if profile else None) or UNKNOWN,
        "upstream_manifest_sha256": versions.get("upstream_manifest_sha256", UNKNOWN),
        "ndspy_version": versions.get("ndspy", UNKNOWN),
    }
