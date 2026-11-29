# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Interface en ligne de commande.

    python -m osc identify <rom>
    python -m osc check <rom> [--variant nom [--experimental]]
    python -m osc convert <rom> [-o out/nom.nds] [--variant nom [--experimental]]
    python -m osc profiles
    python -m osc adapters

Sans --variant, la variante par defaut du profil s'applique. La sortie historique se
demande par son nom, et une variante experimentale exige en plus --experimental.

Codes de sortie : 0 reussite, 2 refus, 3 echec du moteur.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

from . import pipeline, report
from .errors import EngineFailure, Refusal, RegistryError
from .identify import identify
from . import adapters
from .registry import EXPERIMENTAL, Registry, base_output_name

EXIT_OK, EXIT_REFUSED, EXIT_FAILED = 0, 2, 3


def _show_identity(identity) -> None:
    print(f"Titre      : {identity.title}")
    print(f"Code       : {identity.game_code} ({identity.region}, {identity.language})")
    print(f"Revision   : {identity.rom_version}")
    print(f"Taille     : {identity.size} octets, utile {identity.used_size}")
    print(f"SHA-1      : {identity.sha1}")
    print(f"SHA-256    : {identity.sha256}")
    print(f"En-tete    : CRC {'valide' if identity.header_crc_ok else 'INVALIDE'}, "
          f"logo {'valide' if identity.logo_crc_ok else 'INVALIDE'}")
    if identity.patch_marker:
        print(f"Marqueur   : {identity.patch_marker} v{identity.payload_version}")
    for problem in identity.problems:
        print(f"Probleme   : {problem}")


EXPERIMENTAL_HINT = ("Sortie EXPERIMENTALE, non prise en charge officiellement : ajoutez --experimental pour la "
                     "demander explicitement.")


def cmd_identify(args) -> int:
    _show_identity(identify(args.rom))
    return EXIT_OK


def cmd_check(args) -> int:
    identity, decision = pipeline.inspect_rom(args.rom, Registry.load(), args.experimental,
                                              args.variant)
    _show_identity(identity)
    print(f"Statut     : {decision.status}")
    print(f"Decision   : {decision.code}")
    print(f"Motif      : {decision.reason}")
    if decision.code == "EXPERIMENTAL_NOT_ALLOWED":
        print(EXPERIMENTAL_HINT)
    return EXIT_OK if decision.convertible else EXIT_REFUSED


def cmd_profiles(_args) -> int:
    registry = Registry.load()
    for profile in registry.profiles:
        print(f"{profile.status:<20} {profile.id:<24} {profile.game}")
        if profile.default_variant:
            print(f"{'':<20} {profile.default_variant:<24} par defaut")
        print(f"{profile.status:<20} {base_output_name(profile):<24} sortie historique, sur demande")
    for variant in registry.variants:
        role = ("recommandee" if variant.status != EXPERIMENTAL
                else "experimentale, avec --experimental")
        print(f"{variant.status:<20} {variant.id:<24} variante {role} de {variant.profile}")
    for family in registry.families:
        print(f"{family.status:<20} {family.prefix + 'x':<24} {family.name} "
              f"[{family.engine}, {family.basis}]")
    return EXIT_OK


def cmd_adapters(args) -> int:
    """Adaptateurs declares et leurs capacites. Aucun adaptateur synthetique : ce sont des fixtures. Les
    adaptateurs experimentaux (SoulSilver) ne sont listes qu'avec --experimental."""
    for spec in adapters.specs(include_experimental=getattr(args, "experimental", False)):
        state = "experimental" if spec.experimental else "livre"
        print(f"{spec.name:<20} v{spec.version:<6} codes {', '.join(sorted(spec.game_codes))} ({state})")
        print(f"{'':<20} etapes   : {' > '.join(spec.stages)}")
        print(f"{'':<20} variante : {', '.join(sorted(spec.variant_keys))}")
        print(f"{'':<20} ecran    : {spec.display.shown} ; {spec.display.manual}")
        print(f"{'':<20} stylet   : {spec.inputs.touch}")
        for region in spec.regions:
            print(f"{'':<20} zone     : {region.name}, {region.size} octets ({region.owner})")
    return EXIT_OK


