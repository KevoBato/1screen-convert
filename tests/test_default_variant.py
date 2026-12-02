"""FT-M04-V1-RC1 : une variante qualifiee par defaut, la sortie historique sur demande.

Le defaut ne s'applique qu'a l'empreinte exacte de son profil, et rien de ce qui etait
refuse ne devient permis.
"""

import contextlib
import dataclasses
import hashlib
import io
import pathlib
import re
import tempfile
import unittest

from osc import adapters, cli, pipeline, report
from osc.errors import EngineFailure, Refusal
from osc.identify import describe
from osc.registry import (EXPERIMENTAL, HISTORICAL, PARTIALLY_SUPPORTED, PROFILES_DIR, Registry,
                          RegistryError, Variant, parse_profile, parse_variant)

from . import fixtures

ROM = fixtures.make_rom()
BASE_OUTPUT = fixtures.make_rom(arm9=fixtures.patched_arm9(version=35))
DEFAULT_OUTPUT = fixtures.make_rom(arm9=fixtures.patched_arm9(version=36))
LAB_OUTPUT = fixtures.make_rom(arm9=fixtures.patched_arm9(version=37))
QUAL = ({"id": "Q", "result": "PASS_LIMITED", "environment": "banc"},)

X7 = "a558ec7e74e691a3609db9425d276aedecc7a809e9030dde8561a8ce6418542b"
HISTORICAL_SHA = "39a8324d31d45f130573748d9ef63db6528434f0cc95f29a94eeff2e552187e9"
SHIPPED_OUTPUTS = {
    "crossover-x1": "ec8ccb5b7427a42d620183d152c9eb2a95706c5643ffedb60b9bb600de7608ea",
    "crossover-x2": "5e473db75e8525ea8dd99bca5e35c070ff07c21ec494f75bbc842b8d56d4666f",
    "crossover-x3": "00627c5b9cd0b0fab0d293a064d005ef0979bc336d795530c2e852c04da89517",
    "crossover-x4": "843ac4c895d988a739c2378242abc9508217c18ac79ba8d3a1bc0f7487d88a5b",
    "crossover-x5": "e06fd3691a93e8a71c321ef790e5124c9eff86a63558d322dac2f0b92591bb1c",
    "crossover-x6": "f9bfda49d517190a4af9527069f303ef1aca0638eb7471510d2ab91213211345",
    "crossover-x7": X7,
    "crossover-x8": "0ca8aed6b8c3c6f38e26575a03769a23a0b7da64f375cdbac82ea7df324043e8",
    "crossover-x9": "8543d7315640244ddabec160b8cf968346a2fa5b12924a7ce3e09f67df5730e3",
}


def qualified(**changes):
    fields = dict(id="reco", profile="FAKE-1", input_sha256=fixtures.sha256(ROM),
                  transform={"ui_layer": "grille"}, output_size=len(DEFAULT_OUTPUT),
                  output_sha256=fixtures.sha256(DEFAULT_OUTPUT),
                  ui={"layer": "grille", "aesthetic_validation": "VALIDATED_BY_USER",
                      "technical_qualification": "PASS_LIMITED"},
                  limitations=("Reco.",), status=PARTIALLY_SUPPORTED,
                  demonstrated=("Combat 2 x 2",), validations=QUAL)
    fields.update(changes)
    return Variant(**fields)


def lab(**changes):
    fields = dict(id="labo", profile="FAKE-1", input_sha256=fixtures.sha256(ROM),
                  transform={"ui_layer": "essai"}, output_size=len(LAB_OUTPUT),
                  output_sha256=fixtures.sha256(LAB_OUTPUT), ui={"layer": "essai"},
                  limitations=("Labo.",))
    fields.update(changes)
    return Variant(**fields)


def base_profile(default="reco", status=PARTIALLY_SUPPORTED):
    profile = fixtures.make_profile(ROM, BASE_OUTPUT, status=status)
    return dataclasses.replace(profile, default_variant=default,
                               ui={"layer": "historique", "validated": False,
                                   "technical_qualification": "PASS_LIMITED"})


