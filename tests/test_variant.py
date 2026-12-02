"""Une variante s'ajoute a un profil exact, et n'en assouplit aucun controle."""

import copy
import dataclasses
import pathlib
import tempfile
import unittest
from unittest import mock

from osc import adapters, cli, pipeline, report
from osc.adapters import get_adapter
from osc.adapters import hgss_1screen as module
from osc.adapters import hgss_code, hgss_resources
from osc.errors import EngineFailure, Refusal
from osc.identify import describe
from osc.registry import (EXPERIMENTAL, PROFILES_DIR, Registry, RegistryError, Variant,
                          parse_variant)

from . import fixtures

ROM = fixtures.make_rom()
OUTPUT = fixtures.make_rom(arm9=fixtures.patched_arm9())
BASE_OUTPUT = fixtures.make_rom(arm9=fixtures.patched_arm9(version=35))


def raw_variant(**changes):
    raw = {"schema": 1, "status": "EXPERIMENTAL", "id": "ui", "profile": "FAKE-1",
           "input_sha256": fixtures.sha256(ROM), "transform": {"ui_layer": "couche"},
           "output": {"size": len(OUTPUT), "sha256": fixtures.sha256(OUTPUT)}}
    raw.update(changes)
    return raw


def variant(output=OUTPUT, **changes):
    fields = dict(id="ui", profile="FAKE-1", input_sha256=fixtures.sha256(ROM),
                  transform={"ui_layer": "couche"}, output_size=len(output),
                  output_sha256=fixtures.sha256(output), ui={"layer": "couche"},
                  limitations=("Variante.",))
    fields.update(changes)
    return Variant(**fields)


def registry(*variants):
    profile = fixtures.make_profile(ROM, BASE_OUTPUT)
    return Registry((profile,), fixtures.FAMILIES, variants)


