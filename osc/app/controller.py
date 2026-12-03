# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Controleur de l'interface : l'etat du parcours et tous les textes, sans aucune dependance graphique.

La vue (tkinter) ne fait qu'afficher ce que rend le controleur et lui transmettre les actions de
l'utilisateur. Rien ne se convertit sans `start()`, appele uniquement par le bouton Convertir.

MACRO-04 : la destination est sondee en ecriture des qu'elle est choisie, le dossier des rapports avant le
premier lancement (refus clair au lieu d'un echec apres la transformation) ; une erreur d'ecriture des
preferences est signalee dans le journal sans interrompre l'interface ; toute erreur imprevue au choix de la
ROM devient un refus lisible.
"""

from __future__ import annotations

import pathlib
import queue
import threading

from .. import service
from ..errors import EngineFailure, Refusal, describe_exception

FALLBACK_OUTPUT = "lr-swap"              # rc.5 : repli propose quand 1ScreenHGSS echoue sur une ROM sans profil

SYMBOLS = {"attente": "  ", "en_cours": "..", "ok": "OK", "echec": "XX"}


class Controller:
    def __init__(self, view=None, registry_factory=None, run_inline=False, reports_root=None, prefs=None,
                 include_synthetic=False):
        self.view = view
        self.include_synthetic = include_synthetic       # tests seulement ; jamais par l'interface
        self.registry_factory = registry_factory
        self.run_inline = run_inline
        self.reports_root = reports_root
        self.prefs = prefs
        self.state = "VIDE"
        self.inspection = None
        self.refusal = None
        self.choice = None
        self.directory = None
        self.dest_problem = None
        self.reports_problem = None
        self.reports_checked = False
        self.filename = None
        self.filename_edited = False
        self.confirmed = False
        self.steps = {}
        self.journal = []
        self.result = None
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.worker = None

    # ------------------------------------------------------------------ actions de l'utilisateur
    def _registry(self):
        return self.registry_factory() if self.registry_factory else None

    def choose_rom(self, path) -> None:
        if self.state == "EN_COURS":
            return
        self.inspection, self.refusal, self.choice, self.result = None, None, None, None
        self.confirmed, self.filename_edited = False, False
        self.log(f"ROM choisie : {service.display_text(pathlib.Path(path).name, 120)}")
        try:
            self.inspection = service.inspect(pathlib.Path(path), self._registry(), self.include_synthetic)
        except Refusal as exc:
            return self._refuse(exc.code)
        except Exception:                        # jamais attendu : un refus lisible plutot qu'une trace
            return self._refuse("UNEXPECTED_ERROR")
        if not self.inspection.supported:
            self.refusal = (self.inspection.code, self.inspection.explanation)
            self.state = "REFUSEE"
            self.log(f"Non pris en charge ({self.inspection.code}) : {self.inspection.explanation}")
            return self.refresh()
        self.state = "ROM_OK"
        self.log(f"Reconnu : {self.inspection.game} ({self.inspection.profile_id})")
        default = self.inspection.default or self.inspection.outputs[0]
        self.select_output(default.name)

    def _refuse(self, code: str) -> None:
        self.inspection = None
        self.refusal = (code, service.explain(code))
        self.state = "REFUSEE"
        self.log(f"Refus ({code}) : {service.explain(code)}")
        self.refresh()

    def select_output(self, name: str) -> None:
        if self.state == "EN_COURS" or self.inspection is None or self.inspection.output(name) is None:
            return
        self.choice = self.inspection.output(name)
        self.confirmed = False
        if not self.filename_edited:
            self.filename = service.suggest_name(self.inspection.path, self.choice.name)
        self.log(f"Sortie : {self.choice.name}" + (" (experimentale)" if self.choice.experimental else ""))
        self.refresh()

    def set_confirmed(self, value: bool) -> None:
        if self.state != "EN_COURS":
            self.confirmed = bool(value) and self.choice is not None and self.choice.experimental
            self.refresh()

    def set_directory(self, path) -> None:
        if self.state != "EN_COURS" and path:
            self.directory = pathlib.Path(path)
            self.dest_problem = None
            try:
                service.check_writable(self.directory)
            except Refusal as exc:
                self.dest_problem = exc.code
                self.log(f"Destination refusee ({exc.code}) : {service.explain(exc.code)}")
            self.refresh()

    def set_filename(self, name: str) -> None:
        if self.state != "EN_COURS":
            self.filename, self.filename_edited = name, True
            self.refresh()

    def _reports_ready(self) -> str | None:
        """Sonde le dossier des rapports une fois (puis apres chaque conversion) : code du refus ou None."""
        if not self.reports_checked:
            self.reports_checked = True
            try:
                service.check_reports(self.reports_root)
                self.reports_problem = None
            except Refusal as exc:
                self.reports_problem = exc.code
        return self.reports_problem

    def readiness(self) -> tuple[bool, str]:
        if self.inspection is None or not self.inspection.supported:
            return False, "Choisissez une ROM prise en charge."
        if self.choice is None:
            return False, "Choisissez une sortie."
        if self.choice.experimental and not self.confirmed:
            return False, "Sortie experimentale : cochez la confirmation."
        if self.directory is None:
            return False, "Choisissez le dossier de destination."
        try:
            service.check_destination(self.directory, self.filename or "", self.inspection.path)
        except Refusal as exc:
            return False, service.explain(exc.code)
        if self.dest_problem is not None:
            return False, service.explain(self.dest_problem)
        problem = self._reports_ready()
        if problem is not None:
            return False, service.explain(problem)
        return True, "Pret a convertir."

    def start(self) -> bool:
        ready, reason = self.readiness()
        if self.state == "EN_COURS" or not ready:
            self.log(f"Conversion non lancee : {reason}")
            self.refresh()
            return False
        self.state, self.result = "EN_COURS", None
        self.cancel.clear()
        self.steps = {name: "attente" for name, _label in service.STEPS}
        self.log(f"Conversion lancee : {self.choice.name} -> {service.display_text(self.filename, 120)}")
        args = (self.inspection, self.choice.name, self.directory, self.filename)
        kwargs = dict(experimental_confirmed=self.confirmed, listener=self._on_step, cancel=self.cancel,
                      registry=self._registry(), reports_root=self.reports_root)
        if self.run_inline:
            self._work(args, kwargs)
            self.poll()
        else:
            self.worker = threading.Thread(target=self._work, args=(args, kwargs), daemon=True)
            self.worker.start()
        self.refresh()
        return True

    def fallback_swap(self) -> bool:
        """rc.5 : apres GENERIC_HGSS_FAILED, la meme ROM en echange L+R simple, en un clic explicite.

        Le bouton nomme la sortie experimentale : ce clic vaut la confirmation. Si la destination ne convient pas,
        l'ecran revient a « pret » avec la raison, sans rien lancer."""
        if self.state == "EN_COURS" or self.inspection is None or self.inspection.output(FALLBACK_OUTPUT) is None:
            return False
        self.state, self.result = "ROM_OK", None
        self.select_output(FALLBACK_OUTPUT)
        self.confirmed = self.choice is not None and self.choice.name == FALLBACK_OUTPUT
        self.log("Repli demande : echange L+R simple")
        return self.start()

    def request_cancel(self) -> None:
        if self.state == "EN_COURS":
            self.cancel.set()
            self.log("Interruption demandee : elle prend effet au prochain controle (rien ne sera publie).")
            self.refresh()

    # ------------------------------------------------------------------ travail en arriere-plan
    def _on_step(self, check, state, detail):
        self.events.put(("step", check, state, detail))

    def _work(self, args, kwargs):
        try:
            result = service.run(*args, **kwargs)
        except (Exception, KeyboardInterrupt, SystemExit) as exc:   # jamais attendu : run rend toujours un resultat
            # rc.5 : un KeyboardInterrupt (Annuler) ne tue plus le fil en silence ; l'ecran quitte « Conversion... »
            code = "INTERRUPTED" if isinstance(exc, KeyboardInterrupt) else "UNEXPECTED_ERROR"
            result = EngineFailure(code, describe_exception(exc))
        self.events.put(("fin", result))

    def _save_preference(self) -> None:
        try:
            self.prefs.update(derniere_sortie=self.choice.name)
        except (OSError, ValueError) as exc:
            self.log(f"Preferences non enregistrees ({type(exc).__name__}) : la conversion n'est pas concernee.")

    def poll(self) -> None:
        changed = False
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            changed = True
            if event[0] == "step":
                _kind, check, state, _detail = event
                if check in self.steps:
                    self.steps[check] = state
                    if state != "en_cours":
                        self.log(f"[{SYMBOLS.get(state, '?')}] {service.step_label(check, self.inspection)}")
                if check == "preflight" and state == "ok":
                    self.steps["transform"] = "en_cours"
                if check in ("no_degradation", "stage_trace") and self.steps.get("transform") == "en_cours":
                    self.steps["transform"] = "ok"
            else:
                result = event[1]
                self.reports_checked = False           # le dossier des rapports sera resonde
                if isinstance(result, EngineFailure):
                    self.state = "ECHEC"
                    self.log(f"Erreur inattendue : {result.message}")
                else:
                    self.result = result
                    self.state = "TERMINEE" if result.ok else "ECHEC"
                    if result.ok:
                        self.log(f"Termine : {service.display_text(result.output_path.name, 120)}, "
                                 f"empreinte {result.output_sha256[:16]}..., verifiee")
                    else:
                        self.log(f"Echec ({result.code}) : {result.explanation}")
                        if getattr(result, "detail", ""):              # rc.5 : detail technique, sans chemin
                            self.log(f"Detail : {service.display_text(result.detail, 300)}")
                        for name in self.steps:
                            if self.steps[name] == "en_cours":
                                self.steps[name] = "echec"
                    if result.cleaned:
                        self.log(f"Temporaires de cette conversion retires : {len(result.cleaned)}")
                    if self.prefs is not None and result.ok:
                        self._save_preference()
        if changed:
            self.refresh()

    # ------------------------------------------------------------------ textes pour la vue
    def log(self, line: str) -> None:
        self.journal.append(line)

    def refresh(self):
        if self.view is not None:
            self.view.refresh()

    def rom_lines(self) -> list[str]:
        if self.inspection is None:
            return [self.refusal[1]] if self.refusal else ["Aucune ROM choisie."]
        i = self.inspection
        lines = [f"Titre interne : {i.title}", f"Code de jeu : {i.game_code} ({i.region})",
                 f"Taille : {i.size} octets", f"SHA-256 : {i.sha256}"]
        if i.supported:
            lines.insert(0, f"Jeu : {i.game}")
        else:
            lines.insert(0, f"NON PRIS EN CHARGE : {i.explanation}")
        return lines

    def output_rows(self) -> list[tuple[str, str]]:
        rows = []
        for o in (self.inspection.outputs if self.inspection else ()):
            tags = [o.status]
            if o.default:
                tags.append("par defaut")
            if o.experimental:
                tags.append("experimentale")
            if o.base:
                tags.append("sortie historique")
            rows.append((o.name, f"{o.name}  [{', '.join(tags)}]"))
        return rows

    def limitation_text(self) -> str:
        if self.choice is None:
            return ""
        c = self.choice
        parts = []
        if c.experimental:
            parts.append("EXPERIMENTALE : non validee pour le jeu. A utiliser seulement pour des essais, "
                         "avec une copie de vos sauvegardes.")
        if c.demonstrated:
            parts.append("Demontre :\n" + "\n".join(f"  - {d}" for d in c.demonstrated))
        parts.append("Limites :\n" + "\n".join(f"  - {d}" for d in c.limitations))
        parts.append("Validation globale du produit : NON.")
        return "\n\n".join(parts)

    def step_rows(self) -> list[str]:
        return [f"[{SYMBOLS.get(self.steps.get(name, 'attente'), '  ')}] {label}" for name, label in service.STEPS]

    def status_text(self) -> str:
        if self.state == "EN_COURS":
            current = next((service.step_label(n, self.inspection) for n, s in self.steps.items() if s == "en_cours"), None)
            return f"Conversion en cours : {current or 'controle suivant'}"
        if self.state == "TERMINEE":
            return f"Termine : {self.result.output_path.name} (verifiee)"
        if self.state == "ECHEC":
            return f"Echec : {self.result.explanation if self.result else 'erreur inattendue'}"
        if self.state == "REFUSEE":
            return f"Refus : {self.refusal[1]}"
        return self.readiness()[1]

    @property
    def can_start(self) -> bool:
        return self.state != "EN_COURS" and self.readiness()[0]

    @property
    def can_cancel(self) -> bool:
        return self.state == "EN_COURS"

    @property
    def needs_confirmation(self) -> bool:
        return self.choice is not None and self.choice.experimental
