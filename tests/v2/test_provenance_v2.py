"""Provenance V2 (defaut J) : aucun `git` n'est lance hors d'un depot propre au moteur ; un dossier portable lit
son BUILD-INFO.json comme donnee. Verifie par mock : aucun depot etranger n'est construit par ces tests."""

import json
import pathlib
import tempfile
import unittest
from unittest import mock

from osc import provenance


def no_process(*_a, **_k):
    raise AssertionError("aucun processus ne doit etre lance")


class OutsideItsRepository(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name) / "1Screen-Convert-V2" / "moteur"
        self.root.mkdir(parents=True)

    def test_no_git_process_without_its_own_dot_git(self):
        with mock.patch("osc.provenance.subprocess.run", no_process):
            self.assertEqual(provenance.git_commit(self.root), provenance.UNKNOWN)
            self.assertEqual(provenance.git_state(self.root), provenance.UNKNOWN)
            provenance.collect({}, root=self.root)

    def test_a_package_reads_its_build_info(self):
        (self.root / "BUILD-INFO.json").write_text(json.dumps({"source": "OSC-V2-CANDIDATE-M04.1@074ef7c92ec0"}),
                                                   encoding="utf-8")
        with mock.patch("osc.provenance.subprocess.run", no_process):
            data = provenance.collect({}, root=self.root)
        self.assertEqual(data["git_commit"], "OSC-V2-CANDIDATE-M04.1@074ef7c92ec0")
        self.assertEqual(data["git_state"], provenance.PACKAGED)

    def test_a_malformed_build_info_is_unknown(self):
        for content in ("{pas du json", '{"source": "a b; rm"}', '{"source": 3}', "[1]", '{"source": "' + "x" * 97 + '"}'):
            (self.root / "BUILD-INFO.json").write_text(content, encoding="utf-8")
            with mock.patch("osc.provenance.subprocess.run", no_process):
                self.assertEqual(provenance.git_commit(self.root), provenance.UNKNOWN, content)
                self.assertEqual(provenance.git_state(self.root), provenance.UNKNOWN, content)

    def test_with_its_own_repository_git_is_still_asked(self):
        (self.root / ".git").mkdir()
        calls = []

        def fake(command, **_k):
            calls.append(command)
            raise FileNotFoundError("git")
        with mock.patch("osc.provenance.subprocess.run", fake):
            self.assertEqual(provenance.git_commit(self.root), provenance.UNKNOWN)
        self.assertEqual(calls[0][:4], ["git", "--no-optional-locks", "-C", str(self.root)])


if __name__ == "__main__":
    unittest.main()
