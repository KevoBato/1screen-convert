# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Point d'entree de `1Screen-Convert.exe` (fork) : le meme role que lancer.py, sans Python a installer.

L'executable embarque seulement Python, tkinter et ndspy (dossier `runtime/`). Le moteur reste le dossier lisible
`moteur/` a cote de lui, importe depuis ses sources comme avec 1Screen-Convert.cmd : memes controles, meme
verification de la copie 1ScreenHGSS, meme dossier de donnees (`donnees-locales/`). Rien n'est installe.
"""

import os
import sys

sys.dont_write_bytecode = True
EXIT_ENVIRONMENT = 9


def here():
    return os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))


def alert(message):
    """Fenetre sans console : un message Windows plutot qu'une sortie invisible."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "1Screen Convert", 0x10)
    except Exception:
        sys.stderr.write(message + "\n")


def main():
    root = os.path.join(here(), "moteur")
    if not (os.path.isfile(os.path.join(root, "osc", "__init__.py")) and os.path.isdir(os.path.join(root, "profiles"))):
        alert("Engine not found next to 1Screen-Convert.exe: copy the whole folder again.")
        return EXIT_ENVIRONMENT
    sys.path.insert(0, root)
    os.environ.setdefault("OSC_DATA_DIR", os.path.join(here(), "donnees-locales"))
    from osc.app.__main__ import main as app_main
    return app_main(sys.argv[1:])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException as exc:                   # jamais attendu : un message lisible plutot qu'un arret muet
        alert(f"1Screen Convert could not start ({type(exc).__name__}: {exc}).")
        sys.exit(3)
