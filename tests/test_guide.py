"""GUIDE.md : chaque commande est rejouee, chaque fait chiffre est relu dans le depot."""

import contextlib
import dataclasses
import io
import os
import pathlib
import re
import tempfile
import unittest
from unittest import mock

from osc import adapters, cli, pipeline, report
from osc.adapters import AdapterOutput
from osc.pipeline import ENGINE_ROOT
from osc.registry import HISTORICAL, PARTIALLY_SUPPORTED, Registry, Variant

from . import fixtures

GUIDE = ENGINE_ROOT / "docs" / "fr" / "GUIDE.md"
README = ENGINE_ROOT / "docs" / "fr" / "ENGINE.md"
PYTHON = r"..\env\py312\Scripts\python.exe"
DUMP = r"D:\MesRoms\HeartGold-FR.nds"
SECTIONS = ("Présentation et limites", "Prérequis logiciels", "environnement Windows",
            "dump personnel", "identifier la ROM", "Convertir", "sortie et les rapports",
            "melonDS", "DeSmuME", "Sauvegardes et reprise", "Codes d'erreur",
            "Variantes historiques et expérimentales", "Compatibilités testées et non testées",
            "Limitations connues", "Appels téléphoniques et Pokégear")

ROM = fixtures.make_rom()
OUTPUTS = {None: fixtures.make_rom(arm9=fixtures.patched_arm9(version=35)),
           "grille": fixtures.make_rom(arm9=fixtures.patched_arm9(version=36)),
           "large": fixtures.make_rom(arm9=fixtures.patched_arm9(version=37))}


def blocks(path: pathlib.Path, language: str) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return re.findall(rf"```{language}\n(.*?)```", text, re.S)


def osc_commands(path: pathlib.Path) -> list[list[str]]:
    found = []
    for block in blocks(path, "powershell"):
        for line in block.splitlines():
            words = line.split()
            if words[:4] == [PYTHON, "-B", "-m", "osc"]:
                found.append(words[4:])
    return found


class Adapter:
    """Rend la sortie de la couche demandee, comme le vrai adaptateur, sans ndspy."""
    name = "fake"

    def preflight(self, transform):
        return {"fake": "1"}

    def convert(self, data, transform):
        return AdapterOutput(OUTPUTS[transform.get("ui_layer")], (), ())


def mirror_registry() -> Registry:
    """La forme du registre livre : un profil, x7 par defaut, x5 experimentale."""
    profile = dataclasses.replace(fixtures.make_profile(ROM, OUTPUTS[None]),
                                  id="IPKF-f0901656", default_variant="crossover-x7")
    common = dict(profile=profile.id, input_sha256=profile.sha256, limitations=())
    x7 = Variant(id="crossover-x7", transform={"ui_layer": "grille"},
                 output_size=len(OUTPUTS["grille"]), output_sha256=fixtures.sha256(OUTPUTS["grille"]),
                 ui={"layer": "grille"}, status=PARTIALLY_SUPPORTED,
                 validations=({"id": "Q", "result": "PASS_LIMITED", "environment": "A0"},),
                 **common)
    x5 = Variant(id="crossover-x5", transform={"ui_layer": "large"},
                 output_size=len(OUTPUTS["large"]), output_sha256=fixtures.sha256(OUTPUTS["large"]),
                 ui={"layer": "large"}, **common)
    return Registry((profile,), fixtures.FAMILIES, (x7, x5))


