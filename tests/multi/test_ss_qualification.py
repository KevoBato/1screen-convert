# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Qualification de SoulSilver FR (OSC-SS-QUALIFICATION-01, revu par OSC-SS-M1-TEST-INTEGRATION), sans aucune ROM.

Les tests existants couvrent la declaration, les gardes, le registre, le contrat, la CLI sans `--experimental`,
le service et l'application (test_soulsilver_adapter, test_soulsilver_integration) ainsi que le correctif
`battle-cursor-shown` (test_ss_battle_cursor). Ici, ce qui manquait :

  Q1 la variante `curseur-combat` DE BOUT EN BOUT dans le pipeline (registre temporaire, conteneur synthetique) :
     decision, conversion, sortie epinglee, publication, refus d'ecraser, original intact, mauvaise empreinte,
     garde G1 au CHARGEMENT d'une variante qualifiee ;
  Q2 les noms de variantes croises (SoulSilver sur HeartGold et inversement, nom inconnu) : refus
     `VARIANT_UNKNOWN`, au registre livre et par la CLI, chaque fois avec un temoin positif qui prouve que l'entree
     atteint bien le choix de la variante ;
  Q3 une sortie deja convertie (variante comprise) n'est jamais reconvertie ;
  Q4 quels menus de combat le correctif touche (lecture statique du hook et des etiquettes amont).

Un « faux SoulSilver » est un conteneur synthetique (code IPGF, aucun contenu de jeu) : un PASS ici n'est PAS
un PASS sur la ROM commerciale. L'ancien Q5 (« aucun fichier HeartGold modifie depuis 43aa46c ») n'est pas repris :
c'etait un controle date de la qualification, qui echouerait a toute evolution voulue de HeartGold ; la propriete
durable (HeartGold ne peut pas recevoir le correctif) est verifiee par test_ss_battle_cursor.G_HeartGold.
"""

import contextlib
import dataclasses
import hashlib
import io
import pathlib
import shutil
import struct
import tempfile
import unittest
from unittest import mock

from osc import cli, pipeline, registry as reg
from osc.adapters import hgss_hook as H
from osc.adapters import synthetic_demo as synth
from osc.adapters.hgss_1screen import Hgss1ScreenAdapter, _load
from osc.errors import EngineFailure, Refusal
from osc.identify import describe
from osc.registry import Registry
from tests import fixtures
from tests.multi.test_soulsilver_adapter import fake_ss, profile_toml

ROOT = pathlib.Path(reg.PROFILES_DIR).parent
PAYLOAD, _META = _load()[1].load_payload()
PATCH = H.PATCH_SETS[H.BATTLE_CURSOR]
HG_PROFILE = "IPKF-f0901656"
VALIDATION = '\n[[validations]]\nid = "ESSAI"\nresult = "PASS_LIMITED"\nenvironment = "essai"\n'


def upstream_like(self, rom, labels, themes, data, log, transform):
    """Amont simule, fidele a sa forme : meme en-tete IPGF, ARM9 remplace par un ARM9 qui porte la charge utile
    que `rom.load_payload()` rend A CET INSTANT (corrigee sous la variante), champs et CRC d'en-tete recalcules."""
    log("  ROM      : simulation de qualification")
    out = bytearray(data)
    arm9 = b"\x11" * 0x200 + rom.load_payload()[0] + b"\x22" * 0x20
    at = len(out)
    out += arm9
    struct.pack_into("<I", out, 0x20, at)
    struct.pack_into("<I", out, 0x2C, len(arm9))
    struct.pack_into("<I", out, 0x80, len(out))
    struct.pack_into("<H", out, 0x15E, synth.crc16(bytes(out[:0x15E])))
    return bytes(out)


def variant_toml(profile_id, input_sha, out_size, out_sha, status="EXPERIMENTAL"):
    text = f"""schema = 1
id = "curseur-combat"
profile = "{profile_id}"
status = "{status}"
input_sha256 = "{input_sha}"
limitations = ["Variante de TEST sur conteneur synthetique."]

[transform]
hook_patch_set = "battle-cursor-shown"

[output]
size = {out_size}
sha256 = "{out_sha}"
"""
    # Une variante qualifiee doit porter une validation : sans elle, le registre la refuserait pour CETTE raison,
    # et la garde G1 ne serait jamais exercee.
    return text if status == "EXPERIMENTAL" else text + VALIDATION