def _reason(error: Exception) -> str:
    """Le texte brut d'une exception inattendue peut citer un chemin : pas ici."""
    if isinstance(error, RegistryError):
        return str(error)
    if isinstance(error, OSError) and error.strerror:
        return error.strerror
    return type(error).__name__


def _attempt(job, experimental, variant=None) -> Refusal | EngineFailure | None:
    try:
        pipeline.convert(job, Registry.load(), allow_experimental=experimental, variant=variant)
    except (Refusal, EngineFailure) as error:
        return error
    except (RegistryError, OSError) as error:      # Registry.load seulement
        return EngineFailure("REGISTRY_INVALID", f"Registre invalide : {_reason(error)}")
    return None


def _exit_code(error) -> int:
    if error is None:
        return EXIT_OK
    return EXIT_REFUSED if isinstance(error, Refusal) else EXIT_FAILED


def _report_lost(job, error, cause: Exception) -> int:
    """Sans rapport, une conversion reussie n'est pas livrable : elle est annulee."""
    if error is None:
        pipeline.withdraw(job)
        error = EngineFailure("REPORT_FAILED", "Le rapport n'a pas pu etre ecrit : "
                              "la conversion est annulee.")
    outcome = report.REFUSED if isinstance(error, Refusal) else report.FAILED
    print(f"OSC : {outcome} ({error.code})\n{error.message}")
    if job.output_state != pipeline.OUTPUT_NONE:
        print(f"Sortie  : {job.output_path.name} [{job.output_state}]")
    print(f"Rapport : NON ECRIT ({_reason(cause)})", file=sys.stderr)
    return _exit_code(error)


def cmd_convert(args) -> int:
    output = args.output or pipeline.OUTPUT_ROOT / f"{args.rom.stem}-osc.nds"
    job = pipeline.Conversion(input_path=args.rom, output_path=output)
    error = _attempt(job, args.experimental, args.variant)
    try:
        document = (report.from_error(job, error) if error
                    else report.build(job, report.CONVERTED))
        path = report.write(document)
    except Exception as cause:
        return _report_lost(job, error, cause)
    print(report.render_text(document), end="")
    if error is not None and error.code == "EXPERIMENTAL_NOT_ALLOWED":
        print(EXPERIMENTAL_HINT)
    print(f"\nRapport : {path}")
    return _exit_code(error)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="osc", description="1Screen Convert (OSC) : convertisseur mono-ecran de jeux DS")
    commands = parser.add_subparsers(dest="command", required=True)

    sub = commands.add_parser("identify", help="decrire une ROM")
    sub.add_argument("rom", type=pathlib.Path)
    sub.set_defaults(run=cmd_identify)

    sub = commands.add_parser("check", help="dire si une ROM peut etre convertie")
    sub.add_argument("rom", type=pathlib.Path)
    sub.add_argument("--experimental", action="store_true")
    sub.add_argument("--variant")
    sub.set_defaults(run=cmd_check)

    sub = commands.add_parser("convert", help="produire une ROM mono-ecran distincte")
    sub.add_argument("rom", type=pathlib.Path)
    sub.add_argument("-o", "--output", type=pathlib.Path)
    sub.add_argument("--experimental", action="store_true")
    sub.add_argument("--variant")
    sub.set_defaults(run=cmd_convert)

    sub = commands.add_parser("profiles", help="lister les profils et familles")
    sub.set_defaults(run=cmd_profiles)

    sub = commands.add_parser("adapters", help="lister les adaptateurs et leurs capacites")
    sub.add_argument("--experimental", action="store_true", help="lister aussi les adaptateurs experimentaux")
    sub.set_defaults(run=cmd_adapters)
    return parser


def _tolerate_any_console() -> None:
    # Un nom de fichier hors de la page de code ne doit pas faire echouer l'affichage
    # d'une conversion reussie.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    _tolerate_any_console()
    try:
        return args.run(args)
    except Refusal as error:
        print(f"Refus ({error.code}) : {error.message}", file=sys.stderr)
        return EXIT_REFUSED
    except RegistryError as error:
        print(f"Registre invalide : {error}", file=sys.stderr)
        return EXIT_FAILED
    except OSError as error:
        print(f"Erreur systeme : {_reason(error)}", file=sys.stderr)
        return EXIT_FAILED
    except Exception as error:
        print(f"Erreur inattendue : {_reason(error)}", file=sys.stderr)
        return EXIT_FAILED
