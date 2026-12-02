# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Integration EXPERIMENTALE de SoulSilver FR (plan M1 a M8, garde G1), sur fixtures INOFFENSIVES.

Aucune ROM de jeu : le "faux SoulSilver" est un conteneur de test (code IPGF, aucun contenu de jeu). Verifie :
- garde G1 : un adaptateur EXPERIMENTAL ne peut servir qu'un profil ou une variante EXPERIMENTAL, au chargement,
  a la construction directe du registre, dans le contrat, et en derniere barriere dans le pipeline ;
- dossier `profiles/experimental/` : charge apres les profils standard, toujours EXPERIMENTAL ;
- profil livre IPGF-ba78f6ff : EXPERIMENTAL, empreintes d'entree et de sortie exactes, refus sans demande ;
- catalogue standard sans SoulSilver ; inspection d'une ROM precise : sortie experimentale a confirmer ;
- parcours CLI, service, application (sans fenetre) : rien sans --experimental ou confirmation ;
- arguments transmis a l'amont epingles (theme soulsilver, combat automatique, aucune couche HeartGold).
"""

import contextlib
import dataclasses
import hashlib
import io
import pathlib
import shutil
import tempfile
import unittest
from unittest import mock

from osc import adapters, cli, compat, pipeline, registry as reg, service
from osc.adapters import hgss_1screen, hgss_ss_1screen as ss, hgss_ss_spec as ssspec
from osc.app import headless
from osc.errors import Refusal, RegistryError
from osc.identify import describe
from osc.registry import EXPERIMENTAL, PARTIALLY_SUPPORTED, SUPPORTED, Decision, Registry

from .test_soulsilver_adapter import TRANSFORM, fake_ss, profile_toml

SHIPPED = "IPGF-ba78f6ff"
SHIPPED_IN = "bd224ab12e954c6469abcad66415a3dbeda68cebb14f66db4e29f4460f7502ca"
SHIPPED_IN_SHA1 = "ba78f6fff3fc1e32aff8fcc4707a2da1ec996f7c"
SHIPPED_OUT = "13faa035c9810b640b3cdce1b29d45b1d7eca6919c028d2f01a8bb319c036c5e"
VALIDATION = '\n[[validations]]\nid = "ESSAI"\nresult = "PASS_LIMITED"\nenvironment = "essai"\n'


def qualified_toml(data: bytes, status: str) -> str:
    """Un profil SoulSilver NON experimental, avec validation et sortie exacte : ce que G1 doit refuser."""
    text = profile_toml(data).replace('status = "EXPERIMENTAL"', f'status = "{status}"')
    return text.replace("[rom]", 'demonstrated = ["essai"]\n' + VALIDATION + "\n[rom]") \
        + f'\n[output]\nsize = {len(data)}\nsha256 = "{"3" * 64}"\n'


class Workspace(unittest.TestCase):
    def dir(self) -> pathlib.Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = pathlib.Path(tmp.name)
        shutil.copy(reg.PROFILES_DIR / reg.FAMILIES_FILE, d / reg.FAMILIES_FILE)
        return d

    def fake_registry(self, data: bytes):
        d = self.dir()
        (d / "ss.toml").write_text(profile_toml(data), encoding="utf-8")
        rom = d / "faux-ss.nds"
        rom.write_bytes(data)
        return Registry.load(d), rom, d


# G1 au registre : chargement, construction directe, variantes --------------------------------------------------
class G1_Registry(Workspace):
    def test_a_qualified_profile_with_validations_is_refused_for_the_experimental_adapter(self):
        data = fake_ss()
        for status in (PARTIALLY_SUPPORTED, SUPPORTED):
            with self.subTest(status=status):
                d = self.dir()
                (d / "ss.toml").write_text(qualified_toml(data, status), encoding="utf-8")
                with self.assertRaises(RegistryError) as ctx:
                    Registry.load(d)
                self.assertIn("hgss_ss_1screen", str(ctx.exception))
                self.assertIn(EXPERIMENTAL, str(ctx.exception))

    def test_building_the_registry_directly_cannot_bypass_the_guard(self):
        registry, _rom, _d = self.fake_registry(fake_ss())
        profile = dataclasses.replace(registry.profiles[0], status=SUPPORTED,
                                      validations=({"id": "ESSAI", "result": "PASS"},))
        with self.assertRaises(RegistryError):
            Registry([profile], registry.families, ())

    def test_a_variant_of_the_experimental_adapter_must_be_experimental(self):
        registry, _rom, _d = self.fake_registry(fake_ss())
        base = registry.profiles[0]
        hg_variant = Registry.load().variants[0]
        variant = dataclasses.replace(hg_variant, id="essai-ss", profile=base.id, input_sha256=base.sha256,
                                      status=PARTIALLY_SUPPORTED, output_sha256="4" * 64)
        with self.assertRaises(RegistryError) as ctx:
            Registry([base], registry.families, [variant])
        self.assertIn("essai-ss", str(ctx.exception))
        self.assertIn(EXPERIMENTAL, str(ctx.exception))

    def test_the_experimental_folder_only_accepts_experimental_profiles(self):
        d = self.dir()
        (d / reg.EXPERIMENTAL_DIR).mkdir()
        # Meme pour un adaptateur NON experimental : le dossier impose son statut.
        text = qualified_toml(fake_ss(code=b"IPKF"), PARTIALLY_SUPPORTED).replace(
            'game_code = "IPGF"', 'game_code = "IPKF"').replace("hgss_ss_1screen", "hgss_1screen")
        (d / reg.EXPERIMENTAL_DIR / "hg.toml").write_text(text, encoding="utf-8")
        with self.assertRaises(RegistryError) as ctx:
            Registry.load(d)
        self.assertIn(reg.EXPERIMENTAL_DIR, str(ctx.exception))


# G1 au contrat et dans le pipeline -----------------------------------------------------------------------------
class G1_ContractAndPipeline(Workspace):
    def test_the_contract_refuses_a_qualified_or_default_soulsilver_output(self):
        contract = compat.from_registry(Registry.load(), SHIPPED)
        self.assertEqual(compat.validate(contract), [])
        for changes in ({"status": SUPPORTED}, {"status": PARTIALLY_SUPPORTED}, {"default": True}):
            with self.subTest(**changes):
                bad = dataclasses.replace(contract, outputs=tuple(dataclasses.replace(o, **changes)
                                                                  for o in contract.outputs))
                self.assertTrue(any("experimental" in b for b in compat.validate(bad)))

    def test_the_pipeline_refuses_even_if_a_decision_claims_supported(self):
        data = fake_ss()
        registry, rom, d = self.fake_registry(data)
        forged = dataclasses.replace(registry.profiles[0], status=SUPPORTED)
        out = d / "sorties"
        job = pipeline.Conversion(input_path=rom, output_path=out / "ss.nds")
        with mock.patch.object(registry, "decide",
                               return_value=Decision(SUPPORTED, "PROFILE_MATCH", "forge", forged)), \
                mock.patch.object(ss.HgssSs1ScreenAdapter, "convert") as convert:
            with self.assertRaises(Refusal) as ctx:
                pipeline.convert(job, registry, output_root=out, allow_experimental=False)
        self.assertEqual(ctx.exception.code, "EXPERIMENTAL_NOT_ALLOWED")
        convert.assert_not_called()
        self.assertEqual(rom.read_bytes(), data)
        self.assertEqual(sorted(out.rglob("*.nds")) if out.exists() else [], [])


# Profil livre ---------------------------------------------------------------------------------------------------
class ShippedProfile(unittest.TestCase):
    def setUp(self):
        self.registry = Registry.load()
        self.profile = next(p for p in self.registry.profiles if p.id == SHIPPED)

    def identity(self, sha256=SHIPPED_IN, sha1=SHIPPED_IN_SHA1):
        return dataclasses.replace(describe(fake_ss()), sha256=sha256, sha1=sha1, size=134217728)

    def test_it_is_strictly_experimental_with_exact_fingerprints(self):
        p = self.profile
        self.assertEqual((p.status, p.adapter, p.game_code, p.default_variant), (EXPERIMENTAL, ss.NAME, "IPGF", None))
        self.assertEqual((p.sha256, p.sha1, p.size), (SHIPPED_IN, SHIPPED_IN_SHA1, 134217728))
        self.assertEqual((p.output_sha256, p.output_size), (SHIPPED_OUT, 127410376))
        self.assertEqual(p.transform["theme"], "soulsilver")
        self.assertFalse(set(p.transform) & ssspec.HG_ONLY_KEYS)
        self.assertTrue(any("EXPERIMENTAL" in x for x in p.limitations))
        self.assertTrue(any("humain" in x for x in p.limitations))

    def test_it_lives_in_the_experimental_folder_after_heartgold(self):
        self.assertTrue((reg.PROFILES_DIR / reg.EXPERIMENTAL_DIR / f"{SHIPPED}.toml").is_file())
        self.assertFalse((reg.PROFILES_DIR / f"{SHIPPED}.toml").exists())
        self.assertEqual(self.registry.profiles[0].id, "IPKF-f0901656")
        source = (reg.PROFILES_DIR / reg.EXPERIMENTAL_DIR / f"{SHIPPED}.toml").read_bytes()
        self.assertEqual(self.profile.source_sha256, hashlib.sha256(source).hexdigest())

    def test_never_converted_without_an_explicit_request(self):
        self.assertEqual(self.registry.decide(self.identity()).code, "EXPERIMENTAL_NOT_ALLOWED")
        self.assertFalse(self.registry.decide(self.identity()).convertible)
        self.assertEqual(self.registry.decide(self.identity(), allow_experimental=True).code, "PROFILE_MATCH")

    def test_an_unknown_or_unauthorised_soulsilver_dump_is_always_refused(self):
        for sha256 in ("0" * 64, hashlib.sha256(fake_ss()).hexdigest()):
            for allow in (False, True):
                with self.subTest(sha=sha256[:4], allow=allow):
                    decision = self.registry.decide(self.identity(sha256=sha256), allow_experimental=allow)
                    self.assertEqual(decision.code, "ROM_UNKNOWN")
        mismatch = self.identity(sha1="0" * 40)
        self.assertEqual(self.registry.decide(mismatch, allow_experimental=True).code, "PROFILE_MISMATCH")

    def test_no_heartgold_dump_can_reach_the_soulsilver_profile(self):
        hg = self.registry.profiles[0]
        identity = dataclasses.replace(describe(fake_ss(code=b"IPKF")), sha256=hg.sha256, sha1=hg.sha1,
                                       size=hg.size)
        decision = self.registry.decide(identity, allow_experimental=True)
        self.assertEqual(decision.profile.id, hg.id)
        self.assertEqual(decision.profile.adapter, "hgss_1screen")


# Catalogue, service, application, CLI --------------------------------------------------------------------------
class Paths(Workspace):
    def test_the_standard_user_catalogue_is_heartgold_alone(self):
        shipped = Registry.load()
        self.assertEqual([e["code"] for e in compat.user_catalog(shipped)], ["IPKF"])
        both = compat.user_catalog(shipped, include_experimental=True)
        self.assertEqual([e["code"] for e in both], ["IPKF", "IPGF"])
        # base experimentale + variantes experimentales `barre-attaques` et `curseur-combat`, jamais par defaut
        self.assertEqual([o["statut"] for o in both[1]["sorties"]], [EXPERIMENTAL, EXPERIMENTAL, EXPERIMENTAL])

    def test_the_service_offers_it_only_as_an_experimental_output_to_confirm(self):
        registry, rom, d = self.fake_registry(fake_ss())
        inspection = service.inspect(rom, registry)
        self.assertTrue(inspection.supported)
        self.assertEqual([(o.name, o.experimental, o.default) for o in inspection.outputs],
                         [(ssspec.BASE_OUTPUT_NAME, True, False)])
        out = d / "sorties"
        out.mkdir()
        result = service.run(inspection, ssspec.BASE_OUTPUT_NAME, out, "ss.nds", registry=registry,
                             reports_root=d / "rapports")          # `run` ne leve jamais : il rend un resultat
        self.assertFalse(result.ok)
        self.assertEqual(result.code, "EXPERIMENTAL_NOT_CONFIRMED")
        self.assertIsNone(result.output_sha256)
        self.assertEqual(list(out.iterdir()), [])

    def test_the_application_requires_the_confirmation(self):
        registry, rom, d = self.fake_registry(fake_ss())
        (d / "sorties").mkdir()
        text = io.StringIO()
        code = headless.convertir(rom, d / "sorties", experimental=False, out=text,
                                  registry_factory=lambda: registry, reports_root=d / "rapports")
        self.assertEqual(code, 2)
        self.assertIn("cochez la confirmation", text.getvalue())
        self.assertIn("experimentale", text.getvalue().lower())
        self.assertEqual(list((d / "sorties").iterdir()), [])

    def test_the_cli_refuses_without_the_flag_and_says_how(self):
        registry, rom, _d = self.fake_registry(fake_ss())
        with mock.patch.object(cli.Registry, "load", return_value=registry):
            for flags, expected, hint in (([], cli.EXIT_REFUSED, True), (["--experimental"], cli.EXIT_OK, False)):
                with self.subTest(flags=flags):
                    text = io.StringIO()
                    with contextlib.redirect_stdout(text):
                        code = cli.main(["check", str(rom), *flags])
                    self.assertEqual(code, expected)
                    self.assertEqual(cli.EXPERIMENTAL_HINT in text.getvalue(), hint)

    def test_the_cli_lists_soulsilver_only_on_request(self):
        for flags, present in (([], False), (["--experimental"], True)):
            text = io.StringIO()
            with contextlib.redirect_stdout(text):
                self.assertEqual(cli.main(["adapters", *flags]), cli.EXIT_OK)
            self.assertEqual("hgss_ss_1screen" in text.getvalue(), present)
            self.assertIn("hgss_1screen", text.getvalue())


# Arguments transmis a l'amont (F1, mutants MU1 et MU2) ---------------------------------------------------------
class UpstreamArguments(unittest.TestCase):
    def test_soulsilver_reaches_the_upstream_with_its_own_theme_and_no_layer(self):
        calls = []

        class FakeRom:
            @staticmethod
            def patch(data, log, auto_battle, theme):
                calls.append({"auto_battle": auto_battle, "theme": theme})
                return bytes(data) + b"OSC"

        with mock.patch.object(hgss_1screen, "_load", return_value=(None, FakeRom, None, None)), \
                mock.patch.object(hgss_1screen.ui, "get_layer") as layer:
            out = ss.HgssSs1ScreenAdapter().convert(fake_ss(), TRANSFORM)
        self.assertEqual(calls, [{"auto_battle": True, "theme": "soulsilver"}])
        layer.assert_not_called()
        self.assertEqual([s.stage for s in out.stages], ["upstream_patch"])


if __name__ == "__main__":
    unittest.main()
