# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Point d'entree de l'application : `python -m osc.app` ouvre la fenetre ; les options passent sans fenetre.

CLOSURE (labo) : `--interface moderne` (osc.app.gui2) ou `classique` (ancienne fenetre, repli).
ROMCONVERT (labo) : `--interface romconvert` (osc.app.gui3, interface anglaise 1Screen Convert).
Fork : `--interface lanceur` (defaut, osc.app.gui4, style lanceur de jeux).
MACRO-04 : `--version` ; sans tkinter, la fenetre ne s'ouvre pas et un message clair (code 9, environnement
incomplet) remplace la trace Python.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

EXIT_ENVIRONMENT = 9


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="1screen-convert", description="1Screen Convert : conversion mono-ecran (prototype)")
    p.add_argument("--version", action="store_true", help="afficher la version, sans fenetre")
    p.add_argument("--diagnostic", action="store_true", help="verifier l'installation, sans fenetre")
    p.add_argument("--convertir", type=pathlib.Path, metavar="ROM", help="convertir sans fenetre")
    p.add_argument("--dossier", type=pathlib.Path, help="dossier de destination (avec --convertir)")
    p.add_argument("--sortie", help="nom de la sortie ; sans lui, la sortie par defaut")
    p.add_argument("--nom", help="nom du fichier produit (.nds)")
    p.add_argument("--experimental", action="store_true", help="confirmer une sortie experimentale")
    p.add_argument("--interface", choices=("lanceur", "romconvert", "moderne", "classique"), default="lanceur",
                   help="style lanceur (defaut du fork), 1Screen Convert (labo ROMCONVERT), fenetre moderne, ou "
                        "ancienne fenetre de repli")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    if args.version:
        from . import version_line
        print(version_line())
        return 0
    from . import headless
    if args.diagnostic:
        return headless.diagnostic()
    if args.convertir is not None:
        if args.dossier is None:
            print("Refus : --dossier est exige avec --convertir.")
            return 2
        return headless.convertir(args.convertir, args.dossier, args.sortie, args.nom, args.experimental)
    try:
        import tkinter  # noqa: F401  verifie AVANT de construire quoi que ce soit
    except ImportError:
        print("La fenetre ne peut pas s'ouvrir : ce Python n'a pas tkinter. Le mode --convertir reste "
              "utilisable (voir LISEZMOI.md).", file=sys.stderr)
        return EXIT_ENVIRONMENT
    if args.interface == "classique":
        from . import gui        # pragma: no cover - ouvre une vraie fenetre, jamais dans les tests
        return gui.main()
    if args.interface == "moderne":
        from . import gui2       # pragma: no cover - ouvre une vraie fenetre, jamais dans les tests
        return gui2.main()
    if args.interface == "romconvert":
        from . import gui3       # pragma: no cover - ouvre une vraie fenetre, jamais dans les tests
        return gui3.main()
    from . import gui4           # pragma: no cover - ouvre une vraie fenetre, jamais dans les tests
    return gui4.main()


if __name__ == "__main__":
    sys.exit(main())
