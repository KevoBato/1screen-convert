# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""MACRO-07 : adaptateur SoulSilver FR (`hgss_ss_1screen`), experimental, sur fixtures INOFFENSIVES.

Aucune ROM de jeu n'est utilisee : un "faux SoulSilver" est un conteneur synthetique (fabrique de
`synthetic_demo.build_fixture`, code de jeu IPGF, aucun contenu de jeu). La conversion reelle par l'amont n'est
donc jamais atteinte : seuls l'identification, la declaration, le registre, les refus, la trace, le non-ecrasement
de l'original, le determinisme et la non-regression HeartGold sont verifies. Groupes de la campagne : A a O.
"""

import dataclasses
import hashlib
import pathlib
import shutil
import tempfile
import unittest
from unittest import mock

from osc import adapters, compat, pipeline, registry as reg
from osc.adapters import AdapterOutput, hgss_spec, hgss_ss_1screen as ss, hgss_ss_spec as ssspec
from osc.adapters import synthetic_demo as synth
from osc.adapters.hgss_1screen import Hgss1ScreenAdapter
from osc.adapters.spec import StageTrace, check_spec
from osc.errors import EngineFailure, Refusal, RegistryError
from osc.identify import describe
from osc.registry import Registry

FAKE_TITLE = b"FAUX SS TEST"           # conteneur de test : PAS un jeu, PAS synthetique au sens du registre


def fake_ss(code=b"IPGF", revision=0) -> bytes:
    return synth.build_fixture(code=code, title=FAKE_TITLE, revision=revision)


def profile_toml(data: bytes, game_code="IPGF", theme="soulsilver", extra="") -> str:
    return f"""schema = 1
id = "TEST-{game_code}-{hashlib.sha256(data).hexdigest()[:8]}"
status = "EXPERIMENTAL"
family = "gen4-hgss"
limitations = ["Profil de TEST : conteneur synthetique, aucun jeu."]

[rom]
game = "Conteneur de test (pas un jeu)"
game_code = "{game_code}"
language = "fr"
size = {len(data)}
sha1 = "{hashlib.sha1(data).hexdigest()}"
sha256 = "{hashlib.sha256(data).hexdigest()}"

[transform]
adapter = "hgss_ss_1screen"
upstream_version = "0.3"
payload_version = 36
ndspy_version = "4.2.0"
theme = "{theme}"
auto_battle = true
allowed_degradations = []
{extra}
"""


TRANSFORM = {"adapter": "hgss_ss_1screen", "upstream_version": "0.3", "payload_version": 36,
             "ndspy_version": "4.2.0", "theme": "soulsilver", "auto_battle": True, "allowed_degradations": []}


class Registered(unittest.TestCase):
    """L'adaptateur est desormais LIVRE (EXPERIMENTAL_BUILTIN) : il est toujours enregistre."""
    def setUp(self):
        self.assertIs(adapters.spec_for(ssspec.NAME), ssspec.SPEC)


