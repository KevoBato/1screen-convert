"""Registre des adaptateurs et contrat d'extension : declarations, ambiguites, isolation."""

import dataclasses
import unittest

from osc import adapters, identify, registry
from osc.adapters import hgss_spec, synthetic_demo as synth
from osc.adapters.spec import (AdapterSpec, DisplayPolicy, InputPolicy, Marker, MemoryRegion, SpecError,
                               check_spec, resident_layout)

HG = hgss_spec.SPEC


def spec(**changes):
    return dataclasses.replace(synth.SPEC, **changes)


class Declarations(unittest.TestCase):
    def test_both_shipped_declarations_are_coherent(self):
        check_spec(HG)
        check_spec(synth.SPEC)

    def test_every_incoherence_is_refused(self):
        bad = {
            "nom": dict(name="X!"),
            "code": dict(game_codes=frozenset({"osc"})),
            "aucun code": dict(game_codes=frozenset()),
            "adapter hors profil": dict(profile_keys=frozenset({"fixture_version"})),
            "variante change l'adaptateur": dict(variant_keys=frozenset({"adapter", "tag"})),
            "etape en double": dict(stages=("tag", "tag")),
            "obligatoire inconnue": dict(required_stages=("absente",)),
            "obligatoires dans le desordre": dict(required_stages=("tag", "fixture_check")),
            "zones qui se chevauchent": dict(regions=(MemoryRegion("a", 0, 10, "libre"),
                                                      MemoryRegion("b", 5, 20, "libre"))),
            "zone vide": dict(regions=(MemoryRegion("a", 10, 10, "libre"),)),
            "proprietaire inconnu": dict(regions=(MemoryRegion("a", 0, 10, "autre"),)),
            "synthetique non experimental": dict(experimental=False),
            "marqueurs en double": dict(markers=(Marker("m", lambda a: None), Marker("m", lambda a: None))),
        }
        for label, change in bad.items():
            with self.subTest(label):
                with self.assertRaises(SpecError):
                    check_spec(spec(**change))


class Catalogue(unittest.TestCase):
    def test_the_default_catalogue_is_heartgold_alone(self):
        self.assertEqual([s.name for s in adapters.specs(include_synthetic=True)], ["hgss_1screen"])
        self.assertIsNone(adapters.spec_for(synth.NAME))

    def test_heartgold_serves_ipkf_and_nothing_else(self):
        self.assertEqual(HG.game_codes, frozenset({"IPKF"}))
        for code in ("IPGF", "IPKE", "CPUF", "ADAF", "IRBF", "IREF", "OSCZ"):
            self.assertFalse(HG.accepts(code), code)
        self.assertIs(adapters.for_game_code("IPKF"), HG)
        # IPGF appartient a l'adaptateur SoulSilver livre EXPERIMENTAL, jamais a HeartGold.
        ss = adapters.for_game_code("IPGF")
        self.assertIsNot(ss, HG)
        self.assertEqual((ss.name, ss.experimental, ss.synthetic), ("hgss_ss_1screen", True, False))

    def test_installed_synthetic_adapter_is_hidden_from_users(self):
        remove = synth.install()
        try:
            self.assertEqual([s.name for s in adapters.specs()], ["hgss_1screen"])
            self.assertEqual(len(adapters.specs(include_synthetic=True)), 2)
            self.assertIs(adapters.for_game_code("OSCZ"), synth.SPEC)
        finally:
            remove()
        self.assertIsNone(adapters.for_game_code("OSCZ"))

    def test_a_game_code_belongs_to_one_adapter(self):
        with self.assertRaises(SpecError):
            adapters.register_spec(spec(name="pirate", game_codes=frozenset({"IPKF"}),
                                        base_output_name="pirate-base"), synth.SyntheticDemoAdapter)
        self.assertIsNone(adapters.spec_for("pirate"))

    def test_a_name_and_a_base_name_belong_to_one_adapter(self):
        with self.assertRaises(SpecError):
            adapters.register_spec(spec(name="hgss_1screen", game_codes=frozenset({"ZZZZ"})), object)
        with self.assertRaises(SpecError):
            adapters.register_spec(spec(name="autre", game_codes=frozenset({"ZZZZ"}),
                                        base_output_name=HG.base_output_name), object)

    def test_a_declared_adapter_cannot_be_replaced_or_removed(self):
        with self.assertRaises(SpecError):
            adapters.register("hgss_1screen", object)
        with self.assertRaises(SpecError):
            adapters.unregister_spec("hgss_1screen")
        self.assertIsNotNone(adapters.get_adapter("hgss_1screen"))

    def test_the_legacy_path_still_works(self):
        adapters.register("fake-legacy", lambda: "ok")
        self.addCleanup(adapters.unregister, "fake-legacy")
        self.assertEqual(adapters.get_adapter("fake-legacy"), "ok")
        self.assertIsNone(adapters.spec_for("fake-legacy"))