class Content(unittest.TestCase):
    def setUp(self):
        self.text = GUIDE.read_text(encoding="utf-8")
        self.shipped = Registry.load()

    def test_every_section_is_present_in_order(self):
        titles = re.findall(r"^## (\d+)\. (.+)$", self.text, re.M)
        self.assertEqual([int(n) for n, _ in titles], list(range(1, len(SECTIONS) + 1)))
        for (_, title), expected in zip(titles, SECTIONS):
            self.assertIn(expected, title)

    def test_the_fingerprints_are_the_shipped_ones(self):
        profile = self.shipped.profiles[0]
        x7 = next(v for v in self.shipped.variants if v.id == profile.default_variant)
        for value in (profile.sha256, profile.output_sha256, x7.output_sha256):
            self.assertIn(f"`{value}`", self.text)
        self.assertIn(f"{x7.output_size:,} octets".replace(",", " "), self.text)
        self.assertIn(f"{profile.output_size:,} octets".replace(",", " "), self.text)

    def test_the_statuses_are_the_shipped_ones(self):
        x7 = next(v for v in self.shipped.variants if v.id == "crossover-x7")
        self.assertIn(f"`{x7.ui['aesthetic_validation']}`", self.text)
        self.assertIn(f"`{x7.ui['technical_qualification']}`", self.text)
        for fact in ("Validation globale du produit | `NO`", "`NOT_RUN`", "melonDS 1.1",
                     "DeSmuME 0.9.13", "combat de dresseur", "Oui/Non de combat"):
            self.assertIn(fact, self.text)

    def test_every_error_code_exists_in_the_engine(self):
        sources = "".join(p.read_text(encoding="utf-8")
                          for p in (ENGINE_ROOT / "osc").rglob("*.py"))
        table = self.text.split("## 11.")[1].split("## 12.")[0]
        codes = set(re.findall(r"`([A-Z][A-Z_]{3,})`", table))
        self.assertGreaterEqual(len(codes), 25)
        for code in codes:
            self.assertIn(f'"{code}"', sources, code)

    def test_the_documented_ndspy_is_the_required_one(self):
        required = (ENGINE_ROOT / "requirements.txt").read_text(encoding="utf-8").split()
        self.assertEqual(required, ["ndspy==4.2.0"])
        self.assertEqual(self.shipped.profiles[0].transform["ndspy_version"], "4.2.0")
        self.assertIn("-m pip install -r requirements.txt", self.text)

    def test_no_rom_is_offered_and_no_distribution_is_claimed(self):
        self.assertIn("ne fournit aucune ROM", self.text)
        self.assertIn("n'autorise aucune distribution publique", self.text)
        self.assertNotIn("http", self.text)

    def test_the_phone_call_workaround_stays_documented(self):
        section = self.text.split("## 15.")[1]
        seen = section.split("**Ce qui a été constaté.**")[1].split("**Ce qu'il faut faire")[0]
        for fact in ("Pr Orme", "maison de M. Pokémon", "liste des contacts", "autre écran"):
            self.assertIn(fact, seen)
        for fact in ("**L et R en même temps**",
                     "N'appuyez pas sur A à l'aveugle", "icône de sortie", "melonDS A0",
                     "n'ont pas été essayés", "pas été joué sur DeSmuME",
                     "Aucune bascule automatique"):
            self.assertIn(fact, section)
        self.assertNotRegex(section, r"(?i)tous les appels (demandent|nécessitent)")
        self.assertNotRegex(section, r"(?i)bascule(nt)? automatiquement")
        for player, keys in (("## 8.", "A, B, X, Y, L, R, Start"), ("## 9.", "L et R compris")):
            steps = self.text.split(player)[1].split("\n## ")[0]
            self.assertIn(keys, steps)
            self.assertIn("(section 15)", steps)
        limits = self.text.split("## 14.")[1].split("## 15.")[0]
        self.assertIn("section 15", limits)

    def test_the_limits_follow_the_campaigns(self):
        limits = self.text.split("## 14.")[1].split("## 15.")[0]
        tested = limits.split("**Testé avec x7")[1].split("**Limites des essais")[0]
        for fact in ("melonDS 1.1 (A0)", "DeSmuME 0.9.13 (D0)", "combat de dresseur", "rival",
                     "Oui/Non de combat", "« Voulez-vous changer de Pokémon ? »",
                     "« Utiliser un autre Pokémon ? »", "OUI, NON et B", "NON et B tentent la fuite",
                     "surnom", "infirmière", "sortie historique"):
            self.assertIn(fact, tested)
        trials = limits.split("**Limites des essais")[1].split("**Non testé")[0]
        for fact in ("Route 30", "sans badge", "Sur melonDS seulement", "Pr Chen",
                     "démonstration de capture", "Sur DeSmuME", "fuite ratée"):
            self.assertIn(fact, trials)
        not_run = limits.split("**Non testé avec x7 (`NOT_RUN`)")[1].split("**Si un passage")[0]
        for mode in ("apprentissage d'une capacité", "évolution", "combat double", "Safari",
                     "Concours", "Parc", "après la Route 30"):
            self.assertIn(mode, not_run)
        for qualified in ("dresseur", "rival", "Oui/Non de combat", "démo de capture"):
            self.assertNotIn(qualified, not_run)
        fallback = limits.split("**Si un passage bloque")[1].split("**Autres limites")[0]
        for fact in ("copiez votre fichier de sauvegarde", "copie de secours", "(section 12)",
                     "même émulateur", "revenir sur x7", "une fois sur chaque émulateur",
                     "une seule partie", "Ce n'est pas une garantie"):
            self.assertIn(fact, fallback)
        self.assertNotRegex(limits, r"(?i)(toujours|entièrement|parfaitement) compatibles?")
        self.assertNotRegex(limits, r"(?i)toutes les (sauvegardes|parties) (sont|restent)")
        self.assertIn("aucun parcours n'est garanti", limits)
        saves = self.text.split("## 10.")[1].split("## 11.")[0]
        self.assertIn("section 14", saves)

    def test_every_documented_variant_exists(self):
        names = {v.id for v in self.shipped.variants} | {HISTORICAL}
        for path in (GUIDE, README):
            for words in osc_commands(path):
                args = cli.build_parser().parse_args(words)
                if getattr(args, "variant", None):
                    self.assertIn(args.variant, names)
                    chosen = next((v for v in self.shipped.variants if v.id == args.variant), None)
                    if chosen is not None and chosen.status != PARTIALLY_SUPPORTED:
                        self.assertTrue(args.experimental, words)
                if getattr(args, "output", None):
                    self.assertEqual(args.output.parts[0], "out")
                    self.assertEqual(args.output.suffix, ".nds")


