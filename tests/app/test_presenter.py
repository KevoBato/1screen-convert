"""Interface moderne (labo CLOSURE) : textes accentues, modele de presentation, jetons visuels. Aucune fenetre."""

import unittest

from osc import service
from osc.app import controller as ctl
from osc.app import presenter as pr
from osc.app import textes, theme

from .support import AppCase, synthetic_registry


def make(**kw):
    return ctl.Controller(registry_factory=synthetic_registry, run_inline=True, include_synthetic=True, **kw)


class Texts(unittest.TestCase):
    def test_every_engine_code_and_step_has_an_accented_text(self):
        self.assertEqual(set(textes.EXPLICATIONS), set(service.EXPLANATIONS))
        self.assertEqual(set(textes.STEPS), set(service.STEP_LABELS))

    def test_accented_texts_say_the_same_thing_as_the_engine(self):
        # retirer les accents doit redonner exactement le texte du moteur : aucune phrase n'a change de sens
        import unicodedata

        def bare(text):
            text = text.replace("’", "'")
            return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")
        for code, text in service.EXPLANATIONS.items():
            self.assertEqual(bare(textes.EXPLICATIONS[code]), text, code)
        for check, text in service.STEPS:
            self.assertEqual(bare(textes.STEPS[check]), text.replace("Etapes", "Etapes"), check)

    def test_unknown_code_and_unknown_text_are_never_invented(self):
        self.assertEqual(textes.explication("CODE_INCONNU"), textes.GENERIC)
        self.assertEqual(textes.fr("texte libre inconnu"), "texte libre inconnu")
        self.assertEqual(textes.accentuer("a la mer"), "a la mer")        # « a » ambigu : jamais touche

    def test_fr_maps_service_and_controller_sentences(self):
        self.assertEqual(textes.fr(service.explain("OUTPUT_EXISTS")), textes.EXPLICATIONS["OUTPUT_EXISTS"])
        self.assertEqual(textes.fr("Pret a convertir."), "Prêt à convertir.")
        self.assertEqual(textes.fr("Sortie experimentale : cochez la confirmation."),
                         "Sortie expérimentale : cochez la confirmation.")

    def test_catalogue_words(self):
        self.assertEqual(textes.accentuer("Compatibilite complete HeartGold non demontree."),
                         "Compatibilité complète HeartGold non démontrée.")
        self.assertEqual(textes.nom_jeu("Pokemon Version Or HeartGold (France)"),
                         "Pokémon Version Or HeartGold (France)")
        self.assertEqual(textes.accentuer("Sortie identique a l'octet pres"), "Sortie identique à l'octet près")

    def test_status_labels(self):
        self.assertEqual(textes.statut("EXPERIMENTAL"), "Expérimentale")
        self.assertEqual(textes.statut("PARTIALLY_SUPPORTED"), "Partiellement prise en charge")
        self.assertEqual(textes.statut("AUTRE"), "AUTRE")


class Theme(unittest.TestCase):
    def test_text_contrast_meets_wcag_aa_on_both_halves(self):
        c = theme.COLORS
        for ink in ("ink1", "ink2", "ink3", "caution", "ok", "error", "signal"):
            for ground in ("ground", "deep"):
                self.assertGreaterEqual(theme.contrast(c[ink], c[ground]), 4.5, (ink, ground))
        self.assertGreaterEqual(theme.contrast(c["signal_ink"], c["signal"]), 4.5)
        self.assertGreaterEqual(theme.contrast(c["ink1"], c["panel"]), 4.5)
        self.assertGreaterEqual(theme.contrast(c["disabled_ink"], c["disabled_bg"]), 3.0)

    def test_font_fallback(self):
        self.assertEqual(theme.pick(("Absente", "Arial"), {"arial"}), "arial")
        self.assertEqual(theme.pick(("Absente", "Autre"), set()), "Autre")


