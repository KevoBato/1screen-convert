# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Application locale 1Screen Convert (MACRO-03, prototype ; MACRO-04, candidate V2) : fenetre tkinter et mode sans fenetre.

Elle n'ajoute aucune regle de conversion : tout passe par `osc.service`, donc par le pipeline du CLI.
Prototype non valide par un essai humain ; l'ergonomie n'est pas declaree validee.

UXUI-FINAL-REVIEW : 2.0.0-rc.2 ; MULTI-JEUX : 2.1.0-rc.1 (voie generique, couche universelle L+R) ; FINAL-01 : 2.1.0-rc.2
(combats de 5e generation, barre des attaques, details, menu X) ; CLOSURE-02 : 2.1.0-rc.3 ; FINAL-PRODUCT : 2.1.0-rc.4 ; RC5 (retours Reddit) : 2.1.0-rc.5
(barre de combat Platine, signalement de compatibilite) ; DA D'ORIGINE (barres de combat dans le dessin de chaque
jeu) : 2.1.0-rc.6.
Identifiant EXPERIMENTAL de la candidate : il ne correspond a aucune etiquette (tag) Git ni a aucune version
officielle. La version du moteur (`osc.__version__`) est inchangee : la fixer revient a l'integration.
"""

APP_NAME = "1Screen Convert"
APP_VERSION = "2.1.0-rc.6"
CANDIDATE_ID = "OSC-V2-1-RC6"


def version_line() -> str:
    from .. import __version__
    return f"{APP_NAME} {APP_VERSION} ({CANDIDATE_ID}, pre-version publique), moteur OSC {__version__}"
