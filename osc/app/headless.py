# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Mode sans fenetre : diagnostic de l'installation, et conversion pilotee par le meme controleur que l'interface.

    python -m osc.app --diagnostic
    python -m osc.app --convertir ROM --dossier DOSSIER [--sortie NOM] [--nom FICHIER.nds] [--experimental]

La conversion passe par `Controller` (memes regles que la fenetre), en mode synchrone. Codes de sortie
identiques au CLI : 0 reussite, 2 refus, 3 echec. Aucun acces reseau n'est fait ni necessaire.

MACRO-04 : le diagnostic donne la version, importe reellement ndspy (et pas seulement ses metadonnees) et
verifie que le dossier de donnees (preferences, rapports) est inscriptible ; les rapports de l'application
vont dans ce dossier, comme ceux de la fenetre.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import pathlib
import sys

from .. import service
from . import paths, version_line
from .controller import Controller


def diagnostic(out=sys.stdout) -> int:
    """Verifie ce dont l'application a besoin, sans rien installer ni rien ouvrir."""
    checks = []

    def check(label, fn, tip):
        try:
            detail = fn()
            checks.append((True, label, detail, tip))
        except Exception as exc:          # chaque echec est decrit, aucun ne masque les autres
            checks.append((False, label, getattr(exc, "code", None) or type(exc).__name__, tip))

    def python_version():
        if sys.version_info < (3, 12):
            raise RuntimeError("Python 3.12 exige")
        return sys.version.split()[0]

    def tk():
        import tkinter
        return f"Tk {tkinter.TkVersion} (import seul)"

    def ndspy():
        importlib.import_module("ndspy")
        version = importlib.metadata.version("ndspy")
        if version != "4.2.0":
            raise RuntimeError(version)
        return version

    def upstream():
        from .. import vendor
        vendor.verify()
        return "manifeste 1ScreenHGSS conforme"

    def profiles():
        from ..registry import Registry
        registry = Registry.load()
        return f"{len(registry.profiles)} profil(s), {len(registry.variants)} variante(s)"

    def adapters_():
        from .. import adapters
        return ", ".join(s.name for s in adapters.specs())

    def data():
        # Sans rien creer ni laisser : le premier dossier existant sur le chemin des rapports est sonde.
        target = paths.reports_dir()
        existing = next(p for p in (target, *target.parents) if p.is_dir())
        try:
            service.check_writable(existing)
        except service.Refusal as exc:
            raise service.Refusal("REPORTS_UNWRITABLE", service.explain("REPORTS_UNWRITABLE")) from exc
        return "inscriptible (preferences et rapports)"

    print(f"Version : {version_line()}", file=out)
    check("Python", python_version, "Utiliser Python 3.12 (voir LISEZMOI, section Depannage).")
    check("Interface tkinter", tk, "Python sans tkinter : le mode --convertir reste utilisable.")
    check("Bibliotheque ndspy 4.2.0", ndspy, "ndspy 4.2.0 est exigee par le profil HeartGold.")
    check("Copie de 1ScreenHGSS", upstream, "Le dossier third_party est altere : recopier le moteur.")
    check("Profils", profiles, "Le dossier profiles est absent ou altere : recopier le moteur.")
    check("Adaptateurs", adapters_, "Moteur incomplet : recopier le moteur.")
    check("Dossier de donnees", data, "Copier 1Screen Convert dans un dossier personnel inscriptible.")
    for ok, label, detail, tip in checks:
        print(f"[{'OK' if ok else 'ECHEC'}] {label} : {detail}", file=out)
        if not ok:
            print(f"        -> {tip}", file=out)
    print("Reseau : aucun acces n'est fait ni necessaire.", file=out)
    essential = [c for c in checks if c[1] != "Interface tkinter"]
    return 0 if all(c[0] for c in essential) else 1


def convertir(rom, dossier, sortie=None, nom=None, experimental=False, out=sys.stdout, registry_factory=None,
              reports_root=None, include_synthetic=False) -> int:
    c = Controller(view=None, registry_factory=registry_factory, run_inline=True,
                   reports_root=reports_root or paths.reports_dir(), include_synthetic=include_synthetic)
    c.choose_rom(pathlib.Path(rom))
    for line in c.rom_lines():
        print(line, file=out)
    if c.state != "ROM_OK":
        print(f"Refus : {c.refusal[1]}", file=out)
        return 2
    print("Sorties proposees :", file=out)
    for _name, label in c.output_rows():
        print(f"  - {label}", file=out)
    if sortie is not None:
        if c.inspection.output(sortie) is None:
            print(f"Refus : {service.explain('OUTPUT_NOT_OFFERED')}", file=out)
            return 2
        c.select_output(sortie)
    c.set_confirmed(experimental)
    c.set_directory(pathlib.Path(dossier))
    if nom is not None:
        c.set_filename(nom)
    if not c.start():
        print(f"Refus : {c.readiness()[1]}", file=out)
        return 2
    for row in c.step_rows():
        print(row, file=out)
    print(c.status_text(), file=out)
    result = c.result
    if result is None:
        return 3
    if result.report_path is not None:
        print(f"Rapport : {result.report_path.name}", file=out)
    return 0 if result.ok else (2 if result.outcome == "REFUSED" else 3)