class HeartGoldBehindItsAdapter(unittest.TestCase):
    """Ce qui a quitte le coeur garde exactement sa valeur."""

    def test_variant_keys_are_the_historical_four(self):
        self.assertEqual(HG.variant_keys, {"ui_layer", "resource_set", "code_patch_set", "resident_patch_set"})
        # AN04-FIX : SoulSilver declare une cle de plus (`hook_patch_set`) ; HeartGold garde ses quatre.
        # LAB HGSS BAR : SoulSilver declare aussi `move_bar_set` (barre des attaques, experimentale).
        self.assertEqual(registry.VARIANT_TRANSFORM_KEYS, set(HG.variant_keys) | {"hook_patch_set", "move_bar_set"})

    def test_the_base_name_is_the_historical_name(self):
        self.assertEqual(HG.base_output_name, registry.HISTORICAL)

    def test_the_marker_constants_kept_their_value(self):
        self.assertEqual(identify.PAYLOAD_MAGIC, b"1SGS")
        self.assertEqual(identify.LABELS_MAGIC, b"1SLB")
        self.assertEqual(identify.MAX_PAYLOAD_VERSION, 0xFFFF)
        self.assertEqual([m.name for m in adapters.markers()], ["1ScreenHGSS"])

    def test_the_itcm_regions_are_those_of_x8(self):
        from osc.adapters import hgss_resident
        x8 = hgss_resident.PATCH_SETS[hgss_resident.POKEGEAR_PHONE_SWAP]
        free = HG.region("itcm-libre")
        self.assertEqual((free.start, free.end), (x8.load_addr, x8.itcm_end))
        self.assertEqual(HG.region("itcm-charge-utile").start, x8.payload_addr)
        self.assertEqual(resident_layout(HG, HG.residents()), [])
        self.assertEqual([(m.name, m.start, m.size) for m in HG.residents()],
                         [("pokegear-phone-swap", 0x01FFF870, 832)])

    def test_the_core_names_no_heartgold_address(self):
        import pathlib
        core = pathlib.Path(registry.__file__).parent
        for name in ("identify.py", "registry.py", "pipeline.py", "report.py", "compat.py", "cli.py"):
            text = (core / name).read_text(encoding="utf-8")
            for needle in ("0x01FF", "0x0200", "1SGS", "POWCNT", "IPKF", "onescreen"):
                self.assertNotIn(needle, text, f"{name} : {needle}")
        for name in ("__init__.py", "spec.py"):
            text = (core / "adapters" / name).read_text(encoding="utf-8")
            self.assertNotIn("0x01FF", text)
            self.assertNotIn("1SGS", text)