def registry(*variants, default="reco", status=PARTIALLY_SUPPORTED):
    variants = variants or (qualified(), lab())
    return Registry((base_profile(default, status),), fixtures.FAMILIES, variants)


def shipped_identity():
    """Une identite au nom du dump prive, sans le lire : seule l'empreinte compte."""
    profile = Registry.load().profiles[0]
    return dataclasses.replace(describe(ROM), sha256=profile.sha256, sha1=profile.sha1,
                               size=profile.size, game_code=profile.game_code)


class Selection(unittest.TestCase):
    def setUp(self):
        self.identity = describe(ROM)

    def test_the_default_applies_without_a_name(self):
        decision = registry().decide(self.identity)
        self.assertTrue(decision.convertible)
        self.assertEqual(decision.status, PARTIALLY_SUPPORTED)
        profile = decision.profile
        self.assertEqual(profile.variant, "reco")
        self.assertEqual(profile.status, PARTIALLY_SUPPORTED)
        self.assertEqual(profile.output_sha256, fixtures.sha256(DEFAULT_OUTPUT))
        self.assertEqual(profile.output_size, len(DEFAULT_OUTPUT))
        self.assertEqual(profile.transform["ui_layer"], "grille")
        self.assertIn("par defaut", decision.reason)

    def test_the_default_carries_its_own_proofs_only(self):
        profile = registry().decide(self.identity).profile
        self.assertEqual(profile.validations, QUAL)
        self.assertEqual(profile.demonstrated, ("Combat 2 x 2",))
        self.assertEqual(profile.limitations, ("Factice.", "Reco."))

    def test_the_default_ui_is_its_own(self):
        profile = registry().decide(self.identity).profile
        self.assertNotIn("validated", profile.ui)
        self.assertEqual(profile.ui["aesthetic_validation"], "VALIDATED_BY_USER")

    def test_the_experimental_flag_alone_still_gives_the_default(self):
        self.assertEqual(registry().decide(self.identity, True).profile.variant, "reco")

    def test_the_default_by_name_needs_no_flag(self):
        for flag in (False, True):
            decision = registry().decide(self.identity, flag, "reco")
            self.assertTrue(decision.convertible)
            self.assertEqual(decision.profile.output_sha256, fixtures.sha256(DEFAULT_OUTPUT))
            self.assertNotIn("par defaut", decision.reason)

    def test_the_historical_output_by_name(self):
        for flag in (False, True):
            decision = registry().decide(self.identity, flag, HISTORICAL)
            self.assertTrue(decision.convertible)
            profile = decision.profile
            self.assertEqual(profile.variant, HISTORICAL)
            self.assertEqual(profile.output_sha256, fixtures.sha256(BASE_OUTPUT))
            self.assertEqual(profile.transform, base_profile().transform)
            self.assertEqual(profile.validations, base_profile().validations)
            self.assertEqual(profile.status, PARTIALLY_SUPPORTED)
            self.assertIn(HISTORICAL, decision.reason)

    def test_the_historical_name_works_without_a_default(self):
        loaded = registry(lab(), default=None)
        decision = loaded.decide(self.identity, False, HISTORICAL)
        self.assertEqual(decision.profile.output_sha256, fixtures.sha256(BASE_OUTPUT))

    def test_without_a_default_nothing_changes(self):
        decision = registry(lab(), default=None).decide(self.identity)
        self.assertIsNone(decision.profile.variant)
        self.assertEqual(decision.profile.output_sha256, fixtures.sha256(BASE_OUTPUT))

    def test_an_experimental_variant_still_needs_the_flag(self):
        decision = registry().decide(self.identity, False, "labo")
        self.assertEqual(decision.code, "EXPERIMENTAL_NOT_ALLOWED")
        self.assertFalse(decision.convertible)
        decision = registry().decide(self.identity, True, "labo")
        self.assertEqual(decision.status, EXPERIMENTAL)
        self.assertEqual(decision.profile.validations, ())

    def test_an_unknown_name_is_refused(self):
        for name in ("autre", "", "RECO", "1screenhgss"):
            decision = registry().decide(self.identity, True, name)
            self.assertEqual(decision.code, "VARIANT_UNKNOWN")
            self.assertFalse(decision.convertible)

    def test_an_unknown_dump_gets_no_default(self):
        other = describe(fixtures.make_rom(padding=0x3000))
        for name in (None, "reco", HISTORICAL):
            decision = registry().decide(other, True, name)
            self.assertEqual(decision.code, "ROM_UNKNOWN")
            self.assertIsNone(decision.profile)

    def test_other_games_get_no_default(self):
        for code, expected in ((b"CPUF", "GAME_UNSUPPORTED"), (b"ZZZZ", "GAME_UNKNOWN")):
            decision = registry().decide(describe(fixtures.make_rom(code=code)))
            self.assertEqual(decision.code, expected)
            self.assertIsNone(decision.profile)

    def test_every_known_output_is_already_patched(self):
        for output in (BASE_OUTPUT, DEFAULT_OUTPUT, LAB_OUTPUT):
            for name in (None, HISTORICAL, "reco"):
                decision = registry().decide(describe(output), True, name)
                self.assertEqual(decision.code, "ROM_ALREADY_PATCHED")

    def test_a_forged_default_never_falls_back(self):
        loaded = registry()
        loaded._variants["reco"] = dataclasses.replace(qualified(), input_sha256="0" * 64)
        decision = loaded.decide(self.identity)
        self.assertEqual(decision.code, "VARIANT_MISMATCH")
        self.assertFalse(decision.convertible)

    def test_an_experimental_profile_stays_closed(self):
        loaded = Registry((base_profile(default=None, status=EXPERIMENTAL),),
                          fixtures.FAMILIES, (lab(),))
        for name in (None, HISTORICAL):
            self.assertEqual(loaded.decide(self.identity, False, name).code,
                             "EXPERIMENTAL_NOT_ALLOWED")


