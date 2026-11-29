"""Outils communs des tests multi-jeux : adaptateur synthetique installe le temps d'un test."""

from __future__ import annotations

import pathlib
import tempfile
import unittest

from osc import pipeline
from osc.adapters import synthetic_demo as synth
from osc.registry import Registry

PROFILES = pathlib.Path(__file__).resolve().parent / "profiles"
SHIPPED = Registry.load
FIXTURE_SHA = "a39d4af884d3a0c5a63932a2b6c87952e06b800ab51fb262d45b79c39d2b5b0e"
OUTPUTS = {None: "b3d315bbed1106f36987149a7b629e734306a1b58deb804d3899e8c9fda17a4f",
           "synth-beta": "9cac27954cfe3a633f9939f0cac6ca2cf7aa527c937d0ead013d32b2202cc35c",
           "synth-resident": "1a2fe0daf457457b4111427c8ab260634ae495681da6de6e905a8d5d3c0539dd"}


class SyntheticCase(unittest.TestCase):
    """Installe l'adaptateur synthetique, ecrit la fixture dans un dossier jetable."""

    def setUp(self):
        self.addCleanup(synth.install())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        self.out = self.tmp / "out"
        self.fixture = self.tmp / "fixture.nds"
        self.fixture.write_bytes(synth.build_fixture())
        self.registry = Registry.load(PROFILES, allow_synthetic=True)

    def convert(self, variant=None, experimental=True, registry=None, source=None, name="sortie.nds"):
        job = pipeline.Conversion(input_path=source or self.fixture, output_path=self.out / name)
        pipeline.convert(job, registry or self.registry, output_root=self.out,
                         allow_experimental=experimental, variant=variant)
        return job

    def leftovers(self):
        return sorted(p.name for p in self.out.rglob("*")) if self.out.exists() else []
