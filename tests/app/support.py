"""Outils des tests de l'application : fixture synthetique, registre de test, dossiers jetables Unicode."""

from __future__ import annotations

import hashlib
import pathlib
import tempfile
import unittest

from osc.adapters import synthetic_demo as synth
from osc.registry import Registry

PROFILES = pathlib.Path(__file__).resolve().parents[1] / "multi" / "profiles"


def sha(path) -> str:
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def synthetic_registry():
    return Registry.load(PROFILES, allow_synthetic=True)


class AppCase(unittest.TestCase):
    """Adaptateur synthetique installe, fixture dans un dossier jetable au nom avec espaces et Unicode."""

    def setUp(self):
        self.addCleanup(synth.install())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        self.src_dir = self.tmp / "Mes jeux à moi"
        self.src_dir.mkdir()
        self.rom = self.src_dir / "fixture de test é.nds"
        self.rom.write_bytes(synth.build_fixture())
        self.dest = self.tmp / "Sorties ünicode 漢字"
        self.dest.mkdir()
        self.reports = self.tmp / "rapports"
        self.save = self.src_dir / "fixture de test é.sav"
        self.save.write_bytes(b"\x5a" * 512)
        self.rom_sha, self.save_sha = sha(self.rom), sha(self.save)

    def nds_in_dest(self):
        return sorted(p.name for p in self.dest.iterdir())

    def assertOriginalsIntact(self):
        self.assertEqual(sha(self.rom), self.rom_sha)
        self.assertEqual(sha(self.save), self.save_sha)
