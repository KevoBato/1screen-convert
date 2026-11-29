# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Module F : un rapport pour chaque tentative, y compris les refus.

Aucun octet de ROM n'y figure : seulement des empreintes, des versions et le
journal du patcher. Aucun chemin absolu non plus : le nom du fichier suffit,
l'empreinte identifie la ROM. Les rapports existants ne sont jamais reecrits, et
un rapport n'existe que complet : JSON et texte, ou ni l'un ni l'autre.
"""

from __future__ import annotations

import datetime
import json
import pathlib

from . import __version__, provenance
from .errors import EngineFailure, Refusal
from .pipeline import ENGINE_ROOT, OUTPUT_NONE, Conversion

REPORTS_ROOT = ENGINE_ROOT / "reports"

CONVERTED, REFUSED, FAILED = "CONVERTED", "REFUSED", "FAILED"

# Un rapport ne parle que de la sortie choisie. Rien n'y affirme une validation de la DoD
# ni du produit : esthetique, qualification technique et produit restent distincts.
PRODUCT_NOTICE = "Validation globale du produit : NO."


GENERIC_NAMES = ("1screenhgss-generic", "lr-swap")      # osc.universal.route.NAMES


def ui_notice(profile) -> str:
    if profile is None:
        return f"Aucune interface produite. {PRODUCT_NOTICE}"
    ui = profile.ui
    return (f"Interface {ui.get('layer', 'inconnue')} : esthetique "
            f"{ui.get('aesthetic_validation', 'NOT_VALIDATED')}, qualification technique "
            f"{ui.get('technical_qualification', 'NOT_QUALIFIED')}. {PRODUCT_NOTICE}")


def _public(path: pathlib.Path) -> str:
    """Le chemin depuis le moteur, ou le seul nom s'il est ailleurs."""
    if path.is_relative_to(ENGINE_ROOT):
        return path.relative_to(ENGINE_ROOT).as_posix()
    return path.name


def build(job: Conversion, outcome: str, error=None) -> dict:
    decision = job.decision
    profile = decision.profile if decision else None
    report = {
        "engine": f"OSC {__version__}",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "outcome": outcome,
        "code": error.code if error else "CONVERTED",
        "message": error.message if error else "Conversion terminee.",
        "details": getattr(error, "details", {}),
        "input": {"name": job.input_path.name,
                  "identity": job.identity.as_dict() if job.identity else None},
        "compatibility": {
            "status": decision.status if decision else "UNKNOWN",
            "decision": decision.code if decision else None,
            "reason": decision.reason if decision else None,
            "family": decision.family.name if decision and decision.family else None,
        },
        "profile": None,
        "provenance": provenance.collect(job.versions, profile),
        "versions": job.versions,
        "checks": job.checks,
        "trace": list(job.trace),
        "degradations": list(job.degradations),
        "patch_log": list(job.log),
        "output": None,
        "ui_notice": ui_notice(profile),
        "generic_output": None,
    }
    generic = next((s["stage"] for s in job.trace if isinstance(s, dict) and s.get("stage") in GENERIC_NAMES), None)
    if profile is None and generic is not None:
        report["generic_output"] = generic
        report["ui_notice"] = (f"Sortie generique {generic} : EXPERIMENTALE, sans empreinte de reference "
                               f"(seconde conversion identique). {PRODUCT_NOTICE}")
    if profile:
        report["profile"] = {
            "id": profile.id, "game": profile.game, "adapter": profile.adapter,
            "transform": profile.transform, "ui": profile.ui,
            "demonstrated": list(profile.demonstrated),
            "limitations": list(profile.limitations),
            "validations": list(profile.validations),
        }
        if profile.variant:
            report["profile"]["variant"] = profile.variant
    if job.output_state != OUTPUT_NONE:
        report["output"] = {"path": _public(job.output_path), "state": job.output_state,
                            "identity": job.output_identity.as_dict()
                            if outcome == CONVERTED else None}
    return report


def render_text(report: dict) -> str:
    lines = [f"OSC : {report['outcome']} ({report['code']})", report["message"], ""]
    identity = report["input"]["identity"]
    if identity:
        lines += [f"ROM     : {identity['title']} [{identity['game_code']}], "
                  f"{identity['region']}, {identity['size']} octets",
                  f"SHA-1   : {identity['sha1']}", f"SHA-256 : {identity['sha256']}"]
    compat = report["compatibility"]
    lines.append(f"Statut  : {compat['status']}")
    if report["profile"] and report["profile"].get("variant"):
        lines.append(f"Choix   : {report['profile']['variant']}")
    if report.get("generic_output"):
        lines.append(f"Choix   : {report['generic_output']} (voie generique, EXPERIMENTALE)")
    if compat["reason"]:
        lines.append(f"Motif   : {compat['reason']}")
    if report["versions"]:
        lines.append("Moteurs : " + ", ".join(f"{k} {v}" for k, v
                                              in report["versions"].items()))
    origin = report["provenance"]
    lines.append(f"Origine : OSC {origin['osc_version']}, commit {origin['git_commit']} "
                 f"({origin['git_state']}), Python {origin['python_version']}")
    if report["output"]:
        out = report["output"]
        lines.append(f"Sortie  : {out['path']} [{out['state']}]")
        if out["identity"]:
            lines.append(f"SHA-256 : {out['identity']['sha256']}")
    profile = report["profile"]
    if profile:
        lines += ["", "Validations de cette sortie :"]
        lines += [f"  {v['id']} : {v['result']}, {v['environment']}"
                  for v in profile["validations"]]
        lines += ["", "Limites :"] + [f"  - {item}" for item in profile["limitations"]]
    failed = [c for c in report["checks"] if not c["ok"]]
    if failed:
        lines += ["", "Controles en echec :"]
        lines += [f"  - {c['check']} {c['detail']}".rstrip() for c in failed]
    lines += ["", report["ui_notice"]]
    return "\n".join(lines) + "\n"


def write(report: dict, root: pathlib.Path | None = None) -> pathlib.Path:
    """Ecrit le JSON et le texte, chacun en creation exclusive."""
    root = root or REPORTS_ROOT
    # Tout est prepare avant de creer quoi que ce soit.
    body = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    text = render_text(report)
    root.mkdir(parents=True, exist_ok=True)
    stamp = report["created_utc"][:19].replace(":", "").replace("-", "")
    subject = report["profile"]["id"] if report["profile"] else "sans-profil"
    stem = f"{stamp}-{report['outcome'].lower()}-{subject}"
    for attempt in range(1, 1000):
        name = stem if attempt == 1 else f"{stem}-{attempt}"
        path = root / f"{name}.json"
        created = []
        try:
            for target, content in ((path, body), (root / f"{name}.txt", text)):
                with target.open("x", encoding="utf-8") as handle:
                    created.append(target)
                    handle.write(content)
        except BaseException as exc:
            for item in created:
                item.unlink(missing_ok=True)
            if isinstance(exc, FileExistsError):
                continue
            raise
        return path
    raise EngineFailure("REPORT_FAILED", "Trop de rapports portent le meme horodatage.")


def from_error(job: Conversion, error: Exception) -> dict:
    return build(job, REFUSED if isinstance(error, Refusal) else FAILED, error)
