# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Amorce du dossier portable 1Screen Convert : trouve le moteur a cote de ce fichier, puis lance l'application.

    <python> -B -I lancer.py [--diagnostic | --version | --convertir ...]

Aucun chemin absolu : le moteur est `moteur/` dans le meme dossier que ce fichier (ou le dossier parent
quand le fichier est encore dans la source `engine-lab/portable/`). Rien n'est installe, rien n'est ecrit
hors de ce dossier, sauf la sortie que l'utilisateur choisit. Les donnees locales vont dans `donnees-locales/`.

MACRO-04 : ce fichier reste lisible par un ancien Python (ni f-string, ni annotation) afin d'afficher un message
clair au lieu d'une erreur de syntaxe. Avant tout import du moteur : Python 3.12 exige ; hors --diagnostic et
--version, dependances indispensables controlees (ndspy ; tkinter pour la fenetre). Code 9 = environnement
incomplet, distinct de 2 (refus) et 3 (echec du moteur).
"""

import os
import sys

sys.dont_write_bytecode = True
EXIT_ENVIRONMENT = 9
HERE = os.path.dirname(os.path.abspath(__file__))
INFO_ARGS = ("--diagnostic", "--version", "-h", "--help")


def fail(message):
    sys.stderr.write(message + "\n")
    return EXIT_ENVIRONMENT


def engine_root():
    # MACRO-06 (S4, demontre) : le dossier parent n'est essaye que dans la SOURCE (lancer.py a cote de la recette
    # construire_paquet.py, qui n'est jamais livree). Un dossier portable sans moteur/ ne prend plus le code
    # d'un dossier parent : il signale le moteur introuvable.
    candidates = [os.path.join(HERE, "moteur")]
    if os.path.isfile(os.path.join(HERE, "construire_paquet.py")):
        candidates.append(os.path.dirname(HERE))
    for candidate in candidates:
        if os.path.isfile(os.path.join(candidate, "osc", "__init__.py")) and \
                os.path.isdir(os.path.join(candidate, "profiles")):
            return candidate
    return None


NDSPY_VERSION = "4.2.0"
PIP_HINT = "{0} -m pip install ndspy==4.2.0"


def python_command():
    """Commande a recopier pour installer ndspy dans CE Python (chemin complet entre guillemets)."""
    return '"{0}"'.format(sys.executable) if sys.executable else "python"


def user_site_fallback():
    """rc.5 : `-I` ignore le dossier utilisateur ; un ndspy installe par `pip install --user` (ou par pip quand le
    dossier de Python n'est pas inscriptible) y est pourtant. On l'ajoute EN DERNIER, et seulement s'il contient
    ndspy : c'est le dossier de l'utilisateur, comme son Python ; PYTHONPATH et le dossier courant restent ignores."""
    try:
        import site
        user = site.getusersitepackages()
    except Exception:
        return False
    if user and os.path.isfile(os.path.join(user, "ndspy", "__init__.py")) and user not in sys.path:
        sys.path.append(user)
        return True
    return False


def ndspy_version():
    try:
        import importlib.metadata
        return importlib.metadata.version("ndspy")
    except Exception:
        return None


def missing_dependency(args):
    """Nom de la dependance indispensable absente pour ce mode, ou None."""
    try:
        import ndspy  # noqa: F401
    except ImportError:
        if not user_site_fallback():
            return "ndspy 4.2.0"
        try:
            import ndspy  # noqa: F401,F811
        except ImportError:
            return "ndspy 4.2.0"
    found = ndspy_version()
    if found is not None and found != NDSPY_VERSION:          # rc.5 : une autre version echouerait plus tard
        return "ndspy 4.2.0 (version {0} trouvee)".format(found)
    if not args:
        try:
            import tkinter  # noqa: F401
        except ImportError:
            return "tkinter (fenetre) : le mode --convertir reste utilisable"
    return None


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    if sys.version_info < (3, 12):
        return fail("Python 3.12 est exige (trouve : {0}). Voir LISEZMOI.md, section Depannage.\n"
                    "Python 3.12 or later is required (found: {0}). Install it from python.org, or use the "
                    "standalone Windows .exe from the release page (nothing to install). See README.md, Troubleshooting."
                    .format(sys.version.split()[0]))
    root = engine_root()
    if root is None:
        return fail("Moteur introuvable a cote de lancer.py : recopier le dossier complet.")
    if not any(a in INFO_ARGS for a in args):
        missing = missing_dependency(args)
        if missing is not None:
            command = PIP_HINT.format(python_command())
            return fail("Dependance manquante : {0}. Lancer Diagnostic-1Screen-Convert.cmd (voir LISEZMOI.md).\n"
                        "Missing dependency: {0}. Copy this command into a terminal, run it, then open 1Screen "
                        "Convert again:\n    {1}\n"
                        "(or use the standalone Windows .exe from the release page: nothing to install)."
                        .format(missing, command))
    sys.path.insert(0, root)
    os.environ.setdefault("OSC_DATA_DIR", os.path.join(HERE, "donnees-locales"))
    from osc.app.__main__ import main as app_main
    return app_main(args)


if __name__ == "__main__":
    sys.exit(main())
