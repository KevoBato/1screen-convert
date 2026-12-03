# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Modules C et E : verifier, transformer, reverifier, publier sans ecraser.

La ROM d'entree n'est jamais ouverte en ecriture. La sortie n'apparait sous son
nom final qu'une fois toutes les verifications passees. Si un controle echoue
apres la publication, cette sortie est retiree, et elle seule.

Le pipeline ne connait aucun jeu. Pour un adaptateur DECLARE (`adapters.spec`), il verifie en plus,
avant toute transformation, que l'adaptateur sert le code de jeu lu dans la ROM et la nature du profil,
et apres, que la trace des etapes rendue est celle de CET adaptateur (ordre, etapes obligatoires,
derniere empreinte = octets rendus). Toute trace incoherente annule la conversion avant publication.
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import uuid
from dataclasses import dataclass, field
from typing import Callable

from . import adapters
from .adapters.spec import check_trace
from .errors import EngineFailure, Refusal, describe_exception
from .identify import RomIdentity, describe, read_rom
from .registry import Decision, Registry

ENGINE_ROOT = pathlib.Path(__file__).resolve().parent.parent
OUTPUT_ROOT = ENGINE_ROOT / "out"

# Ce que devient la sortie. Un rapport ne dit jamais moins que cela.
OUTPUT_NONE = "NONE"                     # rien n'a ete publie
OUTPUT_PUBLISHED = "PUBLISHED"
OUTPUT_REMOVED = "REMOVED"               # retiree apres un echec tardif
OUTPUT_GONE = "ALREADY_GONE"             # disparue avant le retrait
OUTPUT_FOREIGN = "RETAINED_NOT_OURS"     # le fichier n'est plus le notre : intact
OUTPUT_STUCK = "RETRACT_FAILED"          # le retrait a echoue : a examiner


@dataclass
class Conversion:
    """Etat accumule : le rapport peut toujours dire jusqu'ou le travail est alle."""
    input_path: pathlib.Path
    output_path: pathlib.Path | None = None
    identity: RomIdentity | None = None
    decision: Decision | None = None
    versions: dict = field(default_factory=dict)
    log: tuple[str, ...] = ()
    degradations: tuple[str, ...] = ()
    output_identity: RomIdentity | None = None
    checks: list = field(default_factory=list)
    output_state: str = OUTPUT_NONE
    published: tuple | None = None
    trace: list = field(default_factory=list)
    # Ecouteur facultatif (interface, orchestration) : il recoit chaque controle REEL au moment ou il
    # est enregistre, et l'entree dans la transformation. Il ne change rien au deroulement ; s'il leve
    # une exception, la conversion echoue comme pour toute autre exception, avec retrait.
    listener: Callable | None = field(default=None, repr=False, compare=False)

    def passed(self, name: str, detail: str = "") -> None:
        self.checks.append({"check": name, "ok": True, "detail": detail})
        self.notify(name, "ok", detail)

    def failed(self, name: str, detail: str = "") -> None:
        self.checks.append({"check": name, "ok": False, "detail": detail})
        self.notify(name, "echec", detail)

    def notify(self, name: str, state: str, detail: str = "") -> None:
        if self.listener is not None:
            self.listener(name, state, detail)


def _sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _stamp(path: pathlib.Path) -> tuple:
    """Identite d'un fichier sur le disque : un renommage la conserve."""
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def check_output_path(output: pathlib.Path, input_path: pathlib.Path,
                      output_root: pathlib.Path) -> pathlib.Path:
    """Refuse tout chemin de sortie risque, avant de lire la ROM."""
    resolved = output.resolve()
    root = output_root.resolve()
    if resolved == input_path.resolve():
        raise Refusal("OUTPUT_IS_INPUT", "La sortie designe la ROM d'entree.")
    if not resolved.is_relative_to(root) or resolved == root:
        raise Refusal("OUTPUT_OUTSIDE_ROOT",
                      f"La sortie doit se trouver dans le dossier {root.name}.")
    if resolved.suffix.lower() != ".nds":
        raise Refusal("OUTPUT_BAD_NAME", "La sortie doit porter l'extension .nds.")
    if resolved.exists():
        raise Refusal("OUTPUT_EXISTS",
                      f"Ce fichier existe deja et ne sera pas ecrase : {resolved.name}")
    for parent in resolved.parents:
        if parent == root:
            break
        if parent.exists() and not parent.is_dir():
            raise Refusal("OUTPUT_BAD_PATH",
                          f"{parent.name} est un fichier, pas un dossier.")
    return resolved


