"""Compatibilite du CLI et du registre de compatibilite (E) apres l'extraction du coeur generique."""

import contextlib
import io
import unittest

from osc import cli, compat
from osc.adapters import synthetic_demo as synth
from osc.registry import Registry

from .support import PROFILES, SyntheticCase

# Sortie de `osc profiles` sur le catalogue livre, inchangee depuis le moteur 074ef7c.
PROFILES_GOLDEN = """\
PARTIALLY_SUPPORTED  IPKF-f0901656            Pokemon Version Or HeartGold (France)
                     crossover-x7             par defaut
PARTIALLY_SUPPORTED  1screenhgss-historique   sortie historique, sur demande
"""


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(list(argv))
    return code, out.getvalue()


class Commands(unittest.TestCase):
    def test_the_historical_commands_are_all_there(self):
        parser = cli.build_parser()
        names = set(parser._subparsers._group_actions[0].choices)
        self.assertEqual(names, {"identify", "check", "convert", "profiles", "adapters"})

    def test_profiles_prints_what_it_printed_before(self):
        code, text = run("profiles")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertTrue(text.startswith(PROFILES_GOLDEN))
        self.assertNotIn("SYNTH", text)

    def test_adapters_lists_real_adapters_only(self):
        remove = synth.install()
        try:
            code, text = run("adapters")
        finally:
            remove()
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("hgss_1screen", text)
        self.assertIn("codes IPKF", text)
        self.assertNotIn("synthetic_demo", text)
        self.assertNotIn("OSCZ", text)


class SyntheticThroughTheCli(SyntheticCase):
    def test_identify_describes_the_fixture(self):
        code, text = run("identify", str(self.fixture))
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("OSCZ", text)

    def test_check_refuses_the_fixture_with_the_shipped_catalogue(self):
        code, text = run("check", str(self.fixture), "--experimental")
        self.assertEqual(code, cli.EXIT_REFUSED)
        self.assertIn("GAME_UNKNOWN", text)


class CompatibilityCatalogue(unittest.TestCase):
    def test_the_user_catalogue_lists_heartgold_outputs_only(self):
        entries = compat.user_catalog(Registry.load())
        self.assertEqual([e["code"] for e in entries], ["IPKF"])
        outputs = {o["sortie"]: o for o in entries[0]["sorties"]}
        self.assertEqual(len(outputs), 10)
        self.assertTrue(outputs["crossover-x7"]["defaut"])
        self.assertTrue(outputs["crossover-x8"]["experimental"])
        self.assertTrue(outputs["crossover-x9"]["experimental"])
        self.assertFalse(any(name.startswith("LAB-") for name in outputs))

    def test_synthetic_profiles_never_enter_the_user_catalogue(self):
        remove = synth.install()
        try:
            shipped, synthetic = Registry.load(), Registry.load(PROFILES, allow_synthetic=True)
            both = Registry([*shipped.profiles, *synthetic.profiles], (),
                            [*shipped.variants, *synthetic.variants])
        finally:
            remove()
        self.assertEqual([e["code"] for e in compat.user_catalog(both)], ["IPKF"])

    def test_the_contract_holds_for_both_adapters(self):
        # OPTION A : sans les candidats LAB-M01 (exclus) ; leurs regles sont dans tests.multi.test_contract_rules.
        hg = compat.from_registry(Registry.load(), "IPKF-f0901656")
        self.assertEqual(compat.validate(hg), [])
        remove = synth.install()
        try:
            synthetic = compat.from_registry(Registry.load(PROFILES, allow_synthetic=True), "SYNTH-OSCZ-a39d4af8")
            self.assertEqual(compat.validate(synthetic), [])
            self.assertEqual(compat.budget(synthetic)["reste"], synth.ZONE_SIZE - len(synth.DEMO_BLOB))
        finally:
            remove()

    def test_r10_profile_keys_must_be_complete(self):
        import dataclasses
        hg = compat.from_registry(Registry.load(), "IPKF-f0901656")
        broken = dataclasses.replace(hg, profile_keys=tuple(k for k in hg.profile_keys if k != "theme"))
        self.assertTrue(any("theme" in v for v in compat.validate(broken)))


if __name__ == "__main__":
    unittest.main()
