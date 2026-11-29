"""Le dump HeartGold autorise (copie privee en lecture seule) : identification et choix. Saute sans OSC_REAL_DUMP.

Aucune conversion ici (elles sont faites et verifiees par outils/reconstruire.ps1 du lot). Le fichier est
seulement lu ; son empreinte est verifiee avant et apres.
"""

import hashlib
import os
import pathlib
import unittest

from osc import service
from osc.app import controller as ctl
from osc.registry import Registry

DUMP = os.environ.get("OSC_REAL_DUMP")
INPUT_SHA = "ee540ea4eff5268e8b7a85bc63db654c627dd82c25ebe921211870646b25356a"


@unittest.skipUnless(DUMP, "OSC_REAL_DUMP absent : copie privee non disponible")
class RealDump(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = pathlib.Path(DUMP)
        cls.before = hashlib.sha256(cls.path.read_bytes()).hexdigest()
        cls.found = service.inspect(cls.path)

    @classmethod
    def tearDownClass(cls):
        assert hashlib.sha256(cls.path.read_bytes()).hexdigest() == cls.before

    def test_heartgold_is_identified(self):
        self.assertEqual(self.before, INPUT_SHA)
        self.assertTrue(self.found.supported)
        self.assertEqual(self.found.profile_id, "IPKF-f0901656")
        self.assertEqual(self.found.game_code, "IPKF")

    def test_x7_is_the_default_and_x8_is_experimental(self):
        self.assertEqual(self.found.default.name, "crossover-x7")
        self.assertFalse(self.found.default.experimental)
        self.assertTrue(self.found.output("crossover-x8").experimental)
        self.assertEqual(len(self.found.outputs), 9)

    def test_no_lab_candidate_is_offered(self):
        self.assertFalse(any(o.name.startswith("LAB-") for o in self.found.outputs))

    def test_the_controller_requires_confirmation_for_x8(self):
        c = ctl.Controller(run_inline=True)
        c.inspection, c.state = self.found, "ROM_OK"
        c.select_output("crossover-x8")
        c.set_directory(self.path.parent)
        self.assertFalse(c.readiness()[0])
        c.select_output("crossover-x7")
        self.assertEqual(c.choice.name, "crossover-x7")
        self.assertIsNotNone(Registry.load())
