# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Module E : registre de compatibilite et contrat d'adaptation par jeu (generique).

Deux usages, sans rien executer :
- `user_catalog(registry)` : ce qu'un utilisateur peut convertir, sortie par sortie, avec statut, preuves
  et limites. Aucun profil synthetique n'y figure ;
- `from_registry` puis `validate` : le contrat de MACRO-01, devenu generique. Les regles communes sont
  ici ; les regles propres a un jeu viennent de sa declaration (`spec.rules`), le catalogue de ses
  valeurs (`spec.catalog`), ses zones residentes (`spec.regions`, `spec.residents`).

Regles communes (numerotation de MACRO-01, plus R10) :
  R1 identite exacte          R2 adaptateur connu        R3 sorties uniques, aucune egale a l'entree
  R4 un seul defaut, qualifie  R5 cles et valeurs du catalogue de l'adaptateur
  R6/R7 regles propres a l'adaptateur (spec.rules)       R8 candidats LAB-..., jamais par defaut
  R9 residents contigus, dans une zone libre, sans depassement   R10 cles de profil completes
"""

from __future__ import annotations

import dataclasses
import re

from . import adapters
from . import registry as reg

HEX64, HEX40 = re.compile(r"^[0-9a-f]{64}$"), re.compile(r"^[0-9a-f]{40}$")


class ContractError(Exception):
    pass


@dataclasses.dataclass(frozen=True)
class Output:
    name: str
    kind: str                       # "profil", "variante" ou "candidat"
    status: str
    transform: tuple[tuple[str, str], ...]
    size: int | None
    sha256: str | None
    validations: int
    default: bool = False
    base_sha256: str | None = None  # pour un candidat : la sortie exacte qu'il etend
    modules: tuple[tuple[str, int, int], ...] = ()   # pour un candidat : ses modules, a la suite du resident


@dataclasses.dataclass(frozen=True)
class Resident:
    region: str
    start: int
    end: int
    modules: tuple[tuple[str, int, int], ...]     # (nom, adresse, taille), dans l'ordre de la zone


@dataclasses.dataclass(frozen=True)
class GameContract:
    profile_id: str
    adapter: str
    family: str
    identity: dict
    upstream: dict
    display: dict
    outputs: tuple[Output, ...]
    resident: Resident | None
    oracles: tuple[str, ...]
    profile_keys: tuple[str, ...] = ()


ORACLES = ("empreinte d'entree exacte (registre)", "empreinte de sortie exacte (pipeline._verify_output)",
           "trace des etapes de l'adaptateur (pipeline, adaptateurs declares)",
           "relecture du temporaire avant publication", "refus sans publication (exit 2), retrait si echec (exit 3)",
           "correctifs epingles octet par octet (adaptateur)")


def catalogs() -> dict:
    """Le catalogue de chaque adaptateur declare : les seuls noms qu'une sortie peut citer."""
    return {spec.name: spec.catalog() for spec in adapters.specs(include_synthetic=True, include_experimental=True)}


def _resident(spec, lab_candidates) -> Resident | None:
    free = next((r for r in spec.regions if r.owner == "libre"), None)
    if free is None:
        return None
    modules = tuple((m.name, m.start, m.size) for m in spec.residents() if m.region == free.name)
    return Resident(free.name, free.start, free.end, modules)