class Replay(unittest.TestCase):
    """Les commandes du guide, telles quelles, sur une ROM factice et un registre miroir."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.dump = self.root / "HeartGold-FR.nds"
        self.dump.write_bytes(ROM)
        (self.root / "out").mkdir()
        adapters.register("fake", Adapter)
        self.addCleanup(adapters.unregister, "fake")
        here = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, here)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.object(pipeline, "OUTPUT_ROOT", self.root / "out"))
        stack.enter_context(mock.patch.object(report, "REPORTS_ROOT", self.root / "reports"))
        stack.enter_context(mock.patch.object(cli.Registry, "load", staticmethod(mirror_registry)))

    def run_cli(self, words):
        words = [str(self.dump) if word == DUMP else word for word in words]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(words)
        return code, out.getvalue() + err.getvalue()

    def guide_command(self, verb, needle=""):
        return next(words for words in osc_commands(GUIDE)
                    if words[0] == verb and needle in " ".join(words))

    def test_every_guide_command_succeeds(self):
        commands = osc_commands(GUIDE)
        self.assertEqual(sorted({words[0] for words in commands}),
                         ["check", "convert", "identify", "profiles"])
        for words in commands:
            code, text = self.run_cli(words)
            self.assertEqual(code, 0, f"{words}\n{text}")

    def test_check_announces_the_default(self):
        code, text = self.run_cli(self.guide_command("check"))
        self.assertEqual(code, 0)
        self.assertIn("Decision   : PROFILE_MATCH", text)
        self.assertIn("variante par defaut crossover-x7", text)

    def test_the_default_conversion_gives_x7(self):
        code, text = self.run_cli(self.guide_command("convert", "heartgold-x7"))
        self.assertEqual(code, 0, text)
        self.assertEqual((self.root / "out" / "heartgold-x7.nds").read_bytes(), OUTPUTS["grille"])
        self.assertIn("Choix   : crossover-x7", text)
        self.assertIn("Validation globale du produit : NO.", text)
        self.assertEqual(self.dump.read_bytes(), ROM)

    def test_the_historical_conversion_gives_the_profile_output(self):
        code, text = self.run_cli(self.guide_command("convert", HISTORICAL))
        self.assertEqual(code, 0, text)
        self.assertEqual((self.root / "out" / "heartgold-historique.nds").read_bytes(), OUTPUTS[None])

    def test_the_experimental_conversion_needs_its_flag(self):
        words = self.guide_command("convert", "crossover-x5")
        code, text = self.run_cli([word for word in words if word != "--experimental"])
        self.assertEqual(code, 2)
        self.assertIn("EXPERIMENTAL_NOT_ALLOWED", text)
        code, text = self.run_cli(words)
        self.assertEqual(code, 0, text)
        self.assertEqual((self.root / "out" / "heartgold-x5.nds").read_bytes(), OUTPUTS["large"])

    def test_a_second_run_never_overwrites(self):
        words = self.guide_command("convert", "heartgold-x7")
        self.assertEqual(self.run_cli(words)[0], 0)
        code, text = self.run_cli(words)
        self.assertEqual(code, 2)
        self.assertIn("OUTPUT_EXISTS", text)
        self.assertEqual((self.root / "out" / "heartgold-x7.nds").read_bytes(), OUTPUTS["grille"])

    def test_every_conversion_leaves_a_report(self):
        self.run_cli(self.guide_command("convert", "heartgold-x7"))
        self.assertEqual(sorted(p.suffix for p in (self.root / "reports").iterdir()),
                         [".json", ".txt"])

    def test_the_old_explicit_call_gives_the_same_rom(self):
        words = self.guide_command("convert", "heartgold-x7")
        self.run_cli(words)
        old = [*words, "--experimental", "--variant", "crossover-x7"]
        old[old.index("out\\heartgold-x7.nds")] = "out\\ancien-appel.nds"
        code, text = self.run_cli(old)
        self.assertEqual(code, 0, text)
        self.assertEqual((self.root / "out" / "ancien-appel.nds").read_bytes(),
                         (self.root / "out" / "heartgold-x7.nds").read_bytes())

    def test_an_unknown_dump_is_refused(self):
        self.dump.write_bytes(fixtures.make_rom(padding=0x3000))
        code, text = self.run_cli(self.guide_command("convert", "heartgold-x7"))
        self.assertEqual(code, 2)
        self.assertIn("ROM_UNKNOWN", text)
        self.assertFalse((self.root / "out" / "heartgold-x7.nds").exists())


if __name__ == "__main__":
    unittest.main()