def publish(data: bytes, target: pathlib.Path,
            check: Callable[[pathlib.Path], None]) -> tuple:
    """Ecrit dans un fichier temporaire, puis publie sans jamais ecraser.

    `check` recoit le temporaire et peut encore tout annuler : tant qu'il n'a pas
    rendu la main, le nom final n'existe pas. Rend l'identite du fichier publie.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        check(temp)
        stamp = _stamp(temp)
        if os.name == "nt":
            os.rename(temp, target)        # refuse une cible existante sous Windows
        else:
            os.link(temp, target)          # idem ailleurs, contrairement a rename
    except FileExistsError as exc:
        raise Refusal("OUTPUT_EXISTS",
                      f"Ce fichier est apparu pendant la conversion : {target.name}") from exc
    finally:
        temp.unlink(missing_ok=True)
    return stamp


def _retract(target: pathlib.Path, owned: tuple) -> str:
    """Retire la sortie publiee par cette conversion, et aucun autre fichier."""
    try:
        if _stamp(target) != owned:
            return OUTPUT_FOREIGN
        aside = target.with_name(f".{target.name}.{uuid.uuid4().hex}.retract")
        os.rename(target, aside)
    except FileNotFoundError:
        return OUTPUT_GONE
    except OSError:
        return OUTPUT_STUCK
    # Un autre processus a pu prendre le nom entre le controle et le renommage.
    # Mis de cote sous un nom unique, le fichier se verifie sans course possible.
    try:
        if _stamp(aside) != owned:
            os.rename(aside, target)
            return OUTPUT_FOREIGN
        aside.unlink()
    except OSError:
        return OUTPUT_STUCK
    return OUTPUT_REMOVED


def withdraw(job: Conversion) -> None:
    """Annule une publication : un echec declare ne laisse pas de ROM finale."""
    if job.output_state == OUTPUT_PUBLISHED:
        job.output_state = _retract(job.output_path, job.published)


def inspect_rom(path: pathlib.Path, registry: Registry, allow_experimental=False,
                variant: str | None = None) -> tuple[RomIdentity, Decision]:
    identity = describe(read_rom(path))
    return identity, registry.decide(identity, allow_experimental, variant)


def _verify_output(job: Conversion, profile, data: bytes, original: bytes) -> None:
    if data == original:
        job.failed("output_differs_from_input")
        raise EngineFailure("OUTPUT_UNCHANGED", "La sortie est identique a l'entree.")
    job.passed("output_differs_from_input")

    job.output_identity = describe(data)
    if job.output_identity.problems:
        detail = ", ".join(job.output_identity.problems)
        job.failed("output_header", detail)
        raise EngineFailure("OUTPUT_INVALID", f"Sortie invalide : {detail}.")
    job.passed("output_header")

    if job.output_identity.game_code != profile.game_code:
        job.failed("output_game_code", job.output_identity.game_code)
        raise EngineFailure("OUTPUT_INVALID", "Le code de jeu a change.")
    job.passed("output_game_code", profile.game_code)

    if profile.output_size is not None:
        if len(data) != profile.output_size:
            job.failed("output_size", str(len(data)))
            raise EngineFailure("OUTPUT_MISMATCH",
                                f"Taille de sortie {len(data)}, attendue "
                                f"{profile.output_size}.")
        job.passed("output_size", str(len(data)))
    if profile.output_sha256 is not None:
        if job.output_identity.sha256 != profile.output_sha256:
            job.failed("output_sha256", job.output_identity.sha256)
            raise EngineFailure("OUTPUT_MISMATCH",
                                "L'empreinte de sortie differe de la reference. "
                                "Rien n'a ete publie.",
                                expected=profile.output_sha256,
                                actual=job.output_identity.sha256)
        job.passed("output_sha256", profile.output_sha256)


def _check_on_disk(job: Conversion, path: pathlib.Path, check: str) -> None:
    if _sha256(path) != job.output_identity.sha256:
        job.failed(check)
        raise EngineFailure("OUTPUT_WRITE_MISMATCH",
                            "Le fichier ecrit differe des octets verifies.")
    job.passed(check, job.output_identity.sha256)


def _check_input(job: Conversion, check: str) -> None:
    if _sha256(job.input_path) != job.identity.sha256:
        job.failed(check)
        raise EngineFailure("INPUT_CHANGED", "La ROM d'entree a change pendant le travail.")
    job.passed(check, job.identity.sha256)


def _before_publication(job: Conversion, temp: pathlib.Path) -> None:
    """Derniers controles sur le temporaire : un echec ici ne publie rien."""
    _check_on_disk(job, temp, "output_staged")
    # Une sortie deja validee ne doit pas apparaitre si l'entree a bouge entre-temps.
    _check_input(job, "input_unchanged_before_publication")


def _convert(job: Conversion, registry: Registry, output_root, allow_experimental,
             variant) -> None:
    job.output_path = check_output_path(job.output_path, job.input_path,
                                        output_root or OUTPUT_ROOT)
    job.passed("output_path", job.output_path.name)

    original = read_rom(job.input_path)
    job.identity = describe(original)
    job.decision = registry.decide(job.identity, allow_experimental, variant)
    if not job.decision.convertible:
        job.failed("profile", job.decision.code)
        raise Refusal(job.decision.code, job.decision.reason)
    profile = job.decision.profile
    job.passed("profile", profile.id)

    adapter = adapters.get_adapter(profile.adapter)
    if adapter is None:
        raise Refusal("ADAPTER_UNKNOWN", f"Adaptateur inconnu : {profile.adapter}.")
    spec = adapters.spec_for(profile.adapter)
    if spec is not None:
        if not spec.accepts(job.identity.game_code):
            job.failed("adapter_game", job.identity.game_code)
            raise Refusal("ADAPTER_GAME_MISMATCH",
                          f"L'adaptateur {spec.name} ne sert pas le code {job.identity.game_code}.")
        if spec.synthetic != profile.synthetic:
            job.failed("adapter_nature", spec.name)
            raise Refusal("ADAPTER_NATURE_MISMATCH",
                          f"Profil et adaptateur {spec.name} de natures differentes.")
        # Derniere barriere (G1) : un adaptateur EXPERIMENTAL n'est jamais utilise sans demande explicite, quel
        # que soit le statut que la decision porte.
        if spec.experimental and not allow_experimental:
            job.failed("adapter_experimental", spec.name)
            raise Refusal("EXPERIMENTAL_NOT_ALLOWED",
                          f"L'adaptateur {spec.name} est experimental : il faut le demander explicitement.")
        job.passed("adapter_game", f"{spec.name} {job.identity.game_code}")
    job.versions = adapter.preflight(profile.transform)
    job.passed("preflight", profile.adapter)

    job.notify("transform", "en_cours", profile.adapter)
    result = adapter.convert(original, profile.transform)
    job.log, job.degradations = result.log, result.degradations
    if spec is not None:
        final = hashlib.sha256(result.data).hexdigest()
        problems = check_trace(spec, tuple(result.stages), final)
        job.trace = [{"stage": t.stage, "sha256": t.sha256, "size": t.size} for t in result.stages]
        if problems:
            job.failed("stage_trace", "; ".join(problems))
            raise EngineFailure("STAGE_TRACE_INVALID",
                                "Trace des etapes incoherente : " + "; ".join(problems) + ".")
        job.passed("stage_trace", " > ".join(t.stage for t in result.stages))

    unexpected = [d for d in result.degradations
                  if d not in profile.transform.get("allowed_degradations", ())]
    if unexpected:
        job.failed("no_degradation", ", ".join(unexpected))
        raise EngineFailure("BUILD_DEGRADED",
                            "Build degrade refuse : " + ", ".join(unexpected) + ".")
    job.passed("no_degradation")

    _verify_output(job, profile, result.data, original)

    job.published = publish(result.data, job.output_path,
                            lambda temp: _before_publication(job, temp))
    job.output_state = OUTPUT_PUBLISHED
    _check_on_disk(job, job.output_path, "output_on_disk")
    _check_input(job, "input_unchanged")


def _as_failure(exc: BaseException) -> EngineFailure:
    """Le type et la cause systeme, jamais le texte brut : il peut citer un chemin."""
    kind = type(exc).__name__
    if isinstance(exc, KeyboardInterrupt):
        return EngineFailure("INTERRUPTED", "Conversion interrompue.")
    if isinstance(exc, OSError):
        return EngineFailure("IO_ERROR", f"Erreur d'entree-sortie : {exc.strerror or kind}.",
                             errno=exc.errno)
    detail = describe_exception(exc)
    return EngineFailure("UNEXPECTED_ERROR", f"Erreur inattendue : {detail}.", detail=detail)


def convert(job: Conversion, registry: Registry, output_root: pathlib.Path | None = None,
            allow_experimental=False, variant: str | None = None) -> None:
    """Remplit `job`. Tout echec leve Refusal ou EngineFailure, apres avoir retire
    ce que cette conversion aurait publie : `job.output_state` dit ce qu'il en est."""
    try:
        _convert(job, registry, output_root, allow_experimental, variant)
    except (Exception, KeyboardInterrupt) as exc:
        withdraw(job)
        if isinstance(exc, (Refusal, EngineFailure)):
            raise
        raise _as_failure(exc) from exc