class Integrity(unittest.TestCase):
    def test_the_default_must_exist(self):
        with self.assertRaises(RegistryError):
            registry(lab(), default="reco")

    def test_the_default_must_be_qualified(self):
        with self.assertRaises(RegistryError):
            registry(lab(), default="labo")

    def test_a_qualified_variant_must_be_the_default(self):
        with self.assertRaises(RegistryError):
            registry(qualified(), lab(), default=None)
        with self.assertRaises(RegistryError):
            registry(qualified(), qualified(id="bis", output_sha256="1" * 64), default="reco")

    def test_an_experimental_profile_cannot_have_a_default(self):
        with self.assertRaises(RegistryError):
            registry(status=EXPERIMENTAL)

    def test_the_default_belongs_to_its_profile(self):
        other = dataclasses.replace(fixtures.make_profile(fixtures.make_rom(padding=0x3000),
                                                          profile_id="FAKE-2"),
                                    default_variant="reco")
        Registry((base_profile(), dataclasses.replace(other, default_variant=None)),
                 fixtures.FAMILIES, (qualified(),))
        with self.assertRaises(RegistryError) as caught:
            Registry((base_profile(), other), fixtures.FAMILIES, (qualified(),))
        self.assertIn("FAKE-2", str(caught.exception))

    def test_the_historical_name_is_reserved(self):
        with self.assertRaises(RegistryError):
            registry(qualified(), lab(id=HISTORICAL))

    def test_default_variant_must_be_a_name(self):
        raw = {"schema": 1, "id": "P", "status": "EXPERIMENTAL", "family": "f",
               "rom": {"game": "g", "game_code": "IPKF", "language": "fr", "size": 1,
                       "sha1": "0" * 40, "sha256": "0" * 64},
               "transform": {"adapter": "a"}}
        self.assertIsNone(parse_profile(raw, "p.toml").default_variant)
        self.assertEqual(parse_profile({**raw, "default_variant": "v"}, "p.toml").default_variant,
                         "v")
        for value in (1, True, ["v"], {"v": 1}):
            with self.assertRaises(RegistryError):
                parse_profile({**raw, "default_variant": value}, "p.toml")

    def test_a_qualified_variant_file_needs_readable_validations(self):
        raw = {"schema": 1, "status": PARTIALLY_SUPPORTED, "id": "v", "profile": "P",
               "input_sha256": "0" * 64, "transform": {"ui_layer": "c"},
               "output": {"size": 1, "sha256": "1" * 64}}
        with self.assertRaises(RegistryError):
            parse_variant(raw, "v.toml")
        for broken in ([{"id": "Q"}], "Q", [{"id": "Q", "result": 1, "environment": "e"}]):
            with self.assertRaises(RegistryError):
                parse_variant({**raw, "validations": broken}, "v.toml")
        for status in ("SUPPORTED", "UNKNOWN", "UNSUPPORTED"):
            with self.assertRaises(RegistryError):
                parse_variant({**raw, "status": status, "validations": list(QUAL)}, "v.toml")
        parsed = parse_variant({**raw, "validations": list(QUAL), "demonstrated": ["d"]}, "v.toml")
        self.assertEqual((parsed.status, parsed.validations, parsed.demonstrated),
                         (PARTIALLY_SUPPORTED, QUAL, ("d",)))

    def test_an_experimental_variant_file_keeps_its_status(self):
        raw = {"schema": 1, "status": EXPERIMENTAL, "id": "v", "profile": "P",
               "input_sha256": "0" * 64, "transform": {"ui_layer": "c"},
               "output": {"size": 1, "sha256": "1" * 64}}
        self.assertEqual(parse_variant(raw, "v.toml").status, EXPERIMENTAL)