class HeartGoldTrace(unittest.TestCase):
    """La trace rendue par l'adaptateur HeartGold respecte sa declaration (sans ROM : etapes simulees)."""

    def test_the_x8_path_traces_its_three_stages(self):
        from unittest import mock
        from osc.adapters import hgss_1screen as module, hgss_resident
        from osc.adapters.spec import check_trace
        x8 = {**registry.Registry.load().profiles[0].transform,
              **next(v for v in registry.Registry.load().variants if v.id == "crossover-x8").transform}
        with mock.patch.object(module.Hgss1ScreenAdapter, "_patch", side_effect=lambda *a, **k: b"x7a"), \
                mock.patch.object(module.Hgss1ScreenAdapter, "_apply_resources",
                                  side_effect=lambda out, log, t: b"x7"), \
                mock.patch.object(hgss_resident, "apply", side_effect=lambda out, chosen: b"x8"), \
                mock.patch.object(module, "_load", return_value=(None, None, None, None)):
            result = module.Hgss1ScreenAdapter().convert(b"in", x8)
        self.assertEqual([s.stage for s in result.stages], ["upstream_patch", "resources", "resident"])
        import hashlib
        self.assertEqual(check_trace(HG, result.stages, hashlib.sha256(result.data).hexdigest()), [])

    def test_the_historical_path_traces_one_stage(self):
        from unittest import mock
        from osc.adapters import hgss_1screen as module
        with mock.patch.object(module.Hgss1ScreenAdapter, "_patch", side_effect=lambda *a, **k: b"h"), \
                mock.patch.object(module, "_load", return_value=(None, None, None, None)):
            result = module.Hgss1ScreenAdapter().convert(b"in", registry.Registry.load().profiles[0].transform)
        self.assertEqual([s.stage for s in result.stages], ["upstream_patch"])


class RegistryRules(unittest.TestCase):
    def test_a_variant_cannot_borrow_the_keys_of_another_adapter(self):
        remove = synth.install()
        self.addCleanup(remove)
        shipped = registry.Registry.load()
        x7 = next(v for v in shipped.variants if v.id == "crossover-x7")
        borrowed = dataclasses.replace(x7, id="emprunt", status="EXPERIMENTAL", validations=(),
                                       transform={"tag": "alpha"}, output_sha256="2" * 64)
        with self.assertRaises(registry.RegistryError):
            registry.Registry(shipped.profiles, (), (*shipped.variants, borrowed))

    def test_each_adapter_reserves_its_own_base_name(self):
        remove = synth.install()
        self.addCleanup(remove)
        from tests.multi.support import PROFILES
        loaded = registry.Registry.load(PROFILES, allow_synthetic=True)
        clash = dataclasses.replace(loaded.variants[0], id="synthetique-base", output_sha256="3" * 64)
        with self.assertRaises(registry.RegistryError):
            registry.Registry(loaded.profiles, (), (clash,))


class Isolation(unittest.TestCase):
    def test_parameters_do_not_mix(self):
        s = synth.SPEC
        self.assertFalse(set(HG.stages) & set(s.stages))
        self.assertFalse(HG.variant_keys & s.variant_keys)
        self.assertFalse({r.name for r in HG.regions} & {r.name for r in s.regions})
        self.assertNotEqual(HG.display, s.display)
        self.assertNotEqual(HG.base_output_name, s.base_output_name)
        self.assertFalse({m.name for m in HG.markers} & {m.name for m in s.markers})

    def test_markers_recognise_only_their_own_output(self):
        fixture = synth.build_fixture()
        arm9 = fixture[synth.ARM9_OFFSET:synth.ARM9_OFFSET + synth.ARM9_SIZE]
        self.assertIsNone(hgss_spec.find_payload(arm9))
        tagged = synth.SyntheticDemoAdapter().convert(fixture, {"tag": "alpha", "fixture_version": 1}).data
        arm9 = tagged[synth.ARM9_OFFSET:synth.ARM9_OFFSET + synth.ARM9_SIZE]
        self.assertEqual(synth.find_marker(arm9), 1)
        self.assertIsNone(hgss_spec.find_payload(arm9))
        hg_like = b"\x20" * 0x100 + b"1SGS" + (36).to_bytes(4, "little") + b"1SLB"
        self.assertIsNone(synth.find_marker(hg_like))
        self.assertEqual(hgss_spec.find_payload(hg_like), 36)


if __name__ == "__main__":
    unittest.main()
