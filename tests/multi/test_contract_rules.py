"""Contrat d'adaptation par jeu (osc.compat) : le profil HGSS livre le respecte, et chaque regle refuse son ecart.

Repris de tests/lab/test_lab_contract.py (MACRO-01) pour l'integration V2 (OPTION A). Le contrat est generique
(osc.compat) et reste dans le coeur ; seuls les candidats LAB-M01 sont exclus de la branche. Les regles des
candidats (R8, R9) restent verifiees avec UN CANDIDAT FICTIF propre a ce test : aucun module, aucun binaire,
aucun fichier ; il n'existe que sous forme de valeurs et n'est jamais propose a l'utilisateur. Ses dimensions
(148 octets a la suite de x8) reprennent celles du module de surveillance de MACRO-01, pour garder les memes
budgets attendus.
"""

import dataclasses
import hashlib
import json
import unittest

from osc import compat as c
from osc.registry import Registry

PROFILE = "IPKF-f0901656"
X8_SHA256 = "0ca8aed6b8c3c6f38e26575a03769a23a0b7da64f375cdbac82ea7df324043e8"
FIXTURE = "LAB-FICTIF-TEST"


@dataclasses.dataclass(frozen=True)
class _FixtureModule:
    name: str
    load_addr: int
    blob_size: int


@dataclasses.dataclass(frozen=True)
class _FixtureCandidate:
    base_sha256: str
    result_sha256: str
    modules: tuple


CANDIDATES = {FIXTURE: _FixtureCandidate(X8_SHA256, hashlib.sha256(b"candidat fictif de test").hexdigest(),
                                         (_FixtureModule("module-fictif", 0x01FFFBB0, 148),))}


def build(candidates=None):
    return c.from_registry(Registry.load(), PROFILE, candidates)


def replace_output(ct, target, **changes):
    return dataclasses.replace(ct, outputs=tuple(dataclasses.replace(o, **changes) if o.name == target else o
                                                 for o in ct.outputs))


class Shipped(unittest.TestCase):
    def test_the_shipped_profile_is_conform(self):
        self.assertEqual(c.validate(build()), [])
        self.assertEqual(c.validate(build(CANDIDATES)), [])

    def test_the_outputs(self):
        ct = build()
        kinds = [(o.name, o.kind) for o in ct.outputs]
        self.assertEqual(kinds[0], ("1screenhgss-historique", "profil"))
        self.assertEqual(sum(1 for _n, k in kinds if k == "variante"), 8)
        self.assertEqual([n for n, k in kinds if k == "candidat"], [])
        self.assertEqual([o.name for o in ct.outputs if o.default], ["crossover-x7"])

    def test_the_budget(self):
        b = c.budget(build())
        self.assertEqual((b["libre_apres_amont"], b["utilise"], b["reste"]), (1936, 832, 1104))
        self.assertEqual(b["candidats"], {})
        self.assertEqual(c.budget(build(CANDIDATES))["candidats"], {FIXTURE: 956})

    def test_the_description_is_json_and_names_no_path(self):
        text = json.dumps(c.describe(build()))
        self.assertNotIn(":\\\\", text)
        self.assertNotIn("osc-private", text)

    def test_no_contract_without_a_profile(self):
        with self.assertRaises(c.ContractError):
            c.from_registry(Registry.load(), "IPGF-00000000")


class Rules(unittest.TestCase):
    def setUp(self):
        self.ct = build(CANDIDATES)

    def assertViolates(self, ct, fragment):
        bad = c.validate(ct)
        self.assertTrue(any(fragment in b for b in bad), bad)

    def test_identity_must_be_exact(self):
        self.assertViolates(dataclasses.replace(self.ct, identity={**self.ct.identity, "sha256": "x"}), "SHA-256")
        self.assertViolates(dataclasses.replace(self.ct, identity={**self.ct.identity, "game_code": "IPK"}), "code")

    def test_unknown_adapter(self):
        self.assertViolates(dataclasses.replace(self.ct, adapter="autre"), "adaptateur inconnu")

    def test_duplicate_output(self):
        x7 = next(o for o in self.ct.outputs if o.name == "crossover-x7")
        self.assertViolates(replace_output(self.ct, "crossover-x6", sha256=x7.sha256), "deux fois")

    def test_input_as_output(self):
        self.assertViolates(replace_output(self.ct, "crossover-x6", sha256=self.ct.identity["sha256"]), "entree")

    def test_unknown_layer(self):
        self.assertViolates(replace_output(self.ct, "crossover-x6", transform=(("ui_layer", "inconnue"),)),
                            "absent du catalogue")

    def test_foreign_key(self):
        self.assertViolates(replace_output(self.ct, "crossover-x6", transform=(("lab_chain", FIXTURE),)),
                            "hors du contrat")

    def test_code_patch_needs_its_layer(self):
        self.assertViolates(replace_output(self.ct, "crossover-x6", transform=(("code_patch_set", "battle-grid-2x2"),)),
                            "couche visuelle")

    def test_resident_patch_needs_its_exact_base(self):
        self.assertViolates(replace_output(self.ct, "crossover-x8", transform=(("resident_patch_set",
                                                                                 "pokegear-phone-swap"),)),
                            "options de sa base")
        self.assertViolates(replace_output(self.ct, "crossover-x7", sha256="0" * 64), "base du correctif")

    def test_default_must_be_qualified(self):
        self.assertViolates(replace_output(self.ct, "crossover-x7", status="EXPERIMENTAL"), "par defaut")
        self.assertViolates(replace_output(self.ct, "crossover-x5", default=True), "plusieurs")

    def test_candidate_rules(self):
        self.assertViolates(replace_output(self.ct, FIXTURE, name="crossover-x9"), "LAB-")
        self.assertViolates(replace_output(self.ct, FIXTURE, default=True), "jamais")
        self.assertViolates(replace_output(self.ct, FIXTURE, base_sha256="1" * 64), "base")

    def test_candidate_budget_and_order(self):
        far = (("module-fictif", 0x01FFFC00, 148),)
        self.assertViolates(replace_output(self.ct, FIXTURE, modules=far), "a la suite")
        big = (("module-fictif", 0x01FFFBB0, 1200),)
        self.assertViolates(replace_output(self.ct, FIXTURE, modules=big), "budget")


class OptionA(unittest.TestCase):
    """Integration V2, OPTION A : la chaine LAB-M01 n'est pas dans la branche, et rien ne la reference."""

    def test_every_mandatory_test_declared_by_an_adapter_exists(self):
        import importlib.util
        from osc import adapters
        for spec in adapters.specs(include_synthetic=True):
            for name in spec.mandatory_tests:
                with self.subTest(adaptateur=spec.name, test=name):
                    self.assertIsNotNone(importlib.util.find_spec(name))

    def test_the_lab_chain_is_not_part_of_the_branch(self):
        import importlib.util
        import pathlib
        root = pathlib.Path(__file__).resolve().parents[2]
        self.assertIsNone(importlib.util.find_spec("osc.lab"))
        self.assertFalse((root / "osc" / "resident" / "lab_m01_scope_guard").exists())
        self.assertFalse((root / "tests" / "lab").exists())
        registry = Registry.load()
        names = [v.id for v in registry.variants] + [p.id for p in registry.profiles]
        self.assertFalse([n for n in names if n.upper().startswith("LAB")])


if __name__ == "__main__":
    unittest.main()