class Parsing(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(parse_variant(raw_variant(), "v.toml").transform, {"ui_layer": "couche"})

    def test_a_variant_is_experimental_unless_it_carries_a_validation(self):
        for status in ("SUPPORTED", "PARTIALLY_SUPPORTED", "UNKNOWN", None):
            with self.assertRaises(RegistryError):
                parse_variant(raw_variant(status=status), "v.toml")

    def test_only_the_layer_and_resources_can_change(self):
        for transform in ({"theme": "classic"}, {"adapter": "autre"},
                          {"ui_layer": "c", "allowed_degradations": ["labels"]}, {}):
            with self.assertRaises(RegistryError):
                parse_variant(raw_variant(transform=transform), "v.toml")

    def test_a_resource_set_can_be_named(self):
        transform = {"ui_layer": "c", "resource_set": "r"}
        self.assertEqual(parse_variant(raw_variant(transform=transform), "v.toml").transform, transform)

    def test_an_exact_output_is_required(self):
        for output in ({}, {"size": 1}, {"sha256": fixtures.sha256(OUTPUT)},
                       {"size": 1, "sha256": "abc"}):
            with self.assertRaises(RegistryError):
                parse_variant(raw_variant(output=output), "v.toml")

    def test_input_hash_must_be_well_formed(self):
        with self.assertRaises(RegistryError):
            parse_variant(raw_variant(input_sha256="ABC"), "v.toml")

    def test_unknown_schema(self):
        with self.assertRaises(RegistryError):
            parse_variant(raw_variant(schema=2), "v.toml")


class Loading(unittest.TestCase):
    def test_unknown_profile(self):
        with self.assertRaises(RegistryError):
            registry(variant(profile="AUTRE"))

    def test_other_input_hash(self):
        with self.assertRaises(RegistryError):
            registry(variant(input_sha256="0" * 64))

    def test_duplicate(self):
        with self.assertRaises(RegistryError):
            registry(variant(), variant(output=fixtures.make_rom(padding=0x3000)))

    def test_output_already_known(self):
        with self.assertRaises(RegistryError):
            registry(variant(output=BASE_OUTPUT))

    def test_output_equal_to_input(self):
        with self.assertRaises(RegistryError):
            registry(variant(output=ROM))

    def test_a_folder_without_variants_still_loads(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(Registry.load(pathlib.Path(folder)).variants, ())

    def test_broken_variant_file(self):
        with tempfile.TemporaryDirectory() as folder:
            target = pathlib.Path(folder) / "variants"
            target.mkdir()
            (target / "x.toml").write_text("= rien", encoding="utf-8")
            with self.assertRaises(RegistryError):
                Registry.load(pathlib.Path(folder))

    def test_shipped_variant_stays_experimental_and_tied_to_the_profile(self):
        loaded = Registry.load()
        hg = [v for v in loaded.variants if v.profile == loaded.profiles[0].id]
        self.assertEqual([v.id for v in hg],
                         ["crossover-x1", "crossover-x2", "crossover-x3", "crossover-x4",
                          "crossover-x5", "crossover-x6", "crossover-x7", "crossover-x8", "crossover-x9"])
        self.assertEqual(hg[0].input_sha256, loaded.profiles[0].sha256)
        self.assertEqual(hg[0].transform, {"ui_layer": "crossover-x1"})
        self.assertEqual(hg[0].ui.get("validated"), False)
        self.assertEqual([v.id for v in loaded.variants if v.profile != loaded.profiles[0].id],
                         ["barre-attaques", "curseur-combat"])

    def test_shipped_profile_uses_no_layer(self):
        self.assertNotIn("ui_layer", Registry.load().profiles[0].transform)

    def test_shipped_profile_uses_no_resources(self):
        self.assertNotIn("resource_set", Registry.load().profiles[0].transform)

    def test_only_x3_to_x7_name_resources(self):
        named = [v.id for v in Registry.load().variants if "resource_set" in v.transform]
        self.assertEqual(named, ["crossover-x3", "crossover-x4", "crossover-x5", "crossover-x6",
                                 "crossover-x7", "crossover-x8", "crossover-x9"])

    def test_only_x7_names_a_code_patch(self):
        named = [v.id for v in Registry.load().variants if "code_patch_set" in v.transform]
        self.assertEqual(named, ["crossover-x7", "crossover-x8", "crossover-x9"])
        self.assertNotIn("code_patch_set", Registry.load().profiles[0].transform)

    def test_x7_is_the_grid_plus_resources_and_code_and_is_the_qualified_default(self):
        chosen = next(v for v in Registry.load().variants if v.id == "crossover-x7")
        self.assertEqual(chosen.transform, {"ui_layer": "gba-compact-grid",
                                            "resource_set": hgss_resources.XMENU_NO_BAND,
                                            "code_patch_set": hgss_code.BATTLE_GRID})
        self.assertNotIn("validated", chosen.ui)
        self.assertEqual(chosen.ui["aesthetic_validation"], "VALIDATED_BY_USER")
        self.assertEqual(chosen.ui["technical_qualification"], "PASS_LIMITED")
        self.assertEqual(chosen.status, "PARTIALLY_SUPPORTED")
        self.assertEqual(Registry.load().profiles[0].default_variant, "crossover-x7")
        self.assertEqual(chosen.input_sha256, Registry.load().profiles[0].sha256)

    def test_x7_never_replaces_x6(self):
        outputs = {v.id: v.output_sha256 for v in Registry.load().variants}
        self.assertEqual(outputs["crossover-x6"],
                         "f9bfda49d517190a4af9527069f303ef1aca0638eb7471510d2ab91213211345")

    def test_x6_is_the_battle_layer_plus_the_resources_and_stays_unvalidated(self):
        chosen = next(v for v in Registry.load().variants if v.id == "crossover-x6")
        self.assertEqual(chosen.transform, {"ui_layer": "gba-compact-battle",
                                            "resource_set": hgss_resources.XMENU_NO_BAND})
        self.assertIs(chosen.ui.get("validated"), False)
        self.assertEqual(chosen.input_sha256, Registry.load().profiles[0].sha256)

    def test_x6_never_replaces_x5(self):
        outputs = {v.id: v.output_sha256 for v in Registry.load().variants}
        self.assertEqual(outputs["crossover-x5"],
                         "e06fd3691a93e8a71c321ef790e5124c9eff86a63558d322dac2f0b92591bb1c")
        self.assertEqual(len(set(outputs.values())), len(outputs))

    def test_x5_is_the_wide_layer_plus_the_resources_and_stays_experimental(self):
        chosen = next(v for v in Registry.load().variants if v.id == "crossover-x5")
        self.assertEqual(chosen.transform, {"ui_layer": "gba-compact-160",
                                            "resource_set": hgss_resources.XMENU_NO_BAND})
        self.assertNotIn("validated", chosen.ui)
        self.assertEqual(chosen.ui["aesthetic_validation"], "VALIDATED_BY_USER")
        self.assertEqual(chosen.status, EXPERIMENTAL)
        self.assertEqual(chosen.input_sha256, Registry.load().profiles[0].sha256)

    def test_x4_is_the_text_layer_plus_the_resources_and_stays_unvalidated(self):
        chosen = next(v for v in Registry.load().variants if v.id == "crossover-x4")
        self.assertEqual(chosen.transform, {"ui_layer": "gba-compact",
                                            "resource_set": hgss_resources.XMENU_NO_BAND})
        self.assertIs(chosen.ui.get("validated"), False)
        self.assertEqual(chosen.input_sha256, Registry.load().profiles[0].sha256)

    def test_x3_is_x2_plus_the_resources_and_stays_unvalidated(self):
        chosen = next(v for v in Registry.load().variants if v.id == "crossover-x3")
        self.assertEqual(chosen.transform, {"ui_layer": "crossover-x2",
                                            "resource_set": hgss_resources.XMENU_NO_BAND})
        self.assertIs(chosen.ui.get("validated"), False)
        self.assertEqual(chosen.input_sha256, Registry.load().profiles[0].sha256)


class Decide(unittest.TestCase):
    def setUp(self):
        self.identity = describe(ROM)

    def test_nothing_changes_without_a_variant(self):
        with_one = registry(variant()).decide(self.identity)
        without = registry().decide(self.identity)
        self.assertEqual(with_one, without)
        self.assertIsNone(with_one.profile.variant)
        self.assertEqual(with_one.profile.output_sha256, fixtures.sha256(BASE_OUTPUT))

    def test_experimental_flag_alone_does_not_select_it(self):
        decision = registry(variant()).decide(self.identity, True)
        self.assertIsNone(decision.profile.variant)

    def test_requires_the_experimental_flag(self):
        decision = registry(variant()).decide(self.identity, False, "ui")
        self.assertEqual(decision.code, "EXPERIMENTAL_NOT_ALLOWED")
        self.assertFalse(decision.convertible)

    def test_applied(self):
        decision = registry(variant()).decide(self.identity, True, "ui")
        self.assertTrue(decision.convertible)
        self.assertEqual(decision.status, EXPERIMENTAL)
        profile = decision.profile
        self.assertEqual(profile.variant, "ui")
        self.assertEqual(profile.transform["ui_layer"], "couche")
        self.assertEqual(profile.output_sha256, fixtures.sha256(OUTPUT))
        self.assertEqual(profile.limitations, ("Factice.", "Variante."))

    def test_the_profile_validations_do_not_carry_over(self):
        profile = registry(variant()).decide(self.identity, True, "ui").profile
        self.assertEqual((profile.validations, profile.demonstrated), ((), ()))
        self.assertEqual(profile.status, EXPERIMENTAL)

    def test_unknown_name(self):
        decision = registry(variant()).decide(self.identity, True, "autre")
        self.assertEqual(decision.code, "VARIANT_UNKNOWN")
        self.assertFalse(decision.convertible)

    def test_a_rom_without_profile_gets_no_variant(self):
        other = describe(fixtures.make_rom(padding=0x3000))
        decision = registry(variant()).decide(other, True, "ui")
        self.assertEqual(decision.code, "ROM_UNKNOWN")

    def test_variant_output_cannot_be_converted_again(self):
        decision = registry(variant()).decide(describe(OUTPUT), True, "ui")
        self.assertEqual(decision.code, "ROM_ALREADY_PATCHED")

    def test_mismatching_input_is_refused(self):
        base = fixtures.make_profile(ROM, BASE_OUTPUT)
        loaded = Registry((base,), fixtures.FAMILIES, (variant(),))
        forged = dataclasses.replace(variant(), input_sha256="0" * 64)
        loaded._variants["ui"] = forged
        decision = loaded.decide(self.identity, True, "ui")
        self.assertEqual(decision.code, "VARIANT_MISMATCH")


class Pipeline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.input = self.root / "entree.nds"
        self.input.write_bytes(ROM)
        self.adapter = fixtures.FakeAdapter(OUTPUT)
        adapters.register("fake", lambda: self.adapter)
        self.addCleanup(adapters.unregister, "fake")

    def job(self):
        return pipeline.Conversion(self.input, self.root / "out" / "sortie.nds")

    def run_it(self, reg, experimental=True, name="ui"):
        job = self.job()
        pipeline.convert(job, reg, self.root / "out", experimental, name)
        return job

    def test_variant_output_is_checked_against_its_own_hash(self):
        job = self.run_it(registry(variant()))
        self.assertEqual(job.output_identity.sha256, fixtures.sha256(OUTPUT))
        self.assertEqual(job.output_path.read_bytes(), OUTPUT)

    def test_a_wrong_output_is_refused_and_not_published(self):
        self.adapter.output = BASE_OUTPUT
        job = self.job()
        with self.assertRaises(EngineFailure) as caught:
            pipeline.convert(job, registry(variant()), self.root / "out", True, "ui")
        self.assertEqual(caught.exception.code, "OUTPUT_MISMATCH")
        self.assertFalse(job.output_path.exists())

    def test_without_the_flag_nothing_runs(self):
        job = self.job()
        with self.assertRaises(Refusal) as caught:
            pipeline.convert(job, registry(variant()), self.root / "out", False, "ui")
        self.assertEqual(caught.exception.code, "EXPERIMENTAL_NOT_ALLOWED")
        self.assertEqual(self.adapter.calls, 0)

    def test_default_conversion_ignores_the_variant(self):
        self.adapter.output = BASE_OUTPUT
        job = pipeline.Conversion(self.input, self.root / "out" / "base.nds")
        pipeline.convert(job, registry(variant()), self.root / "out")
        self.assertEqual(job.output_identity.sha256, fixtures.sha256(BASE_OUTPUT))

    def test_report_names_the_variant_and_claims_no_validation(self):
        job = self.run_it(registry(variant()))
        document = report.build(job, report.CONVERTED)
        self.assertEqual(document["profile"]["variant"], "ui")
        self.assertEqual(document["profile"]["validations"], [])

    def test_default_report_has_no_variant_field(self):
        self.adapter.output = BASE_OUTPUT
        job = pipeline.Conversion(self.input, self.root / "out" / "base.nds")
        pipeline.convert(job, registry(variant()), self.root / "out")
        self.assertNotIn("variant", report.build(job, report.CONVERTED)["profile"])


class Adapter(unittest.TestCase):
    def setUp(self):
        self.adapter = get_adapter("hgss_1screen")
        _onescreen, self.rom, self.labels, self.themes = module._load()
        self.options = copy.deepcopy(Registry.load().profiles[0].transform)

    def test_default_path_never_enters_a_layer(self):
        def fake(data, log, auto_battle, theme):
            self.assertEqual(theme, "heartgold")
            self.assertIs(self.labels._startmenu, upstream)
            return b"out"
        upstream = self.labels._startmenu
        with mock.patch.object(self.rom, "patch", fake):
            self.adapter.convert(b"in", self.options)

    def test_layer_is_active_during_the_patch_only(self):
        seen = []

        def fake(data, log, auto_battle, theme):
            seen.append(theme)
            self.assertIn(theme, self.themes.THEMES)
            self.assertIsNot(self.labels._startmenu, upstream)
            return b"out"
        upstream = self.labels._startmenu
        self.options["ui_layer"] = "crossover-x1"
        with mock.patch.object(self.rom, "patch", fake):
            self.assertEqual(self.adapter.convert(b"in", self.options).data, b"out")
        self.assertEqual(seen, ["osc-crossover-x1"])
        self.assertIs(self.labels._startmenu, upstream)

    def test_upstream_is_restored_after_a_failure(self):
        upstream = self.labels._startmenu
        self.options["ui_layer"] = "crossover-x1"
        with mock.patch.object(self.rom, "patch", side_effect=ValueError("blob trop grand")):
            with self.assertRaises(EngineFailure) as caught:
                self.adapter.convert(b"in", self.options)
        self.assertEqual(caught.exception.code, "ADAPTER_FAILED")
        self.assertIs(self.labels._startmenu, upstream)
        self.assertNotIn("osc-crossover-x1", self.themes.THEMES)

    def test_unknown_layer_is_refused_by_preflight(self):
        self.options["ui_layer"] = "autre"
        with self.assertRaises(Refusal) as caught:
            self.adapter.preflight(self.options)
        self.assertEqual(caught.exception.code, "PROFILE_OPTION_INVALID")

    def test_unknown_layer_never_falls_back_to_the_default(self):
        self.options["ui_layer"] = "autre"
        with mock.patch.object(self.rom, "patch") as patched:
            with self.assertRaises(EngineFailure):
                self.adapter.convert(b"in", self.options)
        patched.assert_not_called()

    def test_preflight_names_the_layer(self):
        self.options["ui_layer"] = "crossover-x1"
        self.assertEqual(self.adapter.preflight(self.options)["ui_layer"], "crossover-x1")

    def test_default_preflight_has_no_layer_field(self):
        self.assertNotIn("ui_layer", self.adapter.preflight(self.options))

    def test_without_a_resource_set_nothing_is_replaced(self):
        with mock.patch.object(self.rom, "patch", return_value=b"out"), \
                mock.patch.object(module.resources, "apply") as applied:
            self.assertEqual(self.adapter.convert(b"in", self.options).data, b"out")
        applied.assert_not_called()

    def test_resources_apply_to_the_patched_image(self):
        self.options["resource_set"] = hgss_resources.XMENU_NO_BAND
        changes = ((13, 251, 231),)
        with mock.patch.object(self.rom, "patch", return_value=b"out"), \
                mock.patch.object(module.resources, "apply", return_value=(b"new", changes)) as applied:
            result = self.adapter.convert(b"in", self.options)
        self.assertEqual(result.data, b"new")
        self.assertEqual(applied.call_args.args[0], b"out")
        self.assertIs(applied.call_args.args[1],
                      hgss_resources.RESOURCE_SETS[hgss_resources.XMENU_NO_BAND])
        self.assertIn("  Resource : a/0/1/4 #13, 251 -> 231 bytes, in place", result.log)
        self.assertEqual(result.degradations, ())

    def test_unexpected_resource_is_a_refusal(self):
        self.options["resource_set"] = hgss_resources.XMENU_NO_BAND
        problem = module.resources.ResourceError("RESOURCE_HASH_MISMATCH", "Membre 13.")
        with mock.patch.object(self.rom, "patch", return_value=b"out"), \
                mock.patch.object(module.resources, "apply", side_effect=problem):
            with self.assertRaises(Refusal) as caught:
                self.adapter.convert(b"in", self.options)
        self.assertEqual(caught.exception.code, "RESOURCE_HASH_MISMATCH")

    def test_a_rom_without_the_archive_is_refused(self):
        self.options["resource_set"] = hgss_resources.XMENU_NO_BAND
        with mock.patch.object(self.rom, "patch", return_value=b"out"):
            with self.assertRaises(Refusal) as caught:
                self.adapter.convert(b"in", self.options)
        self.assertEqual(caught.exception.code, "RESOURCE_FORMAT_INVALID")

    def test_unknown_resource_set_is_refused_by_preflight(self):
        self.options["resource_set"] = "autre"
        with self.assertRaises(Refusal) as caught:
            self.adapter.preflight(self.options)
        self.assertEqual(caught.exception.code, "PROFILE_OPTION_INVALID")

    def test_unknown_resource_set_never_falls_back(self):
        self.options["resource_set"] = "autre"
        with mock.patch.object(self.rom, "patch", return_value=b"out"):
            with self.assertRaises(EngineFailure):
                self.adapter.convert(b"in", self.options)

    def test_preflight_names_the_resource_set(self):
        self.options["resource_set"] = hgss_resources.XMENU_NO_BAND
        self.assertEqual(self.adapter.preflight(self.options)["resource_set"],
                         hgss_resources.XMENU_NO_BAND)

    def test_default_preflight_has_no_resource_field(self):
        self.assertNotIn("resource_set", self.adapter.preflight(self.options))

    def test_without_a_code_patch_nothing_is_wrapped(self):
        self.options["ui_layer"] = "crossover-x1"
        with mock.patch.object(self.rom, "patch", return_value=b"out"), \
                mock.patch.object(hgss_code, "applied") as applied, \
                mock.patch.object(hgss_code, "verify") as verified:
            self.adapter.convert(b"in", self.options)
        applied.assert_not_called()
        verified.assert_not_called()

    def test_the_code_patch_is_active_during_the_patch_and_verified_after(self):
        order = []
        upstream_find = self.rom.sites.find

        def fake(data, log, auto_battle, theme):
            order.append("patch")
            self.assertIsNot(self.rom.sites.find, upstream_find)
            return b"out"
        self.options.update(ui_layer="gba-compact-grid", code_patch_set=hgss_code.BATTLE_GRID)
        with mock.patch.object(self.rom, "patch", fake), \
                mock.patch.object(hgss_code, "verify", side_effect=lambda *a: order.append("verify")) as verified:
            self.assertEqual(self.adapter.convert(b"in", self.options).data, b"out")
        self.assertEqual(order, ["patch", "verify"])
        self.assertEqual(verified.call_args.args,
                         (b"out", hgss_code.PATCH_SETS[hgss_code.BATTLE_GRID]))
        self.assertIs(self.rom.sites.find, upstream_find)

    def test_a_refused_code_patch_is_a_refusal_and_restores_upstream(self):
        upstream_find = self.rom.sites.find
        problem = hgss_code.CodePatchError(hgss_code.HASH_MISMATCH, "Overlay 12.")
        self.options.update(ui_layer="gba-compact-grid", code_patch_set=hgss_code.BATTLE_GRID)
        with mock.patch.object(self.rom, "patch", side_effect=problem):
            with self.assertRaises(Refusal) as caught:
                self.adapter.convert(b"in", self.options)
        self.assertEqual(caught.exception.code, hgss_code.HASH_MISMATCH)
        self.assertIs(self.rom.sites.find, upstream_find)
        self.assertNotIn("osc-gba-compact-grid", self.themes.THEMES)

    def test_a_failed_verification_is_a_refusal(self):
        self.options.update(ui_layer="gba-compact-grid", code_patch_set=hgss_code.BATTLE_GRID)
        problem = hgss_code.CodePatchError(hgss_code.NOT_APPLIED, "Overlay 12.")
        with mock.patch.object(self.rom, "patch", return_value=b"out"), \
                mock.patch.object(hgss_code, "verify", side_effect=problem):
            with self.assertRaises(Refusal) as caught:
                self.adapter.convert(b"in", self.options)
        self.assertEqual(caught.exception.code, hgss_code.NOT_APPLIED)

    def test_unknown_code_patch_is_refused_by_preflight(self):
        self.options.update(ui_layer="gba-compact-grid", code_patch_set="autre")
        with self.assertRaises(Refusal) as caught:
            self.adapter.preflight(self.options)
        self.assertEqual(caught.exception.code, "PROFILE_OPTION_INVALID")

    def test_a_code_patch_without_its_layer_is_refused_by_preflight(self):
        self.options["code_patch_set"] = hgss_code.BATTLE_GRID
        with self.assertRaises(Refusal) as caught:
            self.adapter.preflight(self.options)
        self.assertEqual(caught.exception.code, "PROFILE_OPTION_INVALID")

    def test_unknown_code_patch_never_falls_back(self):
        self.options.update(ui_layer="gba-compact-grid", code_patch_set="autre")
        with mock.patch.object(self.rom, "patch") as patched:
            with self.assertRaises(EngineFailure):
                self.adapter.convert(b"in", self.options)
        patched.assert_not_called()

    def test_a_code_patch_without_its_layer_never_runs_the_default_path(self):
        self.options["code_patch_set"] = hgss_code.BATTLE_GRID
        with mock.patch.object(self.rom, "patch") as patched:
            with self.assertRaises(EngineFailure):
                self.adapter.convert(b"in", self.options)
        patched.assert_not_called()

    def test_preflight_names_the_code_patch(self):
        self.options.update(ui_layer="gba-compact-grid", code_patch_set=hgss_code.BATTLE_GRID)
        self.assertEqual(self.adapter.preflight(self.options)["code_patch_set"],
                         hgss_code.BATTLE_GRID)

    def test_default_preflight_has_no_code_patch_field(self):
        self.assertNotIn("code_patch_set", self.adapter.preflight(self.options))

    def test_labels_failure_is_seen_as_a_degradation(self):
        self.assertEqual(module.find_degradations(["  Labels   : NOT BUILT - trop large"]),
                         ("labels",))


class Cli(unittest.TestCase):
    def test_flags_are_optional(self):
        args = cli.build_parser().parse_args(["convert", "x.nds"])
        self.assertIsNone(args.variant)
        self.assertFalse(args.experimental)

    def test_flags_are_read(self):
        args = cli.build_parser().parse_args(["convert", "x.nds", "--experimental",
                                              "--variant", "crossover-x1"])
        self.assertEqual(args.variant, "crossover-x1")
        self.assertTrue(args.experimental)

    def test_check_takes_a_variant(self):
        self.assertEqual(cli.build_parser().parse_args(["check", "x.nds", "--variant", "v"]).variant,
                         "v")


class Files(unittest.TestCase):
    def test_variant_file_is_in_its_own_folder(self):
        self.assertTrue((PROFILES_DIR / "variants" / "IPKF-f0901656-crossover-x1.toml").is_file())


if __name__ == "__main__":
    unittest.main()