class Screens(AppCase):
    def test_home_then_configuration_then_result(self):
        c = make(reports_root=self.reports)
        p = pr.Presenter(c)
        self.assertEqual(p.ecran, pr.ACCUEIL)
        self.assertEqual(p.progression(), (0, 16))
        c.choose_rom(self.rom)
        self.assertEqual(p.ecran, pr.CONFIGURATION)
        self.assertTrue(p.rom_acceptee)
        self.assertEqual([s.name for s in p.sorties() if s.choisie], ["synthetique-base"])
        self.assertTrue(any(k == "SHA-256" for k, _ in p.details_rom()))
        c.set_confirmed(True)                    # la sortie par defaut du catalogue synthetique est experimentale
        ok, text = p.pret()
        self.assertFalse(ok)
        self.assertEqual(text, "Choisissez le dossier de destination.")
        c.set_directory(self.dest)
        c.select_output("synth-beta")
        self.assertTrue(p.confirmation_requise)
        self.assertIn("expérimentale", p.compatibilite())
        self.assertEqual(p.pret(), (False, "Sortie expérimentale : cochez la confirmation."))
        c.set_confirmed(True)
        self.assertEqual(p.pret(), (True, "Prêt à convertir."))
        self.assertTrue(c.start())
        self.assertEqual(p.ecran, pr.RESULTAT)
        self.assertTrue(p.reussite)
        self.assertEqual(p.progression(), (16, 16))
        # sortie experimentale : le fichier est verifie, le jeu ne l'est pas, et l'ecran le dit au meme niveau
        self.assertTrue(p.resultat_experimental)
        self.assertEqual(p.resultat_titre(), "Conversion terminée · sortie expérimentale, non validée pour le jeu")
        self.assertIn("n'est pas validé", p.resultat_message())
        keys = [k for k, _ in p.resultat_details()]
        self.assertEqual(keys[:3], ["Fichier produit", "Dossier", "SHA-256 vérifié"])
        self.assertEqual(dict(p.resultat_details())["Fichier produit"], c.result.output_path.name)
        self.assertEqual(p.dossier_resultat(), c.result.output_path.parent)
        # nouvelle configuration : l'ancien 16/16 n'est jamais montre
        c.choose_rom(self.rom)
        self.assertEqual(p.ecran, pr.CONFIGURATION)
        self.assertEqual(p.progression(), (0, 16))
        self.assertTrue(all(ligne.etat == "attente" for ligne in p.lignes()))
        self.assertOriginalsIntact()

    def test_running_check_is_named_and_marked(self):
        c = make()
        p = pr.Presenter(c)
        c.state = "EN_COURS"
        c.steps = {name: "attente" for name, _ in service.STEPS}
        c.steps["output_path"] = "ok"
        self.assertEqual(p.controle_en_cours(), "Jeu identifié : profil exact")
        self.assertEqual([ligne.etat for ligne in p.lignes()][:3], ["ok", "en_cours", "attente"])
        self.assertEqual(p.progression(), (1, 16))          # le controle en cours n'est pas compte comme reussi

    def test_open_folder_is_offered_only_after_success(self):
        import dataclasses
        c = make(reports_root=self.reports)
        p = pr.Presenter(c)
        c.choose_rom(self.rom)
        c.set_confirmed(True)
        c.set_directory(self.dest)
        c.start()
        self.assertIsNotNone(p.dossier_resultat())
        c.result = dataclasses.replace(c.result, ok=False, code="VERIFY_FAILED")   # sortie encore nommee, mais echec
        c.state = "ECHEC"
        self.assertIsNone(p.dossier_resultat())
        self.assertFalse(p.reussite)
        self.assertEqual(p.resultat_message(), textes.EXPLICATIONS["VERIFY_FAILED"])

    def test_long_paths_are_shortened_in_the_middle(self):
        text = "C:\\" + "dossier\\" * 20 + "fichier.nds"
        short = pr.abreger_milieu(text, 40)
        self.assertEqual(len(short), 40)
        self.assertTrue(short.endswith("fichier.nds") and short.startswith("C:"))
        self.assertEqual(pr.abreger_milieu("court", 40), "court")

    def test_refused_rom_is_explained_with_accents(self):
        c = ctl.Controller(run_inline=True)
        p = pr.Presenter(c)
        c.choose_rom(self.rom)
        self.assertEqual(p.ecran, pr.CONFIGURATION)
        self.assertFalse(p.rom_acceptee)
        self.assertEqual(p.titre_jeu(), "Jeu non pris en charge")
        self.assertEqual(p.refus(), textes.EXPLICATIONS["GAME_UNKNOWN"])
        self.assertEqual(p.sorties(), [])

    def test_missing_file_is_a_refusal_not_a_trace(self):
        c = make()
        p = pr.Presenter(c)
        c.choose_rom(self.tmp / "absent.nds")
        self.assertEqual(p.titre_jeu(), "ROM refusée")
        self.assertEqual(p.refus(), textes.EXPLICATIONS["INPUT_NOT_FOUND"])

    def test_existing_output_is_never_overwritten_and_explained(self):
        c = make(reports_root=self.reports)
        p = pr.Presenter(c)
        c.choose_rom(self.rom)
        c.set_confirmed(True)
        c.set_directory(self.dest)
        (self.dest / c.filename).write_bytes(b"deja la")
        ok, text = p.pret()
        self.assertFalse(ok)
        self.assertEqual(text, textes.EXPLICATIONS["OUTPUT_EXISTS"])
        self.assertFalse(c.start())
        self.assertEqual((self.dest / c.filename).read_bytes(), b"deja la")

    def test_interrupted_result_is_named(self):
        c = make(reports_root=self.reports)
        p = pr.Presenter(c)
        c.choose_rom(self.rom)
        c.set_confirmed(True)
        c.set_directory(self.dest)
        original = c._on_step

        def stop_at_first(check, state, detail):
            c.cancel.set()
            original(check, state, detail)
        c._on_step = stop_at_first
        c.start()
        self.assertEqual(c.result.code, "INTERRUPTED")
        self.assertEqual(p.resultat_titre(), "Conversion interrompue")
        self.assertEqual(p.resultat_message(), textes.EXPLICATIONS["INTERRUPTED"])
        self.assertIsNone(p.dossier_resultat())
        self.assertEqual([n for n in self.nds_in_dest() if n.endswith(".nds")], [])

    def test_information_panel_is_honest(self):
        info = pr.Presenter.informations()
        text = " ".join(info["compatibilite"] + info["avertissements"])
        self.assertIn("expérimentale", text)
        self.assertNotIn("validée pour", text.replace("non validée pour", ""))
        self.assertIn("GPL-3.0-or-later", info["licence"])
        self.assertIn("2.1", info["version"])


