# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Module B : ce qui est demontre, et rien d'autre.

Une conversion exige un profil dont l'empreinte exacte correspond. Une famille
de jeux n'autorise jamais rien : elle sert seulement a expliquer un refus.

Le registre ne connait aucun jeu. Pour un profil dont l'adaptateur est DECLARE (`adapters.spec`),
il exige en plus : un code de jeu servi par cet adaptateur, ses cles de profil et elles seules, des
variantes qui ne changent que les cles permises par CET adaptateur, et la meme nature (synthetique ou
reelle). Un profil synthetique n'entre jamais dans le catalogue livre (`Registry.load` par defaut).
"""

from __future__ import annotations

import hashlib
import pathlib
import re
import tomllib
from dataclasses import dataclass, replace

from . import adapters
from .adapters.spec import SYNTHETIC_TITLE_PREFIX
from .errors import RegistryError
from .identify import RomIdentity

PROFILES_DIR = pathlib.Path(__file__).resolve().parent.parent / "profiles"
FAMILIES_FILE = "families.toml"
VARIANTS_DIR = "variants"
# Profils de jeux REELS livres en EXPERIMENTAL (SoulSilver, MACRO-07) : charges APRES les profils standard,
# toujours EXPERIMENTAL (refus de chargement sinon), donc jamais convertis sans demande explicite.
EXPERIMENTAL_DIR = "experimental"
SCHEMA = 1

SUPPORTED = "SUPPORTED"
PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
EXPERIMENTAL = "EXPERIMENTAL"
UNSUPPORTED = "UNSUPPORTED"
UNKNOWN = "UNKNOWN"

PROFILE_STATUSES = (SUPPORTED, PARTIALLY_SUPPORTED, EXPERIMENTAL)
FAMILY_STATUSES = (UNSUPPORTED, UNKNOWN)
# Une variante qualifiee n'est jamais SUPPORTED, et elle est forcement le defaut de son profil.
VARIANT_STATUSES = (PARTIALLY_SUPPORTED, EXPERIMENTAL)

# Nom reserve : la sortie propre du profil, sans variante, demandee explicitement. Chaque adaptateur
# declare le sien (`spec.base_output_name`) ; celui-ci, du premier adaptateur, vaut pour les adaptateurs
# non declares et reste le nom public de la sortie historique HeartGold.
HISTORICAL = "1screenhgss-historique"


def variant_keys() -> frozenset:
    """Cles qu'une variante peut changer : l'union de celles des adaptateurs declares."""
    keys = frozenset()
    for spec in adapters.specs(include_synthetic=True, include_experimental=True):
        keys |= spec.variant_keys
    return keys


def __getattr__(name):
    if name == "VARIANT_TRANSFORM_KEYS":          # nom historique, desormais calcule
        return set(variant_keys())
    raise AttributeError(name)


def base_output_name(profile) -> str:
    spec = adapters.spec_for(profile.adapter)
    return spec.base_output_name if spec else HISTORICAL

SHA1_RE = re.compile(r"[0-9a-f]{40}")
SHA256_RE = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Profile:
    id: str
    status: str
    family: str
    game: str
    game_code: str
    language: str
    size: int
    sha1: str
    sha256: str
    adapter: str
    transform: dict
    output_size: int | None
    output_sha256: str | None
    ui: dict
    demonstrated: tuple[str, ...]
    limitations: tuple[str, ...]
    validations: tuple[dict, ...]
    source_sha256: str | None = None
    variant: str | None = None
    default_variant: str | None = None
    synthetic: bool = False


@dataclass(frozen=True)
class Variant:
    """Une surcouche d'un profil : meme entree exacte, sortie distincte.

    Experimentale par defaut, et alors jamais active sans --experimental. Une seule
    variante par profil peut etre qualifiee : elle a ses propres validations et
    devient le defaut de son profil. Elle ne change que ce que VARIANT_TRANSFORM_KEYS
    permet, et elle repete l'empreinte de son entree.
    """
    id: str
    profile: str
    input_sha256: str
    transform: dict
    output_size: int
    output_sha256: str
    ui: dict
    limitations: tuple[str, ...]
    source_sha256: str | None = None
    status: str = EXPERIMENTAL
    demonstrated: tuple[str, ...] = ()
    validations: tuple[dict, ...] = ()


@dataclass(frozen=True)
class Family:
    prefix: str
    name: str
    engine: str
    status: str
    basis: str
    note: str


@dataclass(frozen=True)
class Decision:
    """Reponse du registre pour une identite donnee."""
    status: str
    code: str
    reason: str
    profile: Profile | None = None
    family: Family | None = None

    @property
    def convertible(self) -> bool:
        return self.profile is not None and self.code == "PROFILE_MATCH"


def _need(table: dict, key: str, kind, where: str):
    value = table.get(key)
    if not isinstance(value, kind) or isinstance(value, bool) and kind is not bool:
        raise RegistryError(f"{where} : champ `{key}` absent ou invalide")
    return value


def _hash(table: dict, key: str, pattern: re.Pattern, where: str) -> str:
    value = _need(table, key, str, where)
    if not pattern.fullmatch(value):
        raise RegistryError(f"{where} : `{key}` n'est pas une empreinte en "
                            "hexadecimal minuscule")
    return value


def _validations(raw: dict, where: str) -> tuple[dict, ...]:
    entries = raw.get("validations", ())
    if not isinstance(entries, (list, tuple)):
        raise RegistryError(f"{where} : `validations` doit etre une liste")
    for entry in entries:
        if not isinstance(entry, dict):
            raise RegistryError(f"{where} : validation illisible")
        for key in ("id", "result", "environment"):
            _need(entry, key, str, where)
    return tuple(entries)


def parse_profile(raw: dict, where: str) -> Profile:
    if raw.get("schema") != SCHEMA:
        raise RegistryError(f"{where} : schema {raw.get('schema')!r} non pris en charge")
    status = _need(raw, "status", str, where)
    if status not in PROFILE_STATUSES:
        raise RegistryError(f"{where} : un profil ne peut pas avoir le statut "
                            f"{status!r}")
    rom = _need(raw, "rom", dict, where)
    transform = _need(raw, "transform", dict, where)
    output = raw.get("output", {})
    if not isinstance(output, dict):
        raise RegistryError(f"{where} : `output` doit etre une table")
    if status != EXPERIMENTAL and "sha256" not in output:
        raise RegistryError(f"{where} : un profil {status} exige l'empreinte de "
                            "sortie attendue")
    validations = _validations(raw, where)
    if status != EXPERIMENTAL and not validations:
        raise RegistryError(f"{where} : un profil {status} exige une validation")
    output_sha = _hash(output, "sha256", SHA256_RE, where) if "sha256" in output else None
    default_variant = raw.get("default_variant")
    if default_variant is not None and not isinstance(default_variant, str):
        raise RegistryError(f"{where} : `default_variant` doit etre un nom")
    synthetic = raw.get("synthetic", False)
    if not isinstance(synthetic, bool):
        raise RegistryError(f"{where} : `synthetic` doit etre un booleen")
    if synthetic and status != EXPERIMENTAL:
        raise RegistryError(f"{where} : un profil synthetique est toujours {EXPERIMENTAL}")
    return Profile(
        id=_need(raw, "id", str, where),
        status=status,
        family=_need(raw, "family", str, where),
        game=_need(rom, "game", str, where),
        game_code=_need(rom, "game_code", str, where),
        language=_need(rom, "language", str, where),
        size=_need(rom, "size", int, where),
        sha1=_hash(rom, "sha1", SHA1_RE, where),
        sha256=_hash(rom, "sha256", SHA256_RE, where),
        adapter=_need(transform, "adapter", str, where),
        transform=transform,
        output_size=output.get("size"),
        output_sha256=output_sha,
        ui=raw.get("ui", {}),
        demonstrated=tuple(raw.get("demonstrated", ())),
        limitations=tuple(raw.get("limitations", ())),
        validations=validations,
        default_variant=default_variant,
        synthetic=synthetic,
    )


def parse_variant(raw: dict, where: str) -> Variant:
    if raw.get("schema") != SCHEMA:
        raise RegistryError(f"{where} : schema {raw.get('schema')!r} non pris en charge")
    status = raw.get("status")
    if status not in VARIANT_STATUSES:
        raise RegistryError(f"{where} : une variante est {EXPERIMENTAL} ou "
                            f"{PARTIALLY_SUPPORTED}, pas {status!r}")
    validations = _validations(raw, where)
    if status != EXPERIMENTAL and not validations:
        raise RegistryError(f"{where} : une variante {status} exige une validation")
    transform = _need(raw, "transform", dict, where)
    allowed = variant_keys()
    extra = set(transform) - allowed
    if extra or not transform:
        raise RegistryError(f"{where} : `transform` ne peut changer que "
                            f"{sorted(allowed)}")
    output = _need(raw, "output", dict, where)
    return Variant(
        id=_need(raw, "id", str, where),
        profile=_need(raw, "profile", str, where),
        input_sha256=_hash(raw, "input_sha256", SHA256_RE, where),
        transform=transform,
        output_size=_need(output, "size", int, where),
        output_sha256=_hash(output, "sha256", SHA256_RE, where),
        ui=raw.get("ui", {}),
        limitations=tuple(raw.get("limitations", ())),
        status=status,
        demonstrated=tuple(raw.get("demonstrated", ())),
        validations=validations,
    )


def parse_families(raw: dict, where: str) -> tuple[Family, ...]:
    families = []
    for entry in _need(raw, "family", list, where):
        status = _need(entry, "status", str, where)
        if status not in FAMILY_STATUSES:
            raise RegistryError(f"{where} : une famille n'autorise rien, statut "
                                f"{status!r} interdit")
        families.append(Family(
            prefix=_need(entry, "prefix", str, where),
            name=_need(entry, "name", str, where),
            engine=_need(entry, "engine", str, where),
            status=status,
            basis=_need(entry, "basis", str, where),
            note=_need(entry, "note", str, where),
        ))
    return tuple(families)


class Registry:
    def __init__(self, profiles=(), families=(), variants=()):
        self.profiles = tuple(profiles)
        self.families = tuple(families)
        self.variants = tuple(variants)
        self._by_sha256 = {}
        self._outputs = {}
        self._variants = {}
        for profile in self.profiles:
            if profile.sha256 in self._by_sha256:
                raise RegistryError(f"Empreinte d'entree en double : {profile.id}")
            self._by_sha256[profile.sha256] = profile
            if profile.output_sha256:
                self._outputs[profile.output_sha256] = profile
        by_id = {profile.id: profile for profile in self.profiles}
        for profile in self.profiles:
            _check_declared(profile)
        for variant in self.variants:
            base = by_id.get(variant.profile)
            if base is None or base.sha256 != variant.input_sha256:
                raise RegistryError(f"Variante {variant.id} : aucun profil de cette empreinte")
            spec = adapters.spec_for(base.adapter)
            if spec is not None and not set(variant.transform) <= spec.variant_keys:
                raise RegistryError(f"Variante {variant.id} : cles hors de l'adaptateur {spec.name}")
            if spec is not None and spec.experimental and variant.status != EXPERIMENTAL:
                raise RegistryError(f"Variante {variant.id} : l'adaptateur {spec.name} est {EXPERIMENTAL}, "
                                    f"la variante doit l'etre aussi")
            if variant.id in self._variants or variant.id in (HISTORICAL, base_output_name(base)):
                raise RegistryError(f"Variante en double ou nom reserve : {variant.id}")
            if variant.output_sha256 in self._outputs:
                raise RegistryError(f"Variante {variant.id} : sortie deja connue")
            if variant.status != EXPERIMENTAL and base.default_variant != variant.id:
                raise RegistryError(f"Variante {variant.id} : seule la variante par defaut "
                                    "du profil peut etre qualifiee")
            self._variants[variant.id] = variant
            self._outputs[variant.output_sha256] = base
        for profile in self.profiles:
            name = profile.default_variant
            if name is None:
                continue
            chosen = self._variants.get(name)
            if chosen is None or chosen.profile != profile.id:
                raise RegistryError(f"{profile.id} : variante par defaut introuvable : {name}")
            if chosen.status == EXPERIMENTAL or profile.status == EXPERIMENTAL:
                raise RegistryError(f"{profile.id} : une variante par defaut doit etre "
                                    "qualifiee, sur un profil qui l'est aussi")
        shared = set(self._by_sha256) & set(self._outputs)
        if shared:
            raise RegistryError("Une empreinte de sortie est aussi une entree")

    @classmethod
    def load(cls, directory: pathlib.Path = PROFILES_DIR, allow_synthetic: bool = False) -> "Registry":
        """`allow_synthetic` ne sert qu'aux fixtures : le catalogue livre n'a aucun profil synthetique."""
        registry = cls._load(directory)
        synthetic = [p.id for p in registry.profiles if p.synthetic]
        if synthetic and not allow_synthetic:
            raise RegistryError("Profil synthetique hors des fixtures : " + ", ".join(synthetic))
        return registry

    @classmethod
    def _load(cls, directory: pathlib.Path) -> "Registry":
        profiles, families = [], ()
        standard = sorted(directory.glob("*.toml"))
        experimental = sorted((directory / EXPERIMENTAL_DIR).glob("*.toml"))
        for path in standard + experimental:
            source = path.read_bytes()
            try:
                raw = tomllib.loads(source.decode("utf-8"))
                if path.name == FAMILIES_FILE:
                    families = parse_families(raw, path.name)
                else:
                    profile = replace(parse_profile(raw, path.name),
                                      source_sha256=hashlib.sha256(source).hexdigest())
                    if path in experimental and profile.status != EXPERIMENTAL:
                        raise RegistryError(f"{EXPERIMENTAL_DIR}/{path.name} : un profil de ce dossier est "
                                            f"toujours {EXPERIMENTAL}")
                    profiles.append(profile)
            except tomllib.TOMLDecodeError as exc:
                raise RegistryError(f"{path.name} : {exc}") from exc
            except (AttributeError, TypeError, ValueError) as exc:
                raise RegistryError(f"{path.name} : structure invalide "
                                    f"({type(exc).__name__})") from exc
        variants = []
        for path in sorted((directory / VARIANTS_DIR).glob("*.toml")):
            source = path.read_bytes()
            try:
                variants.append(replace(parse_variant(tomllib.loads(source.decode("utf-8")),
                                                      path.name),
                                        source_sha256=hashlib.sha256(source).hexdigest()))
            except tomllib.TOMLDecodeError as exc:
                raise RegistryError(f"{path.name} : {exc}") from exc
            except (AttributeError, TypeError, ValueError) as exc:
                raise RegistryError(f"{path.name} : structure invalide "
                                    f"({type(exc).__name__})") from exc
        return cls(profiles, families, variants)

    def family_for(self, game_code: str) -> Family | None:
        return next((f for f in self.families if game_code.startswith(f.prefix)), None)

    def decide(self, identity: RomIdentity, allow_experimental=False,
               variant: str | None = None) -> Decision:
        """Sans nom, la variante par defaut du profil s'applique, s'il en a une.

        HISTORICAL demande la sortie propre du profil, sans aucune variante.
        """
        decision = self._decide(identity, allow_experimental)
        if not decision.convertible:
            return decision
        profile = decision.profile
        base_name = base_output_name(profile)
        if variant == base_name:
            return replace(decision, profile=replace(profile, variant=base_name),
                           reason=f"Profil {profile.id}, sortie historique {base_name}, "
                                  "empreinte exacte.")
        if variant is None:
            if profile.default_variant is None:
                return decision
            return self._with_variant(decision, identity, allow_experimental,
                                      profile.default_variant, by_default=True)
        return self._with_variant(decision, identity, allow_experimental, variant)

    def _with_variant(self, decision: Decision, identity: RomIdentity, allow_experimental,
                      name: str, by_default=False) -> Decision:
        """Une variante s'ajoute a un profil deja accepte, et n'en assouplit aucun controle."""
        profile, family = decision.profile, decision.family
        chosen = self._variants.get(name)
        if chosen is None or chosen.profile != profile.id:
            return Decision(UNKNOWN, "VARIANT_UNKNOWN",
                            f"Aucune variante {name!r} pour le profil {profile.id}.",
                            family=family)
        if chosen.input_sha256 != identity.sha256:
            return Decision(UNKNOWN, "VARIANT_MISMATCH",
                            f"La variante {name} ne correspond pas a cette empreinte.",
                            family=family)
        if chosen.status == EXPERIMENTAL and not allow_experimental:
            return Decision(EXPERIMENTAL, "EXPERIMENTAL_NOT_ALLOWED",
                            f"La variante {name} est experimentale : il faut le demander "
                            "explicitement.", profile, family)
        # Rien de ce qui a ete demontre sur le profil ne vaut pour la variante : seules ses
        # propres validations comptent, et les limites du profil s'y ajoutent.
        applied = replace(profile, variant=chosen.id, status=chosen.status,
                          transform={**profile.transform, **chosen.transform},
                          output_size=chosen.output_size, output_sha256=chosen.output_sha256,
                          ui=dict(chosen.ui), demonstrated=chosen.demonstrated,
                          validations=chosen.validations,
                          limitations=(*profile.limitations, *chosen.limitations),
                          source_sha256=chosen.source_sha256)
        how = "variante par defaut" if by_default else "variante"
        return Decision(chosen.status, "PROFILE_MATCH",
                        f"Profil {profile.id}, {how} {name}, empreinte exacte.",
                        applied, family)

    def _decide(self, identity: RomIdentity, allow_experimental) -> Decision:
        family = self.family_for(identity.game_code)
        status = family.status if family else UNKNOWN

        known_output = self._outputs.get(identity.sha256)
        if known_output or identity.patch_marker:
            origin = (f"sortie du profil {known_output.id}" if known_output else
                      f"charge utile {identity.patch_marker} "
                      f"v{identity.payload_version}")
            return Decision(status, "ROM_ALREADY_PATCHED",
                            f"Cette ROM est deja convertie ({origin}). Fournissez "
                            "le dump d'origine.", family=family)

        if identity.problems:
            return Decision(UNKNOWN, "ROM_INVALID",
                            "En-tete ou contenu invalide : "
                            + ", ".join(identity.problems) + ".", family=family)

        profile = self._by_sha256.get(identity.sha256)
        if profile is None:
            return self._no_profile(identity, family, status)

        mismatches = [name for name, want, got in (
            ("sha1", profile.sha1, identity.sha1),
            ("taille", profile.size, identity.size),
            ("code de jeu", profile.game_code, identity.game_code),
        ) if want != got]
        if profile.synthetic != identity.title.startswith(SYNTHETIC_TITLE_PREFIX):
            mismatches.append("nature synthetique")
        if mismatches:
            return Decision(UNKNOWN, "PROFILE_MISMATCH",
                            f"Le profil {profile.id} ne correspond pas : "
                            + ", ".join(mismatches) + ".", family=family)

        if profile.status == EXPERIMENTAL and not allow_experimental:
            return Decision(EXPERIMENTAL, "EXPERIMENTAL_NOT_ALLOWED",
                            f"Le profil {profile.id} est experimental : il faut "
                            "le demander explicitement.", profile, family)

        return Decision(profile.status, "PROFILE_MATCH",
                        f"Profil {profile.id}, empreinte exacte.", profile, family)

    @staticmethod
    def _no_profile(identity, family, status) -> Decision:
        if family is None:
            return Decision(UNKNOWN, "GAME_UNKNOWN",
                            f"Le code {identity.game_code} ne correspond a aucune "
                            "famille connue.")
        if status == UNSUPPORTED:
            return Decision(UNSUPPORTED, "GAME_UNSUPPORTED",
                            f"{family.name} n'est pas pris en charge. {family.note}",
                            family=family)
        hint = (" Son ARM9 n'est pas compresse : elle a pu etre modifiee."
                if identity.arm9_uncompressed else "")
        return Decision(UNKNOWN, "ROM_UNKNOWN",
                        f"{family.name} reconnu, mais ce dump precis "
                        f"({identity.sha1[:8]}) n'a aucun profil verifie.{hint}",
                        family=family)


def _check_declared(profile: Profile) -> None:
    """Profil d'un adaptateur declare : code de jeu servi, cles exactes, meme nature."""
    spec = adapters.spec_for(profile.adapter)
    if spec is None:
        return
    if not spec.accepts(profile.game_code):
        raise RegistryError(f"Profil {profile.id} : l'adaptateur {spec.name} ne sert pas le code "
                            f"{profile.game_code}")
    if profile.synthetic != spec.synthetic:
        raise RegistryError(f"Profil {profile.id} : nature synthetique differente de l'adaptateur {spec.name}")
    # Un adaptateur EXPERIMENTAL ne sert que des profils EXPERIMENTAL : aucune validation, aucun statut ecrit dans un
    # profil ne peut le rendre convertible sans demande explicite (MACRO-07, garde G1).
    if spec.experimental and profile.status != EXPERIMENTAL:
        raise RegistryError(f"Profil {profile.id} : l'adaptateur {spec.name} est {EXPERIMENTAL}, le profil doit "
                            f"l'etre aussi (statut {profile.status} refuse)")
    # Une cle inconnue de l'adaptateur est refusee ici. Une cle MANQUANTE ne l'est pas : le preflight de
    # l'adaptateur la refuse avec son propre diagnostic (version, option), et le contrat
    # (`osc.compat`) exige toutes les cles sur le catalogue livre.
    extra = set(profile.transform) - spec.profile_keys - spec.variant_keys
    if extra:
        raise RegistryError(f"Profil {profile.id} : cles inconnues de {spec.name} : {sorted(extra)}")
