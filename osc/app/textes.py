# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Textes francais ACCENTUES de l'interface moderne (OSC-V2-MASTER-FINAL-CLOSURE, laboratoire).

Le moteur, le service et l'ancienne fenetre gardent leurs textes sans accents (aucun changement de comportement,
aucun changement des rapports). Cette couche de presentation seule traduit, pour l'affichage :
- les codes du moteur (`service.EXPLANATIONS`) en phrases accentuees, code par code ;
- les libelles des 16 controles reels du pipeline (`service.STEPS`) ;
- les phrases fixes du controleur ;
- les textes du catalogue (demontre, limites), mot par mot, avec un lexique ferme (aucun mot ambigu comme
  « a » / « à » n'y figure : un mot inconnu reste tel quel).
Toute cle inconnue retombe sur le texte d'origine : rien n'est invente, rien n'est masque.
"""

from __future__ import annotations

import re

from .. import service

# ---------------------------------------------------------------------------------------------- controles
STEPS = {
    "output_path": "Destination vérifiée",
    "profile": "Jeu identifié : profil exact",
    "adapter_game": "Adaptateur compatible avec ce jeu",
    "preflight": "Versions du moteur vérifiées",
    "transform": "Transformation de la ROM (non interruptible)",
    "stage_trace": "Étapes de transformation vérifiées",
    "no_degradation": "Aucune dégradation",
    "output_differs_from_input": "Sortie différente de l'entrée",
    "output_header": "En-tête de la sortie valide",
    "output_game_code": "Code de jeu conservé",
    "output_size": "Taille de référence",
    "output_sha256": "Empreinte de référence",
    "output_staged": "Fichier temporaire relu",
    "input_unchanged_before_publication": "ROM d'origine inchangée",
    "output_on_disk": "Sortie publiée et relue",
    "input_unchanged": "ROM d'origine toujours inchangée",
}

# ---------------------------------------------------------------------------------------------- codes
EXPLICATIONS = {
    "GENERIC_MATCH": "Aucun profil exact pour ce fichier : des sorties génériques expérimentales sont proposées.",
    "GENERIC_HGSS_FAILED": "La conversion 1ScreenHGSS n'a pas pu s'appliquer à ce fichier : essayez la sortie lr-swap.",
    "GAME_UNKNOWN": "Ce jeu n'est pas reconnu. 1Screen Convert ne convertit que les jeux qu'il connaît exactement.",
    "GAME_UNSUPPORTED": "Ce jeu est identifié, mais il n'est pas pris en charge.",
    "ROM_UNKNOWN": "Le jeu est reconnu, mais ce fichier précis n'a aucun profil vérifié (autre version, ou "
                   "fichier modifié). Seul un dump d'origine exact peut être converti.",
    "ROM_INVALID": "Le fichier ressemble à une ROM DS, mais son en-tête ou son contenu est invalide.",
    "ROM_ALREADY_PATCHED": "Cette ROM a déjà été convertie. Choisissez le dump d'origine.",
    "PROFILE_MISMATCH": "Le fichier ne correspond pas exactement au profil attendu.",
    "NOT_A_ROM": "Ce fichier n'est pas une ROM Nintendo DS.",
    "INPUT_NOT_FOUND": "Le fichier choisi est introuvable.",
    "INPUT_NOT_A_FILE": "Le chemin choisi n'est pas un fichier.",
    "INPUT_UNREADABLE": "Le fichier ne peut pas être lu (il est peut-être ouvert ou verrouillé par un autre "
                        "programme).",
    "EXPERIMENTAL_NOT_ALLOWED": "Cette sortie est expérimentale : il faut la confirmer explicitement.",
    "EXPERIMENTAL_NOT_CONFIRMED": "Cette sortie est expérimentale : cochez la confirmation pour la demander.",
    "VARIANT_UNKNOWN": "Cette sortie n'existe pas pour ce jeu.",
    "OUTPUT_NOT_OFFERED": "Cette sortie n'est pas proposée pour ce jeu.",
    "VARIANT_MISMATCH": "Cette sortie ne correspond pas à ce fichier.",
    "DEST_MISSING": "Le dossier de destination n'existe pas.",
    "DEST_NOT_A_DIRECTORY": "La destination n'est pas un dossier.",
    "NAME_INVALID": "Ce nom de fichier n'est pas accepté (caractères interdits, nom réservé, ou chemin).",
    "NAME_EXTENSION": "Le nom de sortie doit se terminer par .nds.",
    "OUTPUT_IS_INPUT": "La sortie ne peut pas remplacer la ROM d'origine.",
    "OUTPUT_EXISTS": "Un fichier porte déjà ce nom : il ne sera jamais écrasé. Choisissez un autre nom.",
    "OUTPUT_OUTSIDE_ROOT": "La sortie doit rester dans le dossier choisi.",
    "OUTPUT_BAD_NAME": "La sortie doit porter l'extension .nds.",
    "OUTPUT_BAD_PATH": "Le chemin de sortie est invalide.",
    "ADAPTER_UNKNOWN": "Le moteur ne dispose pas de l'adaptateur de ce jeu.",
    "ADAPTER_GAME_MISMATCH": "L'adaptateur ne sert pas ce jeu : rien n'a été fait.",
    "ADAPTER_NATURE_MISMATCH": "Profil et adaptateur incompatibles : rien n'a été fait.",
    "ENGINE_VERSION_MISMATCH": "Une version du moteur ne correspond pas au profil : l'installation est à vérifier.",
    "PROFILE_OPTION_INVALID": "Le profil contient une option inconnue : l'installation est à vérifier.",
    "DEPENDENCY_MISSING": "Une dépendance du moteur est absente (voir le diagnostic).",
    "BUILD_DEGRADED": "La conversion aurait été incomplète : elle est refusée.",
    "STAGE_TRACE_INVALID": "Les étapes de transformation sont incohérentes : rien n'a été publié.",
    "OUTPUT_UNCHANGED": "La sortie serait identique à l'entrée : rien n'a été publié.",
    "OUTPUT_INVALID": "La sortie produite est invalide : rien n'a été publié.",
    "OUTPUT_MISMATCH": "La sortie ne correspond pas à la référence attendue : rien n'a été publié.",
    "OUTPUT_WRITE_MISMATCH": "Le fichier écrit diffère de ce qui a été vérifié : il a été retiré.",
    "INPUT_CHANGED": "La ROM d'origine a changé pendant la conversion : rien n'est conservé.",
    "IO_ERROR": "Erreur d'écriture ou de lecture (disque plein, droits, fichier verrouillé).",
    "INTERRUPTED": "Conversion interrompue : rien n'a été publié.",
    "UNEXPECTED_ERROR": "Erreur inattendue : rien n'a été publié. Le rapport donne le détail.",
    "REPORT_FAILED": "Le rapport n'a pas pu être écrit : la conversion est annulée.",
    "VERIFY_FAILED": "La vérification finale de la sortie a échoué.",
    "ADAPTER_FAILED": "La transformation du jeu a échoué : rien n'a été publié. Le rapport donne le détail.",
    "ADAPTER_CRASHED": "Erreur inattendue pendant la transformation du jeu : rien n'a été publié.",
    "VENDOR_ALTERED": "Les fichiers du composant 1ScreenHGSS sont altérés ou incomplets : recopiez 1Screen "
                      "Convert.",
    "REGISTRY_INVALID": "Le catalogue des jeux (dossier profiles) est illisible ou altéré : recopiez 1Screen "
                        "Convert.",
    "SYNTHETIC_FIXTURE_INVALID": "Fixture de test invalide (usage interne aux tests).",
    "DEST_NOT_WRITABLE": "Le dossier de destination n'est pas accessible en écriture (droits, dossier protégé ou en "
                         "lecture seule). Choisissez un dossier personnel.",
    "REPORTS_UNWRITABLE": "Le dossier des rapports de 1Screen Convert n'est pas inscriptible : copiez 1Screen "
                          "Convert dans un dossier personnel (pas dans Program Files ni sur un support en lecture "
                          "seule).",
    "INPUT_CHANGED_SINCE_INSPECTION": "La ROM a changé depuis son analyse : choisissez-la de nouveau. Rien n'a été "
                                      "fait.",
    "OUTPUT_CHANGED_SINCE_INSPECTION": "Le catalogue a changé depuis l'analyse : la sortie choisie ne serait plus "
                                       "celle produite. Choisissez de nouveau la ROM. Rien n'a été fait.",
}
GENERIC = "Refus ou erreur du moteur : voir le rapport."

# ---------------------------------------------------------------------------------------------- phrases fixes
PHRASES = {
    "Choisissez une ROM prise en charge.": "Choisissez une ROM prise en charge.",
    "Choisissez une sortie.": "Choisissez une sortie.",
    "Sortie experimentale : cochez la confirmation.": "Sortie expérimentale : cochez la confirmation.",
    "Choisissez le dossier de destination.": "Choisissez le dossier de destination.",
    "Pret a convertir.": "Prêt à convertir.",
    "Jeu pris en charge : choisissez une sortie.": "Jeu pris en charge : choisissez une sortie.",
    "Conversion terminee.": "Conversion terminée.",
    "Sortie publiee et verifiee.": "Sortie publiée et vérifiée.",
    GENERIC.replace("é", "e"): GENERIC,
}

STATUTS = {
    "SUPPORTED": "Prise en charge",
    "PARTIALLY_SUPPORTED": "Partiellement prise en charge",
    "EXPERIMENTAL": "Expérimentale",
}

# Lexique ferme, mot a mot, pour le catalogue (demontre / limites / jeux) : seulement des mots sans ambiguite.
LEXIQUE = {
    "Demarrage": "Démarrage", "demarrage": "démarrage", "Demontre": "Démontré", "demontre": "démontré",
    "demontree": "démontrée", "demontrees": "démontrées", "Qualifie": "Qualifié", "qualifie": "qualifié",
    "qualifiee": "qualifiée", "ecran": "écran", "ecrans": "écrans", "Ecran": "Écran",
    "dependent": "dépendent", "Compatibilite": "Compatibilité", "compatibilite": "compatibilité",
    "jouees": "jouées", "joues": "joués", "memoire": "mémoire", "apres": "après", "mere": "mère",
    "Pokematos": "Pokématos", "Pokemon": "Pokémon", "Pokegear": "Pokégear", "Pr": "Pr", "Orme": "Orme",
    "identique": "identique", "qualifie,": "qualifié,", "postees": "postées", "experimentale": "expérimentale",
    "experimentales": "expérimentales", "EXPERIMENTAL": "EXPÉRIMENTAL", "EXPERIMENTALE": "EXPÉRIMENTALE",
    "Observe": "Observé", "observe": "observé", "Menu": "Menu", "deplacement": "déplacement",
    "controles": "contrôlés", "Premier": "Premier", "second": "second", "apparait": "apparaît",
    "officiellement": "officiellement", "Sortie": "Sortie", "Dresseur": "Dresseur", "touches": "touches",
    "entrant": "entrant", "verifie": "vérifié", "verifiee": "vérifiée", "verifiees": "vérifiées",
    "etape": "étape", "etapes": "étapes", "deja": "déjà", "Prof.": "Prof.", "precis": "précis",
    "reference": "référence", "Reference": "Référence", "a l'octet pres": "à l'octet près",
    "Argent": "Argent",
    # UXUI-FINAL-REVIEW : mots du catalogue reel (formes non ambigues, ou participes dans ce contexte)
    "avancees": "avancées", "capacite": "capacité", "chargee": "chargée", "complete": "complète",
    "confirmee": "confirmée", "conservees": "conservées", "consommee": "consommée", "constatee": "constatée",
    "constates": "constatés", "constate": "constaté", "dedie": "dédié", "demontres": "démontrés",
    "dessinees": "dessinées", "differe": "diffère", "donnees": "données", "duree": "durée", "entree": "entrée",
    "equipe": "équipe", "esthetique": "esthétique", "esthetiquement": "esthétiquement", "etablies": "établies",
    "ete": "été", "execute": "exécuté", "fleche": "flèche", "infirmiere": "infirmière", "jouee": "jouée",
    "joue": "joué", "Joue": "Joué", "Liee": "Liée", "Meme": "Même", "meme": "même", "modifiee": "modifiée",
    "necessaire": "nécessaire", "observee": "observée", "observees": "observées", "observes": "observés",
    "partagee": "partagée", "premiere": "première", "pres": "près", "prononcee": "prononcée", "prouvees": "prouvées",
    "Qualifiee": "Qualifiée", "ratee": "ratée", "recu": "reçu", "reel": "réel", "refusee": "refusée",
    "regle": "règle", "rejoues": "rejoués", "reouverture": "réouverture", "respecte": "respecté",
    "reussie": "réussie", "revele": "révélé", "scriptes": "scriptés", "soulignes": "soulignés",
    "speciales": "spéciales", "stocke": "stocké", "teste": "testé", "testee": "testée", "testees": "testées",
    "testes": "testés", "traversee": "traversée", "validee": "validée", "controle": "contrôle",
    "Icones": "Icônes", "materiel": "matériel", "privee": "privée", "publiee": "publiée",
    "synthetique": "synthétique", "fabriquee": "fabriquée", "inchange": "inchangé", "inchangee": "inchangée", "inchanges": "inchangés",
}
_WORD = re.compile(r"[A-Za-zÀ-ÿ]+\.?|[^A-Za-zÀ-ÿ]+")


def accentuer(text: str) -> str:
    """Accentue un texte du catalogue mot par mot (lexique ferme). Un mot inconnu reste inchange."""
    text = str(text).replace("a l'octet pres", "à l'octet près").replace("jusqu'a ", "jusqu'à ")
    # « a » n'est accentue que dans des tournures sans ambiguite du catalogue (revue 2)
    for before, after in ((" a la ", " à la "), (" a l'", " à l'"), (" a Maman", " à Maman"), (" a partir ", " à partir ")):
        text = text.replace(before, after)
    text = re.sub(r"\b([A-Z]\d+) a ([A-Z]\d+)\b", r"\1 à \2", text)
    out = []
    for token in _WORD.findall(text):
        bare = token.rstrip(".")
        if bare in LEXIQUE:
            out.append(LEXIQUE[bare] + token[len(bare):])
        else:
            out.append(token)
    return "".join(out)


def explication(code: str) -> str:
    """Phrase accentuee d'un code du moteur ; un code inconnu donne la phrase generique, jamais une trace."""
    return EXPLICATIONS.get(code, GENERIC)


_REVERSE = {v: k for k, v in service.EXPLANATIONS.items()}


def fr(text: str) -> str:
    """Texte du service ou du controleur, pour l'affichage : phrase fixe, explication de code, ou inchange."""
    if text in PHRASES:
        return PHRASES[text]
    if text in _REVERSE:
        return explication(_REVERSE[text])
    return accentuer(text)


STATUTS_COURTS = {"SUPPORTED": "Prise en charge", "PARTIALLY_SUPPORTED": "Partielle", "EXPERIMENTAL": "Expérimentale"}


def statut(code: str) -> str:
    return STATUTS.get(code, code)


def statut_court(code: str) -> str:
    """Pastille d'une ligne de sortie (le statut complet reste dans la ligne de compatibilite et les details)."""
    return STATUTS_COURTS.get(code, code)


def nom_jeu(game: str | None) -> str:
    return accentuer(game or "")


# Nom affiche des sorties connues (le nom technique reste visible) : seulement ce que les rapports etablissent.
SORTIES = {
    "crossover-x7": "menu de combat 2 × 2",
    "crossover-x8": "appels du Pokégear sans L+R",
    "1screenhgss-historique": "sortie historique 1ScreenHGSS",
    "1screenhgss-ss-historique": "sortie historique 1ScreenHGSS (SoulSilver)",
    "curseur-combat": "curseur du menu de combat",
}


def libelle_sortie(name: str) -> str:
    detail = SORTIES.get(name)
    return f"{name} · {detail}" if detail else name
