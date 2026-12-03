# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Orchestration commune (MACRO-03) : le parcours utilisateur, au-dessus du pipeline, sans le dupliquer.

Le moteur ne change pas : identification, registre, empreintes, pipeline, rapport sont ceux du CLI. Ce
module ajoute seulement ce dont une interface a besoin :
- `inspect`  : decrire une ROM personnelle et dire, en francais clair, ce qu'on peut en faire ;
- `check_destination` : valider un dossier et un nom de sortie AVANT toute lecture longue ;
- `run`      : lancer la conversion choisie, avec une progression faite des VRAIS controles du pipeline,
               une interruption possible entre deux controles (atomique : rien n'est publie), le rapport
               ecrit comme par le CLI, puis une verification independante de la sortie publiee.
Aucun profil synthetique n'est jamais propose : le registre par defaut (catalogue livre) les refuse.
Aucun controle ne peut etre desactive : il n'existe aucun parametre pour cela.

MACRO-04 (candidate V2), corrections de defauts DEMONTRES sur le code MACRO-03 (tests/d0-defauts-macro03.json) :
- liaison analyse -> conversion : la conversion porte sur la ROM ANALYSEE (meme SHA-256) et produit la sortie
  CHOISIE ; si le fichier ou le catalogue a change entre-temps, refus avant toute transformation ;
- destination et dossier des rapports sondes en ecriture AVANT la transformation (plus d'echec tardif) ;
- `run` ne laisse plus echapper d'exception : une erreur apres publication retire la sortie et un rapport
  est tout de meme ecrit ; un catalogue illisible devient un refus clair (REGISTRY_INVALID) ;
- explications pour tous les codes que l'application peut rencontrer ; noms reserves de Windows complets.
"""

from __future__ import annotations

import dataclasses
import hashlib
import os
import pathlib
import re
import threading
import unicodedata
import uuid
from typing import Callable

from . import compat, pipeline, report
from .errors import EngineFailure, Refusal, RegistryError, describe_exception
from .identify import describe, read_rom
from .registry import Registry, base_output_name
from .universal import route

# Etapes reelles du pipeline, dans l'ordre ou elles sont enregistrees (contre-verifie par les tests).
STEPS = (
    ("output_path", "Destination verifiee"),
    ("profile", "Jeu identifie : profil exact"),
    ("adapter_game", "Adaptateur compatible avec ce jeu"),
    ("preflight", "Versions du moteur verifiees"),
    ("transform", "Transformation de la ROM (non interruptible)"),
    ("stage_trace", "Etapes de transformation verifiees"),
    ("no_degradation", "Aucune degradation"),
    ("output_differs_from_input", "Sortie differente de l'entree"),
    ("output_header", "En-tete de la sortie valide"),
    ("output_game_code", "Code de jeu conserve"),
    ("output_size", "Taille de reference"),
    ("output_sha256", "Empreinte de reference"),
    ("output_staged", "Fichier temporaire relu"),
    ("input_unchanged_before_publication", "ROM d'origine inchangee"),
    ("output_on_disk", "Sortie publiee et relue"),
    ("input_unchanged", "ROM d'origine toujours inchangee"),
)
STEP_LABELS = dict(STEPS)
# Voie generique (sans profil exact) : ces controles ont un autre sens, voir _convert_generic.
GENERIC_STEP_LABELS = {**STEP_LABELS, "profile": "Jeu identifie : voie generique",
                       "adapter_game": "Couche applicable a ce jeu",
                       "output_size": "Taille compatible avec une cartouche DS",
                       "output_sha256": "Seconde conversion identique"}


def step_label(check: str, inspection=None) -> str:
    generic = inspection is not None and inspection.supported and inspection.profile_id is None
    return (GENERIC_STEP_LABELS if generic else STEP_LABELS)[check]

EXPLANATIONS = {
    "GENERIC_MATCH": "Aucun profil exact pour ce fichier : des sorties generiques experimentales sont proposees.",
    "GENERIC_HGSS_FAILED": "La conversion 1ScreenHGSS n'a pas pu s'appliquer a ce fichier : essayez la sortie lr-swap.",
    "GAME_UNKNOWN": "Ce jeu n'est pas reconnu. 1Screen Convert ne convertit que les jeux qu'il connait exactement.",
    "GAME_UNSUPPORTED": "Ce jeu est identifie, mais il n'est pas pris en charge.",
    "ROM_UNKNOWN": "Le jeu est reconnu, mais ce fichier precis n'a aucun profil verifie (autre version, ou "
                   "fichier modifie). Seul un dump d'origine exact peut etre converti.",
    "ROM_INVALID": "Le fichier ressemble a une ROM DS, mais son en-tete ou son contenu est invalide.",
    "ROM_ALREADY_PATCHED": "Cette ROM a deja ete convertie. Choisissez le dump d'origine.",
    "PROFILE_MISMATCH": "Le fichier ne correspond pas exactement au profil attendu.",
    "NOT_A_ROM": "Ce fichier n'est pas une ROM Nintendo DS.",
    "INPUT_NOT_FOUND": "Le fichier choisi est introuvable.",
    "INPUT_NOT_A_FILE": "Le chemin choisi n'est pas un fichier.",
    "INPUT_UNREADABLE": "Le fichier ne peut pas etre lu (il est peut-etre ouvert ou verrouille par un autre "
                        "programme).",
    "EXPERIMENTAL_NOT_ALLOWED": "Cette sortie est experimentale : il faut la confirmer explicitement.",
    "EXPERIMENTAL_NOT_CONFIRMED": "Cette sortie est experimentale : cochez la confirmation pour la demander.",
    "VARIANT_UNKNOWN": "Cette sortie n'existe pas pour ce jeu.",
    "OUTPUT_NOT_OFFERED": "Cette sortie n'est pas proposee pour ce jeu.",
    "VARIANT_MISMATCH": "Cette sortie ne correspond pas a ce fichier.",
    "DEST_MISSING": "Le dossier de destination n'existe pas.",
    "DEST_NOT_A_DIRECTORY": "La destination n'est pas un dossier.",
    "NAME_INVALID": "Ce nom de fichier n'est pas accepte (caracteres interdits, nom reserve, ou chemin).",
    "NAME_EXTENSION": "Le nom de sortie doit se terminer par .nds.",
    "OUTPUT_IS_INPUT": "La sortie ne peut pas remplacer la ROM d'origine.",
    "OUTPUT_EXISTS": "Un fichier porte deja ce nom : il ne sera jamais ecrase. Choisissez un autre nom.",
    "OUTPUT_OUTSIDE_ROOT": "La sortie doit rester dans le dossier choisi.",
    "OUTPUT_BAD_NAME": "La sortie doit porter l'extension .nds.",
    "OUTPUT_BAD_PATH": "Le chemin de sortie est invalide.",
    "ADAPTER_UNKNOWN": "Le moteur ne dispose pas de l'adaptateur de ce jeu.",
    "ADAPTER_GAME_MISMATCH": "L'adaptateur ne sert pas ce jeu : rien n'a ete fait.",
    "ADAPTER_NATURE_MISMATCH": "Profil et adaptateur incompatibles : rien n'a ete fait.",
    "ENGINE_VERSION_MISMATCH": "Une version du moteur ne correspond pas au profil : l'installation est a verifier.",
    "PROFILE_OPTION_INVALID": "Le profil contient une option inconnue : l'installation est a verifier.",
    "DEPENDENCY_MISSING": "Une dependance du moteur est absente (voir le diagnostic).",
    "BUILD_DEGRADED": "La conversion aurait ete incomplete : elle est refusee.",
    "STAGE_TRACE_INVALID": "Les etapes de transformation sont incoherentes : rien n'a ete publie.",
    "OUTPUT_UNCHANGED": "La sortie serait identique a l'entree : rien n'a ete publie.",
    "OUTPUT_INVALID": "La sortie produite est invalide : rien n'a ete publie.",
    "OUTPUT_MISMATCH": "La sortie ne correspond pas a la reference attendue : rien n'a ete publie.",
    "OUTPUT_WRITE_MISMATCH": "Le fichier ecrit differe de ce qui a ete verifie : il a ete retire.",
    "INPUT_CHANGED": "La ROM d'origine a change pendant la conversion : rien n'est conserve.",
    "IO_ERROR": "Erreur d'ecriture ou de lecture (disque plein, droits, fichier verrouille).",
    "INTERRUPTED": "Conversion interrompue : rien n'a ete publie.",
    "UNEXPECTED_ERROR": "Erreur inattendue : rien n'a ete publie. Le rapport donne le detail.",
    "REPORT_FAILED": "Le rapport n'a pas pu etre ecrit : la conversion est annulee.",
    "VERIFY_FAILED": "La verification finale de la sortie a echoue.",
    # MACRO-04 : codes du moteur que l'application pouvait rencontrer sans explication (defaut N).
    "ADAPTER_FAILED": "La transformation du jeu a echoue : rien n'a ete publie. Le rapport donne le detail.",
    "ADAPTER_CRASHED": "Erreur inattendue pendant la transformation du jeu : rien n'a ete publie.",
    "VENDOR_ALTERED": "Les fichiers du composant 1ScreenHGSS sont alteres ou incomplets : recopiez 1Screen Convert.",
    "REGISTRY_INVALID": "Le catalogue des jeux (dossier profiles) est illisible ou altere : recopiez 1Screen Convert.",
    "SYNTHETIC_FIXTURE_INVALID": "Fixture de test invalide (usage interne aux tests).",
    # MACRO-04 : nouveaux refus, tous AVANT la transformation.
    "DEST_NOT_WRITABLE": "Le dossier de destination n'est pas accessible en ecriture (droits, dossier protege "
                         "ou en lecture seule). Choisissez un dossier personnel.",
    "REPORTS_UNWRITABLE": "Le dossier des rapports de 1Screen Convert n'est pas inscriptible : copiez 1Screen Convert "
                          "dans un dossier personnel (pas dans Program Files ni sur un support en lecture seule).",
    "INPUT_CHANGED_SINCE_INSPECTION": "La ROM a change depuis son analyse : choisissez-la de nouveau. Rien n'a "
                                      "ete fait.",
    "OUTPUT_CHANGED_SINCE_INSPECTION": "Le catalogue a change depuis l'analyse : la sortie choisie ne serait plus "
                                       "celle produite. Choisissez de nouveau la ROM. Rien n'a ete fait.",
}

# Noms reserves documentes par Windows : CON, PRN, AUX, NUL, COM0-9, LPT0-9, les chiffres en exposant
# (COM¹ ... LPT³), CONIN$ et CONOUT$ ; reconnus aussi suivis d'espaces ou de points avant l'extension.
_SUPERSCRIPTS = "¹²³"
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                     *(f"{p}{d}" for p in ("COM", "LPT") for d in "0123456789" + _SUPERSCRIPTS)}
_FORBIDDEN_CHARS = set('<>:"/\\|?*')
MAX_NAME = 120
_PROBE = ".osc-sonde.{}.ecriture"           # sonde d'ecriture : jamais confondue avec un temporaire du pipeline


class Interrupted(KeyboardInterrupt):
    """Demande d'arret entre deux controles : le pipeline la traite comme une interruption (retrait)."""


def explain(code: str) -> str:
    return EXPLANATIONS.get(code, "Refus ou erreur du moteur : voir le rapport.")


def display_text(value, limit: int = 64) -> str:
    """Texte venu de la ROM, rendu affichable : jamais interprete, jamais execute, borne en longueur."""
    text = "".join(ch if ch.isprintable() and ch not in "\r\n\t" else "?" for ch in str(value))
    return text[:limit]


@dataclasses.dataclass(frozen=True)
class OutputChoice:
    name: str
    status: str
    default: bool
    experimental: bool
    base: bool
    demonstrated: tuple[str, ...]
    limitations: tuple[str, ...]
    validations: tuple[str, ...]


@dataclasses.dataclass(frozen=True)
class Inspection:
    path: pathlib.Path
    supported: bool
    code: str
    explanation: str
    title: str
    game_code: str
    region: str
    size: int
    sha256: str
    game: str | None
    profile_id: str | None
    outputs: tuple[OutputChoice, ...]

    def output(self, name: str) -> OutputChoice | None:
        return next((o for o in self.outputs if o.name == name), None)

    @property
    def default(self) -> OutputChoice | None:
        return next((o for o in self.outputs if o.default), None)


def _registry(registry: Registry | None) -> Registry:
    """Le registre fourni, ou le catalogue livre ; un catalogue illisible est un refus clair, sans chemin."""
    if registry is not None:
        return registry
    try:
        return Registry.load()
    except (RegistryError, OSError) as exc:
        raise Refusal("REGISTRY_INVALID", explain("REGISTRY_INVALID")) from exc


def inspect(path: pathlib.Path, registry: Registry | None = None, include_synthetic: bool = False) -> Inspection:
    """Identifie la ROM et liste les sorties proposees. Ne leve qu'un `Refusal` (lecture ou catalogue)."""
    path = pathlib.Path(path)
    registry = _registry(registry)
    data = read_rom(path)
    identity = describe(data)
    decision = registry.decide(identity)
    # Pris en charge : un profil exact existe (sa sortie par defaut peut etre experimentale).
    supported = decision.profile is not None and decision.code in ("PROFILE_MATCH", "EXPERIMENTAL_NOT_ALLOWED")
    outputs = ()
    profile = decision.profile if supported else None
    if profile is not None:
        # Pour CETTE ROM, une sortie d'adaptateur experimental est proposee, marquee experimentale : la
        # conversion exige alors la confirmation explicite (EXPERIMENTAL_NOT_CONFIRMED sinon).
        entry = next((e for e in compat.user_catalog(registry, include_synthetic, include_experimental=True)
                      if e["profil"] == profile.id), None)
        if entry is not None:
            base = base_output_name(profile)
            outputs = tuple(OutputChoice(o["sortie"], o["statut"], o.get("defaut", False),
                                         o["statut"] == "EXPERIMENTAL", o["sortie"] == base,
                                         tuple(o["demontre"]), tuple(o["limites"]), tuple(o["validations"]))
                            for o in entry["sorties"])
        else:                       # profil non visible pour l'utilisateur (synthetique) : rien n'est propose
            supported, profile = False, None
    if not supported and decision.code in route.OFFERED_FOR:
        plans = route.plans_for(data)               # voie generique : toujours experimentale
        if plans:
            outputs = tuple(OutputChoice(p.name, "EXPERIMENTAL", i == 0, True, False, p.demonstrated,
                                         p.limitations, ()) for i, p in enumerate(plans))
            return Inspection(path, True, "GENERIC_MATCH", explain("GENERIC_MATCH"), display_text(identity.title),
                              display_text(identity.game_code, 4), display_text(identity.region), identity.size,
                              identity.sha256, display_text(identity.title), None, outputs)
    code = "PROFILE_MATCH" if supported else decision.code
    explanation = ("Jeu pris en charge : choisissez une sortie." if supported else explain(decision.code))
    return Inspection(path, bool(supported), code, explanation, display_text(identity.title),
                      display_text(identity.game_code, 4), display_text(identity.region), identity.size,
                      identity.sha256, display_text(profile.game) if profile else None,
                      profile.id if profile else None, outputs)


def suggest_name(input_path: pathlib.Path, output: str) -> str:
    stem = re.sub(r"[^\w.-]+", "-", unicodedata.normalize("NFC", pathlib.Path(input_path).stem)).strip("-.")
    return f"{(stem or 'rom')[:60]}-{output}.nds"


def check_name(name: str) -> str:
    if not isinstance(name, str) or not name or len(name) > MAX_NAME:
        raise Refusal("NAME_INVALID", explain("NAME_INVALID"))
    if any(ch in _FORBIDDEN_CHARS or not ch.isprintable() for ch in name) or name in (".", "..") \
            or ".." in name or name != name.strip() or name.endswith("."):
        raise Refusal("NAME_INVALID", explain("NAME_INVALID"))
    if pathlib.PureWindowsPath(name).stem.split(".")[0].rstrip(" .").upper() in _WINDOWS_RESERVED:
        raise Refusal("NAME_INVALID", explain("NAME_INVALID"))
    if not name.lower().endswith(".nds") or len(name) <= 4:
        raise Refusal("NAME_EXTENSION", explain("NAME_EXTENSION"))
    return name


def check_destination(directory: pathlib.Path, name: str, input_path: pathlib.Path) -> pathlib.Path:
    """Dossier existant, nom simple et sur, jamais l'entree, jamais un fichier existant."""
    directory = pathlib.Path(directory)
    try:
        if not directory.exists():
            raise Refusal("DEST_MISSING", explain("DEST_MISSING"))
        if not directory.is_dir():
            raise Refusal("DEST_NOT_A_DIRECTORY", explain("DEST_NOT_A_DIRECTORY"))
        target = directory / check_name(name)
        if target.resolve() == pathlib.Path(input_path).resolve():
            raise Refusal("OUTPUT_IS_INPUT", explain("OUTPUT_IS_INPUT"))
        if target.exists():
            raise Refusal("OUTPUT_EXISTS", explain("OUTPUT_EXISTS"))
        if target.resolve().parent != directory.resolve():
            raise Refusal("NAME_INVALID", explain("NAME_INVALID"))
    except OSError as exc:                      # dossier inaccessible : refus clair, jamais une exception
        raise Refusal("DEST_NOT_WRITABLE", explain("DEST_NOT_WRITABLE")) from exc
    return target


def _probe(directory: pathlib.Path) -> None:
    """Cree puis efface un fichier sonde (creation exclusive) : leve OSError si le dossier refuse l'ecriture."""
    probe = directory / _PROBE.format(uuid.uuid4().hex)
    fd = os.open(probe, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))
    try:
        os.write(fd, b"osc")
    finally:
        os.close(fd)
        os.unlink(probe)


def check_writable(directory: pathlib.Path) -> None:
    """Le dossier de destination accepte-t-il un fichier ? Verifie AVANT la transformation (MACRO-04)."""
    try:
        directory = pathlib.Path(directory)
        list(directory.iterdir())
        _probe(directory)
    except OSError as exc:
        raise Refusal("DEST_NOT_WRITABLE", explain("DEST_NOT_WRITABLE")) from exc


def check_reports(root: pathlib.Path | None) -> pathlib.Path:
    """Le dossier des rapports doit etre inscriptible : sans rapport, une conversion n'est pas livrable."""
    root = pathlib.Path(root or report.REPORTS_ROOT)
    try:
        root.mkdir(parents=True, exist_ok=True)
        _probe(root)
    except OSError as exc:
        raise Refusal("REPORTS_UNWRITABLE", explain("REPORTS_UNWRITABLE")) from exc
    return root


def output_name(profile) -> str:
    """Nom de la sortie qu'une decision du registre appliquera."""
    return profile.variant or base_output_name(profile)


@dataclasses.dataclass
class RunResult:
    ok: bool
    outcome: str
    code: str
    message: str
    explanation: str
    output_path: pathlib.Path | None
    output_state: str
    output_sha256: str | None
    verified: bool
    checks: list
    trace: list
    report_path: pathlib.Path | None
    cleaned: list
    detail: str = ""            # rc.5 : type, message et derniere ligne de pile d'une erreur imprevue, sans chemin


def _sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while c := f.read(1 << 20):
            h.update(c)
    return h.hexdigest()


_OWN_TEMP = re.compile(r"^\.(?P<name>.+)\.[0-9a-f]{32}\.(tmp|retract)$")


def _temp_files(directory: pathlib.Path, target_name: str) -> set:
    """Temporaires du pipeline pour CETTE cible (meme motif que pipeline.publish et _retract)."""
    out = set()
    for p in directory.iterdir():
        m = _OWN_TEMP.match(p.name)
        if m and m.group("name") == target_name and p.is_file():
            out.add(p.name)
    return out


def _remove_new_temp_files(directory: pathlib.Path, target_name: str, before: set) -> list:
    """Retire les temporaires apparus pour cette cible pendant la conversion ; ne leve jamais."""
    removed = []
    try:
        leftovers = sorted(_temp_files(directory, target_name) - before)
    except OSError:
        return removed
    for leftover in leftovers:
        try:
            (directory / leftover).unlink(missing_ok=True)
            removed.append(leftover)
        except OSError:
            pass
    return removed


def _bind(job: pipeline.Conversion, inspection: Inspection, choice: OutputChoice) -> None:
    """La conversion doit porter sur la ROM analysee et produire la sortie choisie (MACRO-04).

    Appele au controle `profile` du pipeline : la ROM est relue et la decision prise, rien n'est transforme.
    Un echec est enregistre comme controle en echec, puis refuse ; rien n'est enregistre en cas de succes
    (la suite des controles reste celle du pipeline seul)."""
    if job.identity is None or job.identity.sha256 != inspection.sha256:
        job.checks.append({"check": "inspection_binding", "ok": False, "detail": "rom"})
        raise Refusal("INPUT_CHANGED_SINCE_INSPECTION", explain("INPUT_CHANGED_SINCE_INSPECTION"))
    profile = job.decision.profile
    decided = output_name(profile)
    if profile.id != inspection.profile_id or decided != choice.name:
        job.checks.append({"check": "inspection_binding", "ok": False, "detail": display_text(decided)})
        raise Refusal("OUTPUT_CHANGED_SINCE_INSPECTION", explain("OUTPUT_CHANGED_SINCE_INSPECTION"))


def _generic_fail(job: pipeline.Conversion, check: str, detail: str = "", code: str = "VERIFY_FAILED"):
    job.failed(check, detail)
    return EngineFailure(code, explain(code))


def _convert_generic(job: pipeline.Conversion, inspection: Inspection, name: str, target: pathlib.Path) -> None:
    """Voie generique (ROM sans profil exact) : memes 16 controles, dans le meme ordre.

    Sans empreinte de reference, `output_sha256` exige qu'une SECONDE conversion des memes octets donne un
    resultat identique, et `output_size` que la sortie tienne dans une cartouche DS (512 Mio).
    """
    import importlib.metadata

    from . import vendor
    job.passed("output_path", target.name)
    data = read_rom(inspection.path)
    job.identity = describe(data)
    if job.identity.sha256 != inspection.sha256:
        job.failed("profile", "ROM modifiee depuis l'analyse")
        raise Refusal("INPUT_CHANGED_SINCE_INSPECTION", explain("INPUT_CHANGED_SINCE_INSPECTION"))
    job.passed("profile", f"voie generique : {name}")
    if name not in [p.name for p in route.plans_for(data)]:
        job.failed("adapter_game", name)
        raise Refusal("OUTPUT_NOT_OFFERED", explain("OUTPUT_NOT_OFFERED"))
    job.passed("adapter_game", name)
    try:
        job.versions = {"ndspy": importlib.metadata.version("ndspy")}
    except importlib.metadata.PackageNotFoundError as exc:
        raise _generic_fail(job, "preflight", "ndspy absent", "ENGINE_VERSION_MISMATCH") from exc
    if name == route.GENERIC_HGSS:
        vendor.verify()
    job.passed("preflight", ", ".join(f"{k} {v}" for k, v in job.versions.items()))
    job.notify("transform", "en_cours", "")
    try:
        out = route.convert(data, name)
    except route.swap.Unsupported as exc:
        job.failed("transform", exc.code)
        raise Refusal("OUTPUT_NOT_OFFERED", explain("OUTPUT_NOT_OFFERED")) from exc
    job.passed("transform", f"{len(out)} octets")
    job.trace.append({"stage": name, "sha256": route.sha256(out), "size": len(out)})
    if not route.layer_present(out, name):
        raise _generic_fail(job, "stage_trace", "couche absente de la sortie")
    job.passed("stage_trace", "couche relue dans la sortie")
    job.passed("no_degradation")
    if out == data:
        raise _generic_fail(job, "output_differs_from_input")
    job.passed("output_differs_from_input")
    if not route.header_crc_ok(out):
        raise _generic_fail(job, "output_header", "CRC d'en-tete")
    job.passed("output_header")
    if out[12:16] != data[12:16]:
        raise _generic_fail(job, "output_game_code")
    job.passed("output_game_code", out[12:16].decode("ascii", "replace"))
    if len(out) > route.MAX_CAPACITY:
        raise _generic_fail(job, "output_size", str(len(out)))
    job.passed("output_size", f"{len(out)} octets (<= 512 Mio)")
    digest = route.sha256(out)
    if route.sha256(route.convert(data, name)) != digest:
        raise _generic_fail(job, "output_sha256", "seconde conversion differente")
    job.passed("output_sha256", f"{digest} (seconde conversion identique)")

    def staged(temp: pathlib.Path) -> None:
        if _sha256(temp) != digest:
            raise _generic_fail(job, "output_staged")
        job.passed("output_staged")
        if _sha256(inspection.path) != inspection.sha256:
            raise _generic_fail(job, "input_unchanged_before_publication")
        job.passed("input_unchanged_before_publication")
    job.published = pipeline.publish(out, target, staged)
    job.output_state = pipeline.OUTPUT_PUBLISHED
    job.output_identity = describe(target.read_bytes())
    if job.output_identity.sha256 != digest:
        raise _generic_fail(job, "output_on_disk")
    job.passed("output_on_disk")
    if _sha256(inspection.path) != inspection.sha256:
        raise _generic_fail(job, "input_unchanged")
    job.passed("input_unchanged")


def run(inspection: Inspection, output: str, directory: pathlib.Path, name: str, *,
        experimental_confirmed: bool = False, listener: Callable | None = None,
        cancel: threading.Event | None = None, registry: Registry | None = None,
        reports_root: pathlib.Path | None = None) -> RunResult:
    """Convertit, si et seulement si tout est verifie. Rend toujours un resultat lisible, sans jamais lever."""
    choice = inspection.output(output) if inspection.supported else None
    job = pipeline.Conversion(input_path=inspection.path, output_path=pathlib.Path(directory) / str(name))
    error, cleaned, target = None, [], None
    try:
        if choice is None:
            raise Refusal("OUTPUT_NOT_OFFERED" if inspection.supported else inspection.code,
                          explain("OUTPUT_NOT_OFFERED" if inspection.supported else inspection.code))
        if choice.experimental and not experimental_confirmed:
            raise Refusal("EXPERIMENTAL_NOT_CONFIRMED", explain("EXPERIMENTAL_NOT_CONFIRMED"))
        target = check_destination(directory, name, inspection.path)
        job.output_path = target
        check_writable(target.parent)
        check_reports(reports_root)
        registry = _registry(registry)
        try:
            before = _temp_files(target.parent, target.name)
        except OSError as exc:
            raise Refusal("DEST_NOT_WRITABLE", explain("DEST_NOT_WRITABLE")) from exc

        def listen(check, state, detail):
            if check == "profile" and state == "ok" and inspection.profile_id is not None:
                _bind(job, inspection, choice)
            if listener is not None:
                listener(check, state, detail)
            if cancel is not None and cancel.is_set():
                raise Interrupted()
        job.listener = listen
        variant = None if choice.default else choice.name
        try:
            if inspection.profile_id is None and choice.name in route.NAMES:
                _convert_generic(job, inspection, choice.name, target)
            else:
                pipeline.convert(job, registry, output_root=target.parent,
                                 allow_experimental=choice.experimental and experimental_confirmed,
                                 variant=variant)
        finally:
            cleaned.extend(_remove_new_temp_files(target.parent, target.name, before))
    except (Refusal, EngineFailure) as exc:
        error = exc
    except KeyboardInterrupt:               # rc.5 : Annuler (Interrupted) sur la voie generique aussi
        pipeline.withdraw(job)
        error = EngineFailure("INTERRUPTED", explain("INTERRUPTED"))
    except (Exception, SystemExit) as exc:  # jamais attendu : rien de publie ne survit a une erreur
        pipeline.withdraw(job)
        # rc.5 : le type, le message et la derniere ligne de pile restent (sans chemin) pour aider a distance
        detail = describe_exception(exc)
        error = EngineFailure("UNEXPECTED_ERROR", f"{explain('UNEXPECTED_ERROR')} ({detail})", detail=detail)
    verified, digest = False, None
    if error is None:
        try:
            digest = _sha256(job.output_path)
        except OSError:
            digest = None
        expected = (job.decision.profile.output_sha256 if job.decision is not None and job.decision.profile
                    else None) or job.output_identity.sha256
        verified = digest is not None and digest == expected == job.output_identity.sha256
        if not verified:
            pipeline.withdraw(job)
            error = EngineFailure("VERIFY_FAILED", explain("VERIFY_FAILED"))
    try:
        document = report.from_error(job, error) if error else report.build(job, report.CONVERTED)
        path = report.write(document, root=reports_root)
    except Exception:
        if error is None:
            pipeline.withdraw(job)
            error = EngineFailure("REPORT_FAILED", explain("REPORT_FAILED"))
        path = None
    ok = error is None
    outcome = report.CONVERTED if ok else (report.REFUSED if isinstance(error, Refusal) else report.FAILED)
    code = "CONVERTED" if ok else error.code
    return RunResult(ok, outcome, code, "Conversion terminee." if ok else error.message,
                     "Sortie publiee et verifiee." if ok else explain(code),
                     job.output_path if job.output_state == pipeline.OUTPUT_PUBLISHED else None,
                     job.output_state, digest if ok else None, verified and ok, list(job.checks),
                     list(job.trace), path, cleaned,
                     "" if ok else str(getattr(error, "details", {}).get("detail", "")))