class Conversion(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.input = self.root / "entree.nds"
        self.input.write_bytes(ROM)
        self.outputs = {None: DEFAULT_OUTPUT, "reco": DEFAULT_OUTPUT,
                        HISTORICAL: BASE_OUTPUT, "labo": LAB_OUTPUT}
        self.adapter = fixtures.FakeAdapter()
        adapters.register("fake", lambda: self.adapter)
        self.addCleanup(adapters.unregister, "fake")

    def run_it(self, name=None, experimental=False, target="sortie.nds", output=None):
        self.adapter.output = output if output is not None else self.outputs[name]
        job = pipeline.Conversion(self.input, self.root / "out" / target)
        pipeline.convert(job, registry(), self.root / "out", experimental, name)
        return job

    def test_default_conversion_publishes_the_default_output(self):
        job = self.run_it()
        self.assertEqual(job.output_path.read_bytes(), DEFAULT_OUTPUT)
        self.assertEqual(job.output_identity.sha256, fixtures.sha256(DEFAULT_OUTPUT))
        self.assertEqual(job.decision.profile.variant, "reco")

    def test_the_adapter_receives_the_default_transform(self):
        seen = []
        self.adapter.convert = lambda data, transform: (
            seen.append(transform), adapters.AdapterOutput(DEFAULT_OUTPUT, (), ()))[1]
        self.run_it()
        self.assertEqual(seen[0]["ui_layer"], "grille")

    def test_historical_conversion_publishes_the_historical_output(self):
        job = self.run_it(HISTORICAL)
        self.assertEqual(job.output_path.read_bytes(), BASE_OUTPUT)

    def test_the_default_output_is_checked_against_its_own_hash(self):
        for wrong in (BASE_OUTPUT, LAB_OUTPUT):
            target = f"faux-{len(wrong)}-{wrong[0x4100]}.nds"
            with self.assertRaises(EngineFailure) as caught:
                self.run_it(output=wrong, target=target)
            self.assertEqual(caught.exception.code, "OUTPUT_MISMATCH")
            self.assertFalse((self.root / "out" / target).exists())

    def test_an_experimental_variant_without_the_flag_runs_nothing(self):
        with self.assertRaises(Refusal) as caught:
            self.run_it("labo")
        self.assertEqual(caught.exception.code, "EXPERIMENTAL_NOT_ALLOWED")
        self.assertEqual(self.adapter.calls, 0)

    def test_an_existing_output_is_never_overwritten(self):
        target = self.root / "out" / "sortie.nds"
        target.parent.mkdir()
        target.write_bytes(b"deja la")
        with self.assertRaises(Refusal) as caught:
            self.run_it()
        self.assertEqual(caught.exception.code, "OUTPUT_EXISTS")
        self.assertEqual(target.read_bytes(), b"deja la")
        self.assertEqual(self.adapter.calls, 0)

    def test_the_source_is_never_written(self):
        before = (hashlib.sha256(self.input.read_bytes()).hexdigest(), self.input.stat().st_mtime_ns)
        for name in (None, HISTORICAL):
            self.run_it(name, target=f"{name}.nds")
        after = (hashlib.sha256(self.input.read_bytes()).hexdigest(), self.input.stat().st_mtime_ns)
        self.assertEqual(before, after)

    def test_two_default_conversions_give_the_same_bytes(self):
        first = self.run_it(target="a.nds").output_path.read_bytes()
        second = self.run_it(target="b.nds").output_path.read_bytes()
        self.assertEqual(first, second)


class Reports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.input = self.root / "entree.nds"
        self.input.write_bytes(ROM)
        self.adapter = fixtures.FakeAdapter(DEFAULT_OUTPUT)
        adapters.register("fake", lambda: self.adapter)
        self.addCleanup(adapters.unregister, "fake")

    def document(self, name=None, output=DEFAULT_OUTPUT):
        self.adapter.output = output
        job = pipeline.Conversion(self.input, self.root / "out" / f"{name}.nds")
        pipeline.convert(job, registry(), self.root / "out", False, name)
        return report.build(job, report.CONVERTED)

    def test_the_default_report_states_its_proofs(self):
        document = self.document()
        self.assertEqual(document["profile"]["variant"], "reco")
        self.assertEqual(document["profile"]["validations"], list(QUAL))
        self.assertEqual(document["profile"]["limitations"], ["Factice.", "Reco."])
        self.assertEqual(document["compatibility"]["status"], PARTIALLY_SUPPORTED)
        self.assertEqual(document["ui_notice"],
                         "Interface grille : esthetique VALIDATED_BY_USER, qualification "
                         "technique PASS_LIMITED. Validation globale du produit : NO.")
        text = report.render_text(document)
        self.assertIn("Choix   : reco\n", text)
        self.assertIn("  Q : PASS_LIMITED, banc\n", text)
        self.assertIn("Validation globale du produit : NO.", text)

    def test_the_historical_report_names_it(self):
        document = self.document(HISTORICAL, BASE_OUTPUT)
        self.assertEqual(document["profile"]["variant"], HISTORICAL)
        self.assertEqual(document["ui_notice"],
                         "Interface historique : esthetique NOT_VALIDATED, qualification "
                         "technique PASS_LIMITED. Validation globale du produit : NO.")

    def test_a_refusal_claims_no_interface(self):
        job = pipeline.Conversion(self.root / "absente.nds", self.root / "out" / "x.nds")
        with self.assertRaises(Refusal) as caught:
            pipeline.convert(job, registry(), self.root / "out")
        document = report.from_error(job, caught.exception)
        self.assertEqual(document["ui_notice"],
                         "Aucune interface produite. Validation globale du produit : NO.")


class Shipped(unittest.TestCase):
    """Ce que le depot annonce : x7 par defaut, la sortie historique sur demande."""

    def setUp(self):
        self.registry = Registry.load()
        self.identity = shipped_identity()

    def test_x7_is_the_default_of_the_exact_profile(self):
        decision = self.registry.decide(self.identity)
        self.assertTrue(decision.convertible)
        self.assertEqual(decision.profile.variant, "crossover-x7")
        self.assertEqual(decision.profile.output_sha256, X7)
        self.assertEqual(decision.profile.output_size, 127473864)
        self.assertEqual(decision.status, PARTIALLY_SUPPORTED)

    def test_the_old_explicit_call_still_gives_x7(self):
        decision = self.registry.decide(self.identity, True, "crossover-x7")
        self.assertEqual(decision.profile.output_sha256, X7)

    def test_the_historical_output_stays_available(self):
        decision = self.registry.decide(self.identity, False, HISTORICAL)
        self.assertEqual(decision.profile.output_sha256, HISTORICAL_SHA)
        self.assertEqual(decision.profile.output_size, 127410376)
        self.assertNotIn("ui_layer", decision.profile.transform)

    def test_every_shipped_output_is_pinned(self):
        hg = [v for v in self.registry.variants if v.profile == self.registry.profiles[0].id]
        self.assertEqual({v.id: v.output_sha256 for v in hg}, SHIPPED_OUTPUTS)
        self.assertEqual(self.registry.profiles[0].output_sha256, HISTORICAL_SHA)

    def test_only_x7_is_qualified_and_the_others_stay_closed(self):
        statuses = {v.id: v.status for v in self.registry.variants if v.profile == self.registry.profiles[0].id}
        self.assertEqual(statuses.pop("crossover-x7"), PARTIALLY_SUPPORTED)
        self.assertEqual(set(statuses.values()), {EXPERIMENTAL})
        for name in statuses:
            self.assertEqual(self.registry.decide(self.identity, False, name).code,
                             "EXPERIMENTAL_NOT_ALLOWED")
            self.assertEqual(self.registry.decide(self.identity, True, name).profile.output_sha256,
                             SHIPPED_OUTPUTS[name])

    def test_a_near_miss_dump_gets_nothing(self):
        for field, value in (("sha256", "0" * 64), ("sha1", "0" * 40), ("size", 1),
                             ("game_code", "IPKE")):
            near = dataclasses.replace(self.identity, **{field: value})
            decision = self.registry.decide(near)
            self.assertFalse(decision.convertible)
            self.assertIsNone(decision.profile and decision.profile.variant)

    def test_the_shipped_outputs_cannot_be_converted_again(self):
        for sha in (*SHIPPED_OUTPUTS.values(), HISTORICAL_SHA):
            done = dataclasses.replace(self.identity, sha256=sha)
            self.assertEqual(self.registry.decide(done).code, "ROM_ALREADY_PATCHED")

    def test_x7_claims_its_real_proofs(self):
        profile = self.registry.decide(self.identity).profile
        results = {v["id"]: v["result"] for v in profile.validations}
        self.assertEqual(results, {"FT-M04-ART-V1-X7": "PASS_CODE",
                                   "FT-M04-ART-V1-X7-QUAL": "PASS_LIMITED",
                                   "FT-M04-ART-V1-X7-ESTHETIQUE": "VALIDATED_BY_USER"})
        self.assertEqual(profile.ui["aesthetic_validation"], "VALIDATED_BY_USER")
        self.assertEqual(profile.ui["technical_qualification"], "PASS_LIMITED")

    def test_x7_limitations_are_true(self):
        text = " ".join(self.registry.decide(self.identity).profile.limitations)
        for stale in ("non essaye", "jamais essaye", "Interface non validee", "Valide seulement",
                      "Prototype"):
            self.assertNotIn(stale, text)
        for fact in ("NOT_RUN", "Safari", "Concours", "Parc", "A0", "D0", "DeSmuME 0.9.13",
                     "melonDS 1.1", "Validation globale du produit non prononcee", "boutons natifs",
                     "jusqu'a la Route 30, sans badge", "fuite ratee", "Pokegear", "L+R",
                     "sans bascule automatique", "non garanti pour toutes les parties",
                     "copie de la sauvegarde", "menu de combat est consommee par le jeu", "stylet",
                     "AN-04", "empreinte d'entree"):
            self.assertIn(fact, text)
        not_run = [item for item in self.registry.decide(self.identity).profile.limitations
                   if item.startswith("Non testes en jeu (NOT_RUN)")]
        self.assertEqual(len(not_run), 1)
        for mode in ("apprentissage d'une capacite", "evolution", "combat double", "Safari",
                     "Concours", "Parc"):
            self.assertIn(mode, not_run[0])
        for qualified in ("dresseur", "rival", "Oui/Non de combat", "demo de capture"):
            self.assertNotIn(qualified, not_run[0])

    def test_x7_demonstrates_only_what_was_played(self):
        profile = self.registry.decide(self.identity).profile
        text = " ".join(profile.demonstrated)
        for proof in ("Combat de dresseur", "rival", "Gamin Mande", "Invite de changement",
                      "apres un K.O.", "NON et B", "surnom", "infirmiere", "sortie historique",
                      "Route 30"):
            self.assertIn(proof, text)
        for item in profile.demonstrated:
            if re.search(r"\bRC\d", item):
                self.assertRegex(item, r"\b(A0|D0)\b", item)
        for campaign in ("RC2)", "RC2-B", "RC4"):
            self.assertIn(campaign, text)
        for never in ("evolution", "double", "Safari", "Concours", "Parc", "apprentissage",
                      "toutes les parties"):
            self.assertNotIn(never, text)
        self.assertEqual(profile.status, PARTIALLY_SUPPORTED)

    def test_no_shipped_variant_says_it_was_never_run_when_it_was(self):
        for name in ("crossover-x2", "crossover-x5", "crossover-x7"):
            chosen = next(v for v in self.registry.variants if v.id == name)
            self.assertFalse([item for item in chosen.limitations if "non essaye" in item], name)

    def test_the_historical_report_never_claims_x7_proofs(self):
        profile = self.registry.decide(self.identity, False, HISTORICAL).profile
        self.assertEqual([v["id"] for v in profile.validations], ["FT-M01", "FT-M03-A", "FT-M03-B"])
        self.assertEqual(profile.ui["aesthetic_validation"], "NOT_VALIDATED")


class Cli(unittest.TestCase):
    def output(self):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(cli.main(["profiles"]), 0)
        return stream.getvalue()

    def test_profiles_names_the_default_and_the_historical_output(self):
        lines = self.output().splitlines()
        self.assertIn(f"{'':<20} {'crossover-x7':<24} par defaut", lines)
        self.assertIn(f"{PARTIALLY_SUPPORTED:<20} {HISTORICAL:<24} sortie historique, sur demande",
                      lines)
        self.assertIn(f"{PARTIALLY_SUPPORTED:<20} {'crossover-x7':<24} variante recommandee de "
                      "IPKF-f0901656", lines)
        self.assertIn(f"{EXPERIMENTAL:<20} {'crossover-x5':<24} variante experimentale, avec "
                      "--experimental de IPKF-f0901656", lines)

    def test_the_variant_option_stays_optional(self):
        args = cli.build_parser().parse_args(["convert", "x.nds", "-o", "out/x.nds"])
        self.assertIsNone(args.variant)
        self.assertFalse(args.experimental)


class Documentation(unittest.TestCase):
    def test_readme_is_up_to_date(self):
        text = (PROFILES_DIR.parent / "docs" / "fr" / "ENGINE.md").read_text(encoding="utf-8")
        for fact in ("996 octets libres", "code_patch_set", HISTORICAL, "GUIDE.md",
                     "VALIDATED_BY_USER", "PASS_LIMITED", "NOT_RUN"):
            self.assertIn(fact, text)
        for stale in ("1 044 octets", "Elle ne peut changer que `ui_layer` et `resource_set`",
                      "rien n'est valide visuellement"):
            self.assertNotIn(stale, text)

    def test_readme_follows_the_x7_campaigns(self):
        text = " ".join((PROFILES_DIR.parent / "docs" / "fr" / "ENGINE.md").read_text(encoding="utf-8").split())
        for fact in ("combat de dresseur (rival en RC2, Gamin Mande en RC2-B)", "invite apres K.O.",
                     "OUI, NON et B", "aller-retour de sauvegarde avec la sortie historique",
                     "`GUIDE.md`, section 14", "| `crossover-x7` | `PARTIALLY_SUPPORTED`, par defaut",
                     "`GLOBAL_PRODUCT_VALIDATION: NO`"):
            self.assertIn(fact, text)
        not_run = text.split("Restent `NOT_RUN` :")[1].split(".")[0]
        for mode in ("apprentissage d'une capacite", "evolution", "combat double", "Safari",
                     "Concours", "Parc"):
            self.assertIn(mode, not_run)
        for qualified in ("dresseur", "rival", "Oui/Non"):
            self.assertNotIn(qualified, not_run)
        self.assertNotIn("restent `NOT_RUN` : combat de dresseur", text)


if __name__ == "__main__":
    unittest.main()
