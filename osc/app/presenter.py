# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Modele de presentation de l'interface moderne : ce que l'ecran affiche, calcule sans aucun module graphique.

Il lit le `Controller` existant (meme logique, memes verifications, meme fil de travail) et ne lui ajoute rien :
ecran courant, textes accentues, progression faite des VRAIS controles du pipeline (jamais de pourcentage
invente), resultat. Teste sans fenetre (tests/app/test_presenter.py).
"""

from __future__ import annotations

import dataclasses

from .. import service
from . import APP_NAME, APP_VERSION, textes, version_line
from .controller import Controller

# Libelle de version propose pour l'interface (decision du proprietaire a prendre : voir GUI-WINDOWS.md).
VERSION_AFFICHEE = f"Version {APP_VERSION} · candidate privée, non publiée"

ACCUEIL, CONFIGURATION, CONVERSION, RESULTAT = "accueil", "configuration", "conversion", "resultat"


@dataclasses.dataclass(frozen=True)
class Ligne:
    check: str
    libelle: str
    etat: str          # attente | en_cours | ok | echec


@dataclasses.dataclass(frozen=True)
class Sortie:
    name: str
    libelle: str
    statut: str
    statut_court: str
    par_defaut: bool
    experimentale: bool
    choisie: bool


class Presenter:
    def __init__(self, controller: Controller):
        self.c = controller

    # ------------------------------------------------------------------ ecran
    @property
    def ecran(self) -> str:
        state = self.c.state
        if state == "EN_COURS":
            return CONVERSION
        if state in ("TERMINEE", "ECHEC"):
            return RESULTAT
        if state in ("ROM_OK", "REFUSEE"):
            return CONFIGURATION
        return ACCUEIL

    # ------------------------------------------------------------------ ROM
    @property
    def rom_acceptee(self) -> bool:
        return self.c.inspection is not None and self.c.inspection.supported

    def titre_jeu(self) -> str:
        i = self.c.inspection
        if i is None:
            return "ROM refusée"
        if i.supported:
            return textes.nom_jeu(i.game)
        return "Jeu non pris en charge"

    def fichier(self) -> str:
        i = self.c.inspection
        return service.display_text(i.path.name, 120) if i is not None else ""

    def details_rom(self) -> list[tuple[str, str]]:
        i = self.c.inspection
        if i is None:
            return []
        rows = [("Code du jeu", f"{i.game_code} · {i.region}"), ("Taille", f"{i.size:,} octets".replace(",", " ")),
                ("SHA-256", i.sha256)]
        if i.supported:
            rows.insert(0, ("Profil vérifié", i.profile_id or ""))
        else:
            rows.insert(0, ("Titre interne", i.title or "— (illisible)"))
        return rows

    def refus(self) -> str | None:
        if self.c.refusal is None:
            return None
        code, _text = self.c.refusal
        return textes.explication(code) if code in textes.EXPLICATIONS else textes.fr(_text)

    def statut_rom(self) -> str:
        """Signal positif symetrique du refus : la ROM est-elle reconnue, et a quel niveau ?"""
        if self.c.inspection is None or not self.c.inspection.supported:
            return ""
        return "Reconnue · empreinte identique au profil vérifié"

    def compatibilite(self) -> str:
        """Niveau de compatibilite REELLEMENT demontre, d'apres le statut de la sortie choisie."""
        ch = self.c.choice
        if ch is None:
            return ""
        if ch.experimental:
            return ("Sortie expérimentale : non validée pour le jeu. À utiliser seulement pour des essais, "
                    "avec une copie de vos sauvegardes.")
        if ch.status == "PARTIALLY_SUPPORTED":
            return "Partiellement prise en charge : seuls les points démontrés (panneau Sortie, en haut) sont établis."
        return textes.statut(ch.status)

    # ------------------------------------------------------------------ sorties
    def sorties(self) -> list[Sortie]:
        i = self.c.inspection
        if i is None or not i.supported:
            return []
        chosen = self.c.choice.name if self.c.choice else None
        return [Sortie(o.name, textes.libelle_sortie(o.name), textes.statut(o.status), textes.statut_court(o.status),
                       o.default, o.experimental, o.name == chosen) for o in i.outputs]

    def demontre(self) -> list[str]:
        return [textes.accentuer(d) for d in (self.c.choice.demonstrated if self.c.choice else ())]

    def limites(self) -> list[str]:
        return [textes.accentuer(d) for d in (self.c.choice.limitations if self.c.choice else ())]

    def resume_sortie(self, limit: int = 110) -> str:
        """Deux lignes au plus : le 1er point demontre et la 1re limite, avec le nombre d'autres points. Le detail
        complet reste accessible (« Details de la sortie »). Rien n'est retire du sens : un resume, jamais un tri."""
        def line(label, items):
            if not items:
                return None
            first = items[0] if len(items[0]) <= limit else items[0][:limit - 1].rstrip() + "…"
            more = f" (+ {len(items) - 1} autre{'s' if len(items) > 2 else ''})" if len(items) > 1 else ""
            return f"{label} : {first}{more}"
        return "\n".join(x for x in (line("Démontré", self.demontre()), line("Limites", self.limites())) if x)

    def details_sortie(self) -> dict:
        ch = self.c.choice
        if ch is None:
            return {}
        return {"nom": textes.libelle_sortie(ch.name), "statut": textes.statut(ch.status),
                "experimentale": ch.experimental, "demontre": self.demontre(), "limites": self.limites(),
                "validations": list(ch.validations)}

    @property
    def confirmation_requise(self) -> bool:
        return self.c.needs_confirmation

    # ------------------------------------------------------------------ pret / progression
    def pret(self) -> tuple[bool, str]:
        ok, text = self.c.readiness()
        return ok, textes.fr(text)

    def lignes(self) -> list[Ligne]:
        """Les 16 controles. Hors conversion et hors resultat, tous « en attente » : un ancien resultat n'est
        jamais montre sur une nouvelle configuration. Pendant la conversion, le premier controle non reussi est
        marque « en cours » (le pipeline ne signale que la transformation)."""
        if self.ecran in (ACCUEIL, CONFIGURATION):
            return [Ligne(name, textes.STEPS[name], "attente") for name, _ in service.STEPS]
        lignes = [Ligne(name, textes.STEPS[name], self.c.steps.get(name, "attente")) for name, _ in service.STEPS]
        if self.ecran == CONVERSION and not any(ligne.etat == "en_cours" for ligne in lignes):
            index = next((i for i, ligne in enumerate(lignes) if ligne.etat != "ok"), None)
            if index is not None:
                lignes[index] = dataclasses.replace(lignes[index], etat="en_cours")
        return lignes

    def progression(self) -> tuple[int, int]:
        """(controles reussis, total) : la barre avance d'un cran par controle reel, jamais par estimation."""
        lignes = self.lignes()
        return sum(1 for ligne in lignes if ligne.etat == "ok"), len(lignes)

    def controle_en_cours(self) -> str:
        """Le controle en cours, sinon le premier controle non encore reussi (jamais un libelle invente)."""
        lignes = self.lignes()
        current = next((ligne.libelle for ligne in lignes if ligne.etat == "en_cours"), None)
        current = current or next((ligne.libelle for ligne in lignes if ligne.etat != "ok"), None)
        return current or "Contrôles terminés"

    @property
    def annulation_possible(self) -> bool:
        return self.c.can_cancel

    def annulation_demandee(self) -> bool:
        return self.c.cancel.is_set()

    # ------------------------------------------------------------------ resultat
    @property
    def reussite(self) -> bool:
        return self.c.state == "TERMINEE" and self.c.result is not None and self.c.result.ok

    @property
    def resultat_experimental(self) -> bool:
        return self.reussite and self.c.choice is not None and self.c.choice.experimental

    def resultat_titre(self) -> str:
        if self.resultat_experimental:
            return "Conversion terminée · sortie expérimentale, non validée pour le jeu"
        if self.reussite:
            return "Conversion terminée et vérifiée"
        if self.c.result is not None and self.c.result.code == "INTERRUPTED":
            return "Conversion interrompue"
        return "La conversion n'a pas abouti"

    def resultat_message(self) -> str:
        r = self.c.result
        if r is None:
            return textes.explication("UNEXPECTED_ERROR")
        if r.ok:
            text = "La ROM convertie a été écrite puis relue : son empreinte correspond à la référence du profil."
            if self.resultat_experimental:
                text += (" Le fichier est vérifié ; le jeu, lui, n'est pas validé avec cette sortie. Gardez une copie "
                         "de vos sauvegardes.")
            return text
        return textes.explication(r.code) if r.code in textes.EXPLICATIONS else textes.fr(r.explanation)

    def resultat_details(self) -> list[tuple[str, str]]:
        r = self.c.result
        if r is None:
            return []
        rows = []
        if r.ok and r.output_path is not None:
            rows += [("Fichier produit", r.output_path.name), ("Dossier", abreger_milieu(r.output_path.parent, 56)),
                     ("SHA-256 vérifié", r.output_sha256 or "")]
        else:
            rows.append(("Code", r.code))
            rows.append(("Sortie", "aucun fichier publié" if r.output_path is None else str(r.output_path)))
        if r.report_path is not None:
            rows.append(("Rapport", r.report_path.name))
        return rows

    def dossier_resultat(self):
        r = self.c.result
        return r.output_path.parent if r is not None and r.ok and r.output_path is not None else None

    # ------------------------------------------------------------------ informations
    @staticmethod
    def informations() -> dict:
        return {
            "nom": APP_NAME,
            "version": VERSION_AFFICHEE,
            "version_technique": textes.accentuer(version_line()),
            "licence": "GPL-3.0-or-later (1Screen Convert, Rob.nvr)",
            "credits": [
                "1ScreenHGSS (licence MIT) : base de la conversion mono-écran",
                "ndspy 4.2.0 (GPL-3.0-or-later) : lecture et écriture des ROM DS",
                "Python et Tcl/Tk (licences PSF et Tcl/Tk)",
            ],
            "compatibilite": [
                "Pokémon Version Or HeartGold (France) : partiellement prise en charge (sortie par défaut crossover-x7).",
                "Pokémon Version Argent SoulSilver (France) : expérimentale, non validée pour le jeu.",
                "Toute autre ROM est refusée, sans modification.",
            ],
            "avertissements": [
                "Projet personnel non officiel, sans lien avec Nintendo, Game Freak, Creatures ni The Pokémon "
                "Company (texte proposé, à valider par le propriétaire).",
                "Convertissez uniquement le dump de votre propre cartouche ; aucune ROM n'est fournie.",
                "La ROM d'origine n'est jamais modifiée ; aucun fichier existant n'est écrasé.",
                "Gardez une copie de vos sauvegardes avant tout essai d'une sortie expérimentale.",
            ],
        }


def abreger_milieu(text, limit: int = 64) -> str:
    """Chemin long abrege au milieu (le debut et le nom du fichier restent lisibles)."""
    text = str(text)
    if len(text) <= limit:
        return text
    keep = limit - 1
    return text[:keep // 2] + "…" + text[-(keep - keep // 2):]