def from_registry(registry: reg.Registry, profile_id: str, lab_candidates: dict | None = None) -> GameContract:
    profile = next((p for p in registry.profiles if p.id == profile_id), None)
    if profile is None:
        raise ContractError(f"Aucun profil {profile_id} : aucun contrat, donc aucune compatibilite.")
    outputs = [Output(reg.base_output_name(profile), "profil", profile.status, (), profile.output_size,
                      profile.output_sha256, len(profile.validations))]
    for v in sorted((v for v in registry.variants if v.profile == profile_id), key=lambda v: v.id):
        outputs.append(Output(v.id, "variante", v.status, tuple(sorted(v.transform.items())), v.output_size,
                              v.output_sha256, len(v.validations), default=v.id == profile.default_variant))
    for name, ch in (lab_candidates or {}).items():
        outputs.append(Output(name, "candidat", reg.EXPERIMENTAL, (("lab_chain", name),), None, ch.result_sha256,
                              0, base_sha256=ch.base_sha256,
                              modules=tuple((m.name, m.load_addr, m.blob_size) for m in ch.modules)))
    spec = adapters.spec_for(profile.adapter)
    resident = _resident(spec, lab_candidates) if spec else None
    upstream = {"adaptateur": profile.adapter, "version_adaptateur": spec.version if spec else "UNKNOWN",
                "version_amont": profile.transform.get("upstream_version"),
                "charge_utile": profile.transform.get("payload_version")}
    display = dataclasses.asdict(spec.display) if spec else {}
    identity = {"game_code": profile.game_code, "language": profile.language, "size": profile.size,
                "sha1": profile.sha1, "sha256": profile.sha256}
    return GameContract(profile.id, profile.adapter, profile.family, identity, upstream, display,
                        tuple(outputs), resident, ORACLES, tuple(sorted(profile.transform)))


def validate(contract: GameContract, catalog: dict | None = None) -> list[str]:
    """Toutes les regles du contrat ; une liste vide veut dire conforme."""
    catalog = catalogs() if catalog is None else catalog
    spec = adapters.spec_for(contract.adapter)
    bad = []
    ident = contract.identity
    if not (isinstance(ident.get("game_code"), str) and len(ident["game_code"]) == 4):
        bad.append("identite : code de jeu sur 4 caracteres exige")
    if not HEX64.match(str(ident.get("sha256"))) or not HEX40.match(str(ident.get("sha1"))):
        bad.append("identite : SHA-256 et SHA-1 exacts exiges")
    if not isinstance(ident.get("size"), int) or ident["size"] <= 0:
        bad.append("identite : taille exacte exigee")
    known = catalog.get(contract.adapter)
    if known is None or spec is None:
        bad.append(f"adaptateur inconnu : {contract.adapter}")
        known = known or {}
    else:
        if not spec.accepts(ident.get("game_code")):
            bad.append(f"identite : {spec.name} ne sert pas le code {ident.get('game_code')}")
        missing = sorted(spec.profile_keys - set(contract.profile_keys))
        if missing:
            bad.append(f"profil : cles de profil manquantes : {', '.join(missing)}")
    variant_keys = spec.variant_keys if spec else frozenset()
    shas = [o.sha256 for o in contract.outputs if o.sha256]
    if len(shas) != len(set(shas)):
        bad.append("sorties : une empreinte de sortie apparait deux fois")
    if ident.get("sha256") in shas:
        bad.append("sorties : une sortie a l'empreinte de l'entree")
    by_sha = {o.sha256: o for o in contract.outputs if o.sha256}
    defaults = [o for o in contract.outputs if o.default]
    if len(defaults) > 1:
        bad.append("sorties : plusieurs sorties par defaut")
    for o in defaults:
        if o.status == reg.EXPERIMENTAL or o.validations < 1:
            bad.append(f"{o.name} : une sortie par defaut doit etre qualifiee et validee")
    if spec is not None and spec.experimental:
        # Adaptateur EXPERIMENTAL (G1) : toutes ses sorties le sont, et aucune n'est proposee par defaut.
        for o in contract.outputs:
            if o.status != reg.EXPERIMENTAL or o.default:
                bad.append(f"{o.name} : l'adaptateur {spec.name} est experimental, sa sortie doit l'etre aussi "
                           "et n'etre jamais par defaut")
    for o in contract.outputs:
        t = dict(o.transform)
        if o.kind == "variante":
            for key, value in t.items():
                if key not in variant_keys:
                    bad.append(f"{o.name} : cle {key} hors du contrat des variantes")
                elif value not in known.get(key, ()):
                    bad.append(f"{o.name} : {key} = {value} absent du catalogue de {contract.adapter}")
            if not o.sha256 or not HEX64.match(o.sha256):
                bad.append(f"{o.name} : empreinte de sortie exacte exigee")
        elif o.kind == "candidat":
            if not o.name.startswith("LAB-"):
                bad.append(f"{o.name} : un candidat de laboratoire s'appelle LAB-...")
            if o.default or o.status != reg.EXPERIMENTAL:
                bad.append(f"{o.name} : un candidat n'est jamais qualifie ni par defaut")
            base = by_sha.get(o.base_sha256)
            if base is None or base.kind == "candidat":
                bad.append(f"{o.name} : la base doit etre une sortie exacte de ce profil")
            if o.sha256 is not None and not HEX64.match(o.sha256):
                bad.append(f"{o.name} : empreinte de candidat invalide")
    if spec is not None and spec.rules is not None:
        bad.extend(spec.rules(contract))
    if contract.resident is not None:
        r = contract.resident
        cursor = r.start
        for name, addr, size in r.modules:
            if addr != cursor:
                bad.append(f"resident : {name} n'est pas a la suite du bloc precedent")
            cursor = addr + size
        if cursor > r.end:
            bad.append("resident : budget depasse")
        for o in contract.outputs:
            if o.kind != "candidat":
                continue
            end = cursor
            for name, addr, size in o.modules:
                if addr != end:
                    bad.append(f"{o.name} : {name} n'est pas a la suite du resident")
                end = addr + size
            if end > r.end:
                bad.append(f"{o.name} : budget depasse")
    return bad