class FinalReview(unittest.TestCase):
    """UXUI-FINAL-REVIEW : taille de fenetre, resume honnete, lexique du catalogue reel, version."""

    def test_the_window_always_fits_the_work_area(self):
        from osc.app import theme
        for work, scale in (((1366, 720), 1.0), ((1920, 1032), 1.25), ((1920, 1032), 1.5), ((1280, 680), 1.0),
                            ((3840, 2088), 2.0)):
            w, h, mw, mh = theme.fit_window(*work, scale)
            cw, ch = (round(v * scale) for v in theme.CHROME)
            self.assertLessEqual(w + cw, work[0], (work, scale))
            self.assertLessEqual(h + ch, work[1], (work, scale))
            self.assertLessEqual((mw, mh), (w, h))
        self.assertEqual(theme.fit_window(1920, 1032, 1.0)[:2], theme.START_SIZE)

    def test_compact_density_covers_the_small_screens(self):
        from osc.app import theme
        for work, scale in (((1366, 720), 1.0), ((1920, 1032), 1.5)):
            h = theme.fit_window(*work, scale)[1]
            self.assertLess(h / scale, theme.COMPACT_BELOW)
        self.assertGreaterEqual(theme.fit_window(1920, 1032, 1.0)[1], theme.COMPACT_BELOW)
        self.assertEqual(theme.SIZES_COMPACT["small"], theme.SIZES["small"])     # petits textes jamais reduits

    def test_catalogue_accents_only_add_diacritics(self):
        import unicodedata
        from osc import compat
        from osc.registry import Registry

        def bare(text):
            return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")
        for entry in compat.user_catalog(Registry.load(), False, include_experimental=True):
            self.assertEqual(bare(textes.nom_jeu(entry["jeu"])), entry["jeu"])
            for o in entry["sorties"]:
                for text in o["demontre"] + o["limites"]:
                    self.assertEqual(bare(textes.accentuer(text)), text)
        self.assertEqual(textes.accentuer("donnees testees, entree refusee"), "données testées, entrée refusée")
        self.assertEqual(textes.accentuer("retour a la liste (A1 a A12)"), "retour à la liste (A1 à A12)")
        self.assertEqual(textes.accentuer("il a un menu"), "il a un menu")          # « a » ambigu : jamais touche

    def test_short_status_for_rows(self):
        self.assertEqual(textes.statut_court("PARTIALLY_SUPPORTED"), "Partielle")
        self.assertEqual(textes.statut_court("EXPERIMENTAL"), "Expérimentale")

    def test_version_label_is_the_same_everywhere(self):
        from osc.app import APP_VERSION, CANDIDATE_ID, version_line
        self.assertEqual((APP_VERSION, CANDIDATE_ID), ("2.1.0-rc.6", "OSC-V2-1-RC6"))
        self.assertIn("2.1.0-rc.6", version_line())
        self.assertIn("pre-version publique", version_line())
        info = pr.Presenter.informations()
        self.assertIn("2.1.0-rc.6", info["version"])
        self.assertIn("pré-version publique", info["version"])


class OutputSummary(AppCase):
    def _hg(self):
        from osc import compat, service
        from osc.registry import Registry
        entry = next(e for e in compat.user_catalog(Registry.load(), False, include_experimental=True)
                     if e["code"] == "IPKF")
        outs = tuple(service.OutputChoice(o["sortie"], o["statut"], o.get("defaut", False), o["statut"] == "EXPERIMENTAL",
                                          False, tuple(o["demontre"]), tuple(o["limites"]), tuple(o["validations"]))
                     for o in entry["sorties"])
        return service.Inspection(self.rom, True, "PROFILE_MATCH", "", "T", "IPKF", "France", 1, "0" * 64, entry["jeu"],
                                  entry["profil"], outs)

    def test_summary_is_two_lines_and_never_hides_that_more_exists(self):
        from unittest import mock
        from osc import service
        with mock.patch.object(service, "inspect", lambda *a, **k: self._hg()):
            c = ctl.Controller(run_inline=True)
            c.choose_rom(self.rom)
        p = pr.Presenter(c)
        for out in c.inspection.outputs:
            c.select_output(out.name)
            text = p.resume_sortie()
            lines = text.splitlines()
            self.assertLessEqual(len(lines), 2)
            if len(p.limites()) > 1:
                self.assertIn(f"(+ {len(p.limites()) - 1} autre", text)
            if p.limites():
                self.assertTrue(any(line.startswith("Limites : ") for line in lines))
            d = p.details_sortie()
            self.assertEqual(d["limites"], p.limites())             # le detail complet reste accessible
            self.assertEqual(d["experimentale"], out.experimental)