class TempRegistry(Registered):
    def write(self, data, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = pathlib.Path(tmp.name)
        shutil.copy(reg.PROFILES_DIR / reg.FAMILIES_FILE, d / reg.FAMILIES_FILE)
        (d / "ss.toml").write_text(profile_toml(data, **kw), encoding="utf-8")
        self.dir = d
        return d


# A. Detection du jeu et de la region ------------------------------------------------------------------------
class A_Detection(Registered):
    def test_the_game_code_and_region_are_read(self):
        from osc import identify
        ident = describe(fake_ss())
        self.assertEqual((ident.game_code, ident.problems), ("IPGF", ()))
        self.assertEqual((ident.region, ident.language), identify.REGIONS["F"])
        self.assertEqual(Registry.load().family_for("IPGF").name, "Pokemon SoulSilver")

    def test_the_shipped_registry_names_soulsilver_but_refuses_it(self):
        decision = Registry.load().decide(describe(fake_ss()))
        self.assertEqual(decision.code, "ROM_UNKNOWN")
        self.assertIn("SoulSilver", decision.reason)
        self.assertFalse(decision.convertible)

    def test_adapter_selection_by_game_code(self):
        self.assertIs(adapters.for_game_code("IPGF"), ssspec.SPEC)
        self.assertIs(adapters.for_game_code("IPKF"), hgss_spec.SPEC)


# B. Adaptateur SoulSilver (declaration) --------------------------------------------------------------------
class B_Declaration(unittest.TestCase):
    def test_the_declaration_is_coherent(self):
        check_spec(ssspec.SPEC)
        self.assertEqual(ssspec.SPEC.game_codes, frozenset({"IPGF"}))
        self.assertEqual(ssspec.SPEC.stages, ("upstream_patch", "move_bar"))
        self.assertTrue(ssspec.SPEC.experimental)
        self.assertFalse(ssspec.SPEC.synthetic)
        self.assertEqual(ssspec.SPEC.base_output_name, "1screenhgss-ss-historique")

    def test_shipped_experimental_but_absent_from_the_standard_catalogue(self):
        self.assertIn(ssspec.NAME, adapters.EXPERIMENTAL_BUILTIN)
        self.assertNotIn(ssspec.NAME, adapters.BUILTIN)
        self.assertEqual([s.name for s in adapters.specs()], ["hgss_1screen"])
        self.assertEqual([s.name for s in adapters.specs(include_synthetic=True)], ["hgss_1screen"])
        self.assertEqual([s.name for s in adapters.specs(include_experimental=True)],
                         ["hgss_1screen", "hgss_ss_1screen"])
        self.assertIs(adapters.for_game_code("IPGF"), ssspec.SPEC)

    def test_registration_is_idempotent_and_cannot_be_withdrawn(self):
        from osc.adapters.spec import SpecError
        ssspec.register()
        ssspec.register()
        self.assertIs(adapters.spec_for(ssspec.NAME), ssspec.SPEC)
        with self.assertRaises(SpecError):
            adapters.unregister_spec(ssspec.NAME)
        with self.assertRaises(SpecError):
            adapters.register_spec(ssspec.SPEC, ss.HgssSs1ScreenAdapter)
        self.assertIs(adapters.spec_for(ssspec.NAME), ssspec.SPEC)

    def test_no_heartgold_value_and_only_the_hook_patch_is_catalogued(self):
        self.assertEqual(ssspec.catalog(), {"ui_layer": frozenset(), "hook_patch_set": frozenset({"battle-cursor-shown"}),
                                            "move_bar_set": frozenset({"gen4-move-bar-ss"})})

    def test_the_upstream_reference_is_the_upstream_one(self):
        import sys
        from osc import vendor
        sys.path.insert(0, str(vendor.VENDOR_ROOT))
        from onescreen import rom, themes
        self.assertEqual(rom.KNOWN["IPGF"][1], ssspec.UPSTREAM_TESTED_SHA1)
        self.assertEqual(themes.BY_GAME_CODE["IPG"], ssspec.THEME)


# C. Rejet des versions inconnues -------------------------------------------------------------------------
class C_UnknownVersions(TempRegistry):
    def test_a_soulsilver_profile_cannot_claim_another_code(self):
        for code in ("IPKF", "IPGE", "IPGD"):
            with self.subTest(code=code), self.assertRaises(RegistryError):
                Registry.load(self.write(fake_ss(code.encode()), game_code=code))

    def test_the_adapter_refuses_another_header(self):
        for code in (b"IPKF", b"IPGE", b"OSCZ"):
            with self.subTest(code=code), self.assertRaises(Refusal) as ctx:
                ss.HgssSs1ScreenAdapter().convert(fake_ss(code), TRANSFORM)
            self.assertEqual(ctx.exception.code, "GAME_UNKNOWN")

    def test_an_unknown_soulsilver_dump_has_no_profile(self):
        other = fake_ss(revision=1)
        decision = Registry.load(self.write(fake_ss())).decide(describe(other), True)
        self.assertEqual(decision.code, "ROM_UNKNOWN")


# D. Transformation et trace (amont simule : aucune ROM reelle) ------------------------------------------------
def fake_upstream(self, rom, labels, themes, data, log, transform):
    log("  ROM      : simulation de test")
    return hashlib.sha256(bytes(data)).digest() + bytes(data)


class D_Transformation(Registered):
    def test_the_only_stage_is_the_upstream_patch(self):
        with mock.patch.object(Hgss1ScreenAdapter, "_patch", fake_upstream):
            out = ss.HgssSs1ScreenAdapter().convert(fake_ss(), TRANSFORM)
        self.assertEqual([s.stage for s in out.stages], ["upstream_patch"])
        self.assertEqual(out.stages[-1].sha256, hashlib.sha256(out.data).hexdigest())

    def test_a_foreign_stage_is_refused(self):
        def extra(self_, data, transform):
            return AdapterOutput(data, (), (), (StageTrace("upstream_patch", "0" * 64, 1),
                                                StageTrace("resources", "0" * 64, 1)))
        with mock.patch.object(Hgss1ScreenAdapter, "convert", extra), self.assertRaises(EngineFailure):
            ss.HgssSs1ScreenAdapter().convert(fake_ss(), TRANSFORM)

    def test_heartgold_options_are_refused_by_convert_even_without_preflight(self):
        with mock.patch.object(Hgss1ScreenAdapter, "_patch", fake_upstream):
            for key in ("ui_layer", "resource_set", "code_patch_set", "resident_patch_set"):
                with self.subTest(key=key), self.assertRaises(EngineFailure):
                    ss.HgssSs1ScreenAdapter().convert(fake_ss(), {**TRANSFORM, key: "x"})

    def test_the_real_upstream_refuses_a_container_that_is_not_a_game(self):
        with self.assertRaises((EngineFailure, Refusal)):
            ss.HgssSs1ScreenAdapter().convert(fake_ss(), TRANSFORM)


# E, F, G. Boutons, ecrans, menus : DECLARATION seulement (le comportement en jeu est NON_VERIFIED) --------------
class EFG_Declared(unittest.TestCase):
    def test_buttons_and_screens_are_declared_as_upstream(self):
        d, i = ssspec.SPEC.display, ssspec.SPEC.inputs
        self.assertEqual((d.screens, d.manual), (2, "accord L+R (hook amont)"))
        self.assertIn("observe", d.shown)
        self.assertIn("partiel", d.shown)
        self.assertIn("L et R", i.physical)
        self.assertNotIn("Pokegear", " ".join(d.contexts))       # x8 est propre a HeartGold

    def test_the_non_verified_list_names_the_gameplay(self):
        # Ce qui reste a verifier (MACRO-07) ; ce qui a ete observe est separe et ne vaut pas validation.
        joined = " ".join(ssspec.NON_VERIFIED)
        for word in ("dresseur", "capture", "Boutique", "Pokematos", "personne", "DeSmuME", "IPGF-ba78f6ff"):
            self.assertIn(word, joined)
        observed = " ".join(ssspec.OBSERVED)
        for word in ("13faa035", "menu X", "sauvegardes", "combat sauvage"):
            self.assertIn(word, observed)
        self.assertFalse(set(ssspec.OBSERVED) & set(ssspec.NON_VERIFIED))


# H. Sauvegardes : l'adaptateur ne recoit et ne rend que l'image ROM ----------------------------------------------
class H_Saves(Registered):
    def test_the_adapter_never_sees_a_save(self):
        with mock.patch.object(Hgss1ScreenAdapter, "_patch", fake_upstream):
            out = ss.HgssSs1ScreenAdapter().convert(fake_ss(), TRANSFORM)
        self.assertNotIn("sav", " ".join(out.log).lower())
        self.assertIsInstance(out.data, bytes)


# I. Fichiers invalides --------------------------------------------------------------------------------------
class I_Invalid(Registered):
    def test_short_or_garbage_headers(self):
        for data in (b"", b"\x00" * 15, b"\xff" * 0x200):
            with self.subTest(n=len(data)), self.assertRaises(Refusal):
                ss.HgssSs1ScreenAdapter().convert(data, TRANSFORM)

    def test_the_game_code_reader(self):
        self.assertEqual(ss.game_code(fake_ss()), "IPGF")
        self.assertIsNone(ss.game_code(b"\x00" * 0x10))


# J. Originaux, K. determinisme ------------------------------------------------------------------------------
class JK_OriginalsAndDeterminism(Registered):
    def test_the_input_is_never_modified_and_outputs_are_deterministic(self):
        data = bytearray(fake_ss())
        before = bytes(data)
        with mock.patch.object(Hgss1ScreenAdapter, "_patch", fake_upstream):
            a = ss.HgssSs1ScreenAdapter().convert(data, TRANSFORM)
            b = ss.HgssSs1ScreenAdapter().convert(bytes(data), TRANSFORM)
        self.assertEqual(bytes(data), before)
        self.assertEqual(a.data, b.data)


# L. Non-regression HeartGold --------------------------------------------------------------------------------
class L_HeartGold(Registered):
    def test_heartgold_is_untouched_with_soulsilver_registered(self):
        shipped = Registry.load()
        hg = shipped.profiles[0]
        self.assertEqual((hg.game_code, hg.adapter, hg.default_variant), ("IPKF", "hgss_1screen", "crossover-x7"))
        self.assertEqual(hg.sha256, "ee540ea4eff5268e8b7a85bc63db654c627dd82c25ebe921211870646b25356a")
        self.assertEqual(compat.validate(compat.from_registry(shipped, hg.id)), [])
        self.assertIs(adapters.for_game_code("IPKF"), hgss_spec.SPEC)
        self.assertEqual(adapters.spec_for("hgss_1screen"), hgss_spec.SPEC)

    def test_no_heartgold_variant_can_target_soulsilver(self):
        for v in [v for v in Registry.load().variants if v.profile == "IPKF-f0901656"]:
            self.assertTrue(set(v.transform) <= hgss_spec.SPEC.variant_keys)
            self.assertFalse(set(v.transform) <= ssspec.SPEC.variant_keys
                             and v.transform.get("ui_layer") in ssspec.catalog()["ui_layer"])


# M. CLI et GUI : le catalogue standard n'expose SoulSilver que sur demande experimentale ------------------------------
class M_Interfaces(unittest.TestCase):
    def test_the_cli_listing_is_unchanged_by_default(self):
        self.assertEqual([s.name for s in adapters.specs()], ["hgss_1screen"])

    def test_with_registration_the_listing_names_it_experimental(self):
        names = {s.name: s.experimental for s in adapters.specs(include_experimental=True)}
        self.assertEqual(names, {"hgss_1screen": False, "hgss_ss_1screen": True})


# N. Erreurs et reprise ----------------------------------------------------------------------------------------
class N_Errors(TempRegistry):
    def test_heartgold_only_options_and_wrong_theme_are_refused_before_any_work(self):
        a = ss.HgssSs1ScreenAdapter()
        for key, value in (("ui_layer", "crossover-x7"), ("resource_set", "x"), ("code_patch_set", "x"),
                           ("resident_patch_set", "x")):
            with self.subTest(key=key), self.assertRaises(Refusal) as ctx:
                a.preflight({**TRANSFORM, key: value})
            self.assertEqual(ctx.exception.code, "PROFILE_OPTION_INVALID")
            # le refus vient du garde-fou SoulSilver, AVANT toute verification de l'adaptateur HeartGold
            self.assertIn("propres a HeartGold", ctx.exception.message)
            self.assertEqual(ctx.exception.details.get("field"), key)
        with self.assertRaises(Refusal):
            a.preflight({**TRANSFORM, "theme": "heartgold"})

    def test_the_contract_rules_refuse_variants_and_foreign_themes(self):
        out = compat.Output("x", "variante", reg.EXPERIMENTAL, (("ui_layer", "crossover-x7"),), None, "0" * 64, 0)
        prof = compat.Output("p", "profil", reg.EXPERIMENTAL, (("theme", "heartgold"),), None, None, 0)
        contract = dataclasses.make_dataclass("C", [("outputs", tuple)])((out, prof))
        bad = ssspec.rules(contract)
        self.assertTrue(any("seule une variante `hook_patch_set`" in b for b in bad))
        self.assertTrue(any("theme" in b for b in bad))

    def test_experimental_profile_requires_explicit_request_and_failure_leaves_nothing(self):
        data = fake_ss()
        registry = Registry.load(self.write(data))
        decision = registry.decide(describe(data))
        self.assertEqual(decision.code, "EXPERIMENTAL_NOT_ALLOWED")
        src = self.dir / "entree.nds"
        src.write_bytes(data)
        out = self.dir / "sorties"
        job = pipeline.Conversion(input_path=src, output_path=out / "ss.nds")
        with self.assertRaises((EngineFailure, Refusal)):
            pipeline.convert(job, registry, output_root=out, allow_experimental=True)
        self.assertEqual(src.read_bytes(), data)
        leftovers = sorted(p.name for p in out.rglob("*.nds")) if out.exists() else []
        self.assertEqual(leftovers, [])


if __name__ == "__main__":
    unittest.main()
