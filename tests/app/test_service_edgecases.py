"""Cas limites du service (OSC-V2-FINALIZATION-MACRO, phase G) : entrees invalides, chemin tres long, annulation
avant le depart, nom de sortie pris par un dossier. Fixture synthetique seulement, jamais une ROM."""

import os
import pathlib
import threading

from osc import service
from osc.adapters import synthetic_demo as synth
from osc.errors import Refusal

from .support import AppCase, sha, synthetic_registry


class Inputs(AppCase):
    def code(self, path):
        try:
            found = service.inspect(path, synthetic_registry(), include_synthetic=True)
        except Refusal as refusal:
            return refusal.code
        self.assertFalse(found.supported)
        return found.code

    def test_an_empty_file_is_not_a_rom(self):
        empty = self.src_dir / "vide.nds"
        empty.write_bytes(b"")
        self.assertEqual(self.code(empty), "NOT_A_ROM")

    def test_a_folder_is_not_an_input(self):
        self.assertEqual(self.code(self.src_dir), "INPUT_NOT_A_FILE")

    def test_a_missing_file_is_reported(self):
        self.assertEqual(self.code(self.src_dir / "absent.nds"), "INPUT_NOT_FOUND")

    def test_truncated_corrupted_or_random_data_is_invalid(self):
        bad = bytearray(synth.build_fixture())
        bad[0x15E] ^= 0xFF
        for name, data in (("tronque.nds", synth.build_fixture()[:0x3000]), ("crc.nds", bytes(bad)),
                           ("aleatoire.nds", os.urandom(0x8000))):
            with self.subTest(name=name):
                path = self.src_dir / name
                path.write_bytes(data)
                self.assertEqual(self.code(path), "ROM_INVALID")


class Outputs(AppCase):
    def convert(self, directory, name, cancel=None):
        found = service.inspect(self.rom, synthetic_registry(), include_synthetic=True)
        return service.run(found, "synth-beta", directory, name, experimental_confirmed=True,
                           registry=synthetic_registry(), cancel=cancel, reports_root=self.reports)

    def test_a_path_longer_than_260_characters_converts_cleanly(self):
        deep = self.dest
        while len(str(deep)) < 270:
            deep = deep / ("dossier-long-" + "x" * 20)
        deep.mkdir(parents=True)
        result = self.convert(deep, "sortie.nds")
        self.assertTrue(result.ok, result.code)
        self.assertEqual(sorted(p.name for p in deep.iterdir()), ["sortie.nds"])

    def test_a_name_taken_by_a_folder_is_refused(self):
        (self.dest / "pris.nds").mkdir()
        result = self.convert(self.dest, "pris.nds")
        self.assertFalse(result.ok)
        self.assertEqual(result.code, "OUTPUT_EXISTS")

    def test_a_cancel_requested_before_the_start_publishes_nothing(self):
        before = sha(self.rom)
        stop = threading.Event()
        stop.set()
        result = self.convert(self.dest, "annulee.nds", cancel=stop)
        self.assertFalse(result.ok)
        self.assertEqual(result.code, "INTERRUPTED")
        self.assertEqual(list(self.dest.iterdir()), [])
        self.assertEqual(sha(self.rom), before)

    def test_the_input_folder_with_the_input_name_never_overwrites_it(self):
        before = sha(self.rom)
        result = self.convert(self.rom.parent, self.rom.name)
        self.assertFalse(result.ok)
        self.assertEqual(result.code, "OUTPUT_IS_INPUT")
        self.assertEqual(sha(self.rom), before)


if __name__ == "__main__":
    import unittest
    unittest.main()