def budget(contract: GameContract) -> dict:
    r = contract.resident
    free = r.end - r.start
    used = sum(size for _n, _a, size in r.modules)
    return {"zone": r.region, "libre_apres_amont": free, "utilise": used, "reste": free - used,
            "modules": [{"nom": n, "adresse": f"{a:#010x}", "taille": s} for n, a, s in r.modules],
            "candidats": {o.name: free - used - sum(s for _n, _a, s in o.modules)
                          for o in contract.outputs if o.kind == "candidat"}}


def describe(contract: GameContract) -> dict:
    d = dataclasses.asdict(contract)
    d["outputs"] = [dataclasses.asdict(o) for o in contract.outputs]
    if contract.resident is not None:
        d["resident"] = budget(contract)
    return d


def user_catalog(registry: reg.Registry, include_synthetic: bool = False,
                 include_experimental: bool = False) -> list[dict]:
    """Catalogue de compatibilite pour l'utilisateur : profils reels seulement, sortie par sortie.
    `include_synthetic` ne sert qu'aux tests : aucune interface ne le demande. Les profils d'un adaptateur
    EXPERIMENTAL (SoulSilver) n'entrent dans le catalogue standard qu'avec `include_experimental` : seule
    l'inspection d'une ROM precise les propose, comme sorties experimentales a confirmer."""
    out = []
    for profile in registry.profiles:
        if profile.synthetic and not include_synthetic:
            continue
        spec = adapters.spec_for(profile.adapter)
        if spec is not None and spec.experimental and not spec.synthetic and not include_experimental:
            continue
        entries = [{"sortie": reg.base_output_name(profile), "statut": profile.status, "defaut": False,
                    "sur_demande": True, "demontre": list(profile.demonstrated),
                    "limites": list(profile.limitations), "validations": [v["id"] for v in profile.validations]}]
        for v in sorted((v for v in registry.variants if v.profile == profile.id), key=lambda v: v.id):
            entries.append({"sortie": v.id, "statut": v.status, "defaut": v.id == profile.default_variant,
                            "experimental": v.status == reg.EXPERIMENTAL, "demontre": list(v.demonstrated),
                            "limites": [*profile.limitations, *v.limitations],
                            "validations": [x["id"] for x in v.validations]})
        out.append({"jeu": profile.game, "code": profile.game_code, "profil": profile.id,
                    "adaptateur": profile.adapter, "adaptateur_declare": spec is not None,
                    "empreinte_entree": profile.sha256, "sorties": entries})
    return out
