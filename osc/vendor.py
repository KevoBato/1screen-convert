# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Controle de la copie amont : elle doit rester identique a son manifeste."""

from __future__ import annotations

import hashlib
import pathlib

from .errors import Refusal

VENDOR_ROOT = pathlib.Path(__file__).resolve().parent.parent / "third_party" / "1screenhgss"
MANIFEST = "MANIFEST.sha256"
UPSTREAM_COMMIT = "67b725ab7bf9a8b5b2475c6bc992f63119bef8c8"


def manifest_sha256(root: pathlib.Path = VENDOR_ROOT) -> str:
    return hashlib.sha256((root / MANIFEST).read_bytes()).hexdigest()


def verify(root: pathlib.Path = VENDOR_ROOT) -> None:
    manifest = root / MANIFEST
    if not manifest.is_file():
        # MACRO-04 : le nom seul ; ce message va dans les rapports, qui ne citent aucun chemin absolu.
        raise Refusal("VENDOR_ALTERED", f"Manifeste amont absent : {MANIFEST}")
    expected = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest, _, name = line.partition("  ")
        expected[name] = digest
    for name, digest in expected.items():
        path = root / name
        if not path.is_file():
            raise Refusal("VENDOR_ALTERED", f"Fichier amont absent : {name}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise Refusal("VENDOR_ALTERED", f"Fichier amont modifie : {name}")
    code = root / "onescreen"
    extra = [path for path in code.rglob("*.py")
             if path.relative_to(root).as_posix() not in expected]
    if extra:
        raise Refusal("VENDOR_ALTERED", f"Fichier amont ajoute : {extra[0].name}")