class Lab(unittest.TestCase):
    """Registre temporaire : un faux profil SoulSilver et sa variante `curseur-combat`, sortie calculee."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = pathlib.Path(tmp.name)
        self.data = fake_ss()
        self.patch = mock.patch.object(Hgss1ScreenAdapter, "_patch", upstream_like)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        from osc.adapters import hgss_ss_1screen as ss
        from tests.multi.test_soulsilver_adapter import TRANSFORM
        self.expected = ss.HgssSs1ScreenAdapter().convert(self.data, {**TRANSFORM, "hook_patch_set": H.BATTLE_CURSOR}).data
        self.base_out = ss.HgssSs1ScreenAdapter().convert(self.data, TRANSFORM).data

    def registry(self, out_sha=None, status="EXPERIMENTAL", with_heartgold=False):
        prof = self.d / "profils"
        if prof.exists():
            shutil.rmtree(prof)
        (prof / reg.VARIANTS_DIR).mkdir(parents=True)
        shutil.copy(reg.PROFILES_DIR / reg.FAMILIES_FILE, prof / reg.FAMILIES_FILE)
        if with_heartgold:                       # profil et variantes HeartGold LIVRES, tels quels
            shutil.copy(reg.PROFILES_DIR / f"{HG_PROFILE}.toml", prof)
            for v in (reg.PROFILES_DIR / reg.VARIANTS_DIR).glob(f"{HG_PROFILE}-*.toml"):
                shutil.copy(v, prof / reg.VARIANTS_DIR)
        text = profile_toml(self.data)
        (prof / "ss.toml").write_text(text, encoding="utf-8")
        pid = next(l.split('"')[1] for l in text.splitlines() if l.startswith("id ="))
        (prof / reg.VARIANTS_DIR / "ss-curseur.toml").write_text(
            variant_toml(pid, hashlib.sha256(self.data).hexdigest(), len(self.expected),
                         out_sha or hashlib.sha256(self.expected).hexdigest(), status), encoding="utf-8")
        return Registry.load(prof)

    def convert(self, registry, name, variant="curseur-combat", allow=True):
        src = self.d / "entree.nds"
        if not src.exists():
            src.write_bytes(self.data)
        out = self.d / "sorties"
        job = pipeline.Conversion(input_path=src, output_path=out / name)
        pipeline.convert(job, registry, output_root=out, allow_experimental=allow, variant=variant)
        return job, out / name


class Q1_EndToEnd(Lab):
    def test_the_variant_converts_publishes_and_matches_its_pin(self):
        job, path = self.convert(self.registry(), "ss-curseur.nds")
        self.assertEqual(job.output_state, pipeline.OUTPUT_PUBLISHED)
        self.assertEqual(path.read_bytes(), self.expected)
        H.verify(path.read_bytes(), PATCH)
        self.assertEqual(job.versions.get("hook_patch_set"), H.BATTLE_CURSOR)
        self.assertEqual(job.degradations, ())
        self.assertTrue(all(c["ok"] for c in job.checks), job.checks)
        self.assertEqual((self.d / "entree.nds").read_bytes(), self.data)      # original intact

    def test_the_default_output_is_untouched_and_differs_from_the_variant(self):
        job, path = self.convert(self.registry(), "ss-base.nds", variant=None)
        self.assertEqual(path.read_bytes(), self.base_out)
        self.assertNotIn(PATCH.routine, path.read_bytes())
        self.assertNotEqual(self.base_out, self.expected)
        diff =[i for i, (a, b) in enumerate(zip(self.base_out, self.expected)) if a != b]
        self.assertLessEqual(len(diff), 40)                                       # 40 octets au plus, comme labo

    def test_never_overwrites_and_never_without_the_experimental_request(self):
        r = self.registry()
        self.convert(r, "ss.nds")
        before = (self.d / "sorties" / "ss.nds").read_bytes()
        with self.assertRaises(Refusal) as ctx:
            self.convert(r, "ss.nds")
        self.assertEqual(ctx.exception.code, "OUTPUT_EXISTS")
        self.assertEqual((self.d / "sorties" / "ss.nds").read_bytes(), before)
        with self.assertRaises(Refusal) as ctx:
            self.convert(r, "autre.nds", allow=False)
        self.assertEqual(ctx.exception.code, "EXPERIMENTAL_NOT_ALLOWED")
        self.assertFalse((self.d / "sorties" / "autre.nds").exists())

    def test_a_wrong_pin_publishes_nothing(self):
        with self.assertRaises(EngineFailure) as ctx:
            self.convert(self.registry(out_sha="0" * 64), "faux.nds")
        self.assertEqual(ctx.exception.code, "OUTPUT_MISMATCH")
        self.assertEqual(sorted(p.name for p in (self.d / "sorties").glob("*")), [])

    def test_a_qualified_soulsilver_variant_cannot_load(self):
        # Variante validee et PARTIALLY_SUPPORTED : seule la garde G1 (adaptateur EXPERIMENTAL) peut la refuser.
        with self.assertRaises(reg.RegistryError) as ctx:
            self.registry(status="PARTIALLY_SUPPORTED")
        self.assertIn("hgss_ss_1screen", str(ctx.exception))
        self.assertIn("EXPERIMENTAL", str(ctx.exception))

    def test_repeated_conversions_are_identical(self):
        r = self.registry()
        _, a = self.convert(r, "a.nds")
        _, b = self.convert(r, "b.nds")
        self.assertEqual(a.read_bytes(), b.read_bytes())


class Q3_AlreadyConverted(Lab):
    def test_neither_output_is_ever_converted_again(self):
        r = self.registry()
        for out in (self.expected, self.base_out):
            with self.subTest(n=len(out)):
                for variant in (None, "curseur-combat"):
                    decision = r.decide(describe(out), True, variant)
                    self.assertFalse(decision.convertible)
                    self.assertEqual(decision.code, "ROM_ALREADY_PATCHED")


class Q2_CrossVariantNames(Lab):
    """Chaque refus est `VARIANT_UNKNOWN` (et non un dump inconnu), et un temoin positif passe dans le meme cadre."""

    def shipped_identity(self, registry, prefix, base):
        """Identite d'un conteneur synthetique portant l'empreinte du profil LIVRE : elle atteint le choix de variante."""
        p = next(p for p in registry.profiles if p.id.startswith(prefix))
        return dataclasses.replace(describe(base), size=p.size, sha1=p.sha1, sha256=p.sha256)

    def test_the_shipped_registry_refuses_cross_names_and_accepts_its_own(self):
        shipped = Registry.load()
        cases = ((("IPKF", fixtures.make_rom()), "crossover-x7", ("curseur-combat", "nexiste-pas")),
                 (("IPGF", fake_ss()), "curseur-combat", ("crossover-x7", "nexiste-pas")))
        for (prefix, base), own, foreign in cases:
            identity = self.shipped_identity(shipped, prefix, base)
            with self.subTest(profil=prefix, variante=own):
                ok = shipped.decide(identity, True, own)
                self.assertTrue(ok.convertible, ok.reason)                 # temoin : le cadre atteint la variante
                self.assertEqual(ok.profile.variant, own)
            for name in foreign:
                with self.subTest(profil=prefix, variante=name):
                    refused = shipped.decide(identity, True, name)
                    self.assertFalse(refused.convertible)
                    self.assertEqual(refused.code, "VARIANT_UNKNOWN")

    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main(list(argv))
        return code, out.getvalue()

    def test_the_cli_refuses_a_cross_name_with_variant_unknown(self):
        registry = self.registry(with_heartgold=True)
        self.assertIn("crossover-x7", [v.id for v in registry.variants])   # le nom croise EXISTE dans ce registre
        rom = self.d / "faux-ss.nds"
        rom.write_bytes(self.data)
        with mock.patch.object(cli.Registry, "load", return_value=registry):
            code, text = self.run_cli("check", str(rom), "--variant", "curseur-combat", "--experimental")
            self.assertEqual(code, cli.EXIT_OK, text)                          # temoin positif
            for name in ("crossover-x7", "nexiste-pas"):
                with self.subTest(variante=name):
                    code, text = self.run_cli("check", str(rom), "--variant", name, "--experimental")
                    self.assertEqual(code, cli.EXIT_REFUSED, text)
                    self.assertIn("VARIANT_UNKNOWN", text)
                    self.assertNotIn("ROM_UNKNOWN", text)
        self.assertEqual(rom.read_bytes(), self.data)


class Q4_AffectedMenus(unittest.TestCase):
    """Lecture statique de l'amont : quels ensembles d'etiquettes sont « bandes » (le correctif n'agit que la)."""

    def test_every_label_set_is_banded_and_bandrect_has_one_caller(self):
        import ast
        src = (ROOT / "third_party" / "1screenhgss" / "onescreen" / "labels.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        extra = next(n.value for n in ast.walk(tree) if isinstance(n, ast.Assign)
                     and any(getattr(t, "id", None) == "EXTRA_GEOS" for t in n.targets))
        self.assertEqual([e.value for e in extra.elts], ["cancel", "safari", "bug", "park", "rival"])
        build = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "build")
        # chaque ensemble est un tuple (placed, variants, width, cols, banded) : le dernier champ vaut toujours True
        tuples = [n for n in ast.walk(build) if isinstance(n, ast.Tuple) and len(n.elts) == 5
                  and isinstance(n.elts[4], ast.Constant) and isinstance(n.elts[4].value, bool)]
        self.assertGreaterEqual(len(tuples), 5)                    # 4 ensembles de tete + 1 ajoute par menu special
        self.assertTrue(all(t.elts[4].value is True for t in tuples))
        calls =[a for a in range(PATCH.load_addr, PATCH.load_addr + len(PAYLOAD) - 4, 2)
                 if H.bl_target(PAYLOAD, a, PATCH.load_addr) == PATCH.site_target]
        self.assertEqual(calls, [PATCH.site])


if __name__ == "__main__":
    unittest.main()
