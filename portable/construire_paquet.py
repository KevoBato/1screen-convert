# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Recette du dossier portable 1Screen Convert (OSC ; MACRO-04, candidate V2) : construction deterministe, hors ligne.

    python -B -I portable/construire_paquet.py <dossier-vide> [--zip <archive.zip>]

Construit `<dossier-vide>/1Screen-Convert-V2/` a partir de CE moteur (la racine qui contient ce fichier), sans
rien installer ni rien telecharger. Deux constructions du meme moteur donnent des fichiers identiques octet
par octet, et une archive identique (ordre fixe, dates fixes, droits fixes).

Contenu : lanceurs, guide, compatibilite, version, licences, et `moteur/` reduit a ce que l'application
execute. EXCLUS par construction et refuses s'ils apparaissaient :
- toute ROM, sauvegarde, image ou archive (extensions de .gitignore), tout fichier de preuve ;
- tests/, harness/, .git*, osc/lab/ et osc/resident/lab_m01_scope_guard/ (LAB-M01, jamais livre), la fixture
  synthetique (osc/adapters/synthetic_demo.py), les caches Python ;
- tout document citant un chemin local (GUIDE.md, README.md, third_party/1screenhgss/PROVENANCE.md : sa
  provenance est reprise sans chemin dans LICENCES/).
Le texte de chaque fichier texte est controle : aucun chemin prive, aucun nom d'utilisateur ou de poste
(lus dans l'environnement, jamais ecrits dans ce fichier).

MACRO-06 (preparation a la distribution), corrections de defauts DEMONTRES sur la branche V2 (0cc512d) :
- S1 : une ROM ou une archive n'etait refusee que par son EXTENSION. Le CONTENU de chaque fichier est
  desormais controle : en-tete Nintendo DS ou GBA valide, signatures d'archive et de compression, pied de
  sauvegarde DeSmuME, etat melonDS, binaire de la taille d'une memoire de sauvegarde ;
- S2 : aucun controle de secret. Les formats de jetons et de cles courants sont refuses dans tout fichier ;
- S3 : seuls les liens de DOSSIER etaient refuses ; un lien de FICHIER l'est aussi ;
- les marqueurs prives sont aussi cherches dans les fichiers binaires (UTF-8 et UTF-16) ;
- une archive demandee DANS le dossier construit est refusee ;
- `verify_package` reverifie un dossier construit : manifeste, fichiers en plus ou absents, empreinte du moteur
  declaree dans BUILD-INFO.json.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import pathlib
import re
import struct
import sys
import zipfile

ENGINE = pathlib.Path(__file__).resolve().parents[1]
NAME = "1Screen-Convert-V2"
ZIP_DATE = (1980, 1, 1, 0, 0, 0)

ENGINE_PARTS = ("osc", "profiles", "third_party")
EXCLUDED_DIRS = {"__pycache__", "lab", "lab_m01_scope_guard", "tests", "harness", ".git"}
EXCLUDED_FILES = {"osc/adapters/synthetic_demo.py", "third_party/1screenhgss/PROVENANCE.md"}
FORBIDDEN_EXT = {".nds", ".srl", ".dsi", ".ids", ".app", ".gba", ".3ds", ".cia", ".sav", ".dsv", ".bak", ".mln",
                 ".zip", ".7z", ".rar", ".gz", ".tar", ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".mp4", ".mkv",
                 ".avi", ".dsm", ".ds0", ".ds1", ".ds2", ".pem", ".key", ".env"}
TEXT_EXT = {".py", ".md", ".txt", ".toml", ".json", ".cmd", ".command", ".sh", ".s", ".inc", ".sha256", ""}
STATIC_PRIVATE = ("osc-private", "osc-donnees", "D:\\Claude", ":\\Users\\", "/Users/", "AppData")

# MACRO-06 (S1) : signatures de contenu, quelle que soit l'extension.
ARCHIVE_MAGIC = ((0, b"PK\x03\x04", "archive ZIP"), (0, b"PK\x05\x06", "archive ZIP"),
                 (0, b"7z\xbc\xaf\x27\x1c", "archive 7z"), (0, b"Rar!\x1a\x07", "archive RAR"),
                 (0, b"\x1f\x8b", "compression gzip"), (0, b"\xfd7zXZ\x00", "compression xz"),
                 (0, b"BZh", "compression bzip2"), (257, b"ustar", "archive tar"),
                 (0, b"MELN", "etat melonDS"))
SAVE_FOOTER = b"|-DESMUME SRAM-|"
SAVE_SIZES = {1 << k for k in range(16, 24)}          # 64 Kio a 8 Mio : tailles de memoires de sauvegarde
# MACRO-06 (S2) : formats de secrets courants (motifs, aucun secret).
SECRET_PATTERNS = (
    ("jeton GitHub", re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{36,}")),
    ("jeton GitHub", re.compile(rb"\bgithub_pat_[A-Za-z0-9_]{22,}")),
    ("cle privee", re.compile(rb"-{5}BEGIN [A-Z0-9 ]*PRIVATE KEY-{5}")),
    ("cle AWS", re.compile(rb"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("jeton Slack", re.compile(rb"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("cle d'API", re.compile(rb"\bsk-(ant-|proj-)?[A-Za-z0-9_-]{20,}")),
    ("jeton Google", re.compile(rb"\bAIza[0-9A-Za-z_-]{35}\b")),
)


class BuildError(Exception):
    pass


def _crc16(data: bytes, crc: int = 0xFFFF) -> int:
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def content_problem(data: bytes) -> str | None:
    """Nature interdite reconnue dans le CONTENU (S1), ou None. Independant de l'extension."""
    if len(data) >= 0x200:
        logo_crc, header_crc = struct.unpack_from("<HH", data, 0x15C)
        if logo_crc == 0xCF56 and _crc16(data[:0x15E]) == header_crc:
            return "en-tete de ROM Nintendo DS"
    if len(data) >= 0xC0 and data[0xB2] == 0x96 and data[0xB3] == 0 \
            and (-(sum(data[0xA0:0xBD]) + 0x19)) & 0xFF == data[0xBD]:
        return "en-tete de ROM Game Boy Advance"
    for at, magic, label in ARCHIVE_MAGIC:
        if data[at:at + len(magic)] == magic:
            return label
    if SAVE_FOOTER in data[-512:]:
        return "sauvegarde DeSmuME"
    return None


def secret_problem(data: bytes) -> str | None:
    """Format de secret reconnu (S2), ou None."""
    for label, pattern in SECRET_PATTERNS:
        if pattern.search(data):
            return label
    return None


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def private_markers() -> tuple[str, ...]:
    """Motifs interdits : generiques, plus le nom d'utilisateur, le poste et le profil de CETTE session."""
    dynamic = [os.environ.get(k, "") for k in ("USERNAME", "COMPUTERNAME", "USERPROFILE", "USERDOMAIN")]
    return tuple(m for m in (*STATIC_PRIVATE, *dynamic) if m and len(m) >= 3)


def base_commit(engine: pathlib.Path = ENGINE) -> str:
    """Commit de base lu comme fichier (aucune commande Git) ; UNKNOWN hors d'un depot.

    Depot classique (`.git/`) ou arbre de travail lie (`.git` = « gitdir: ... ») ; une reference est cherchee dans
    le dossier de l'arbre, puis dans le dossier commun (`commondir`), puis dans `packed-refs`."""
    git = engine / ".git"
    try:
        if git.is_file():
            line = git.read_text(encoding="utf-8").strip()
            if not line.startswith("gitdir: "):
                return "UNKNOWN"
            git = (engine / line[8:].strip()).resolve()
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref: "):
            return head
        ref = head[5:]
        common = git
        if (git / "commondir").is_file():
            common = (git / (git / "commondir").read_text(encoding="utf-8").strip()).resolve()
        for root in (git, common):
            if (root / ref).is_file():
                return (root / ref).read_text(encoding="utf-8").strip()
        packed = common / "packed-refs"
        if packed.is_file():
            for row in packed.read_text(encoding="utf-8").splitlines():
                parts = row.split(" ")
                if len(parts) == 2 and parts[1] == ref:
                    return parts[0]
        return "UNKNOWN"
    except OSError:
        return "UNKNOWN"


def _engine_files(engine: pathlib.Path) -> list[pathlib.Path]:
    out = []
    for part in ENGINE_PARTS:
        for d, dn, fn in os.walk(engine / part):
            d = pathlib.Path(d)
            for n in list(dn):
                if (d / n).is_symlink() or os.path.isjunction(d / n):
                    raise BuildError(f"lien refuse : {(d / n).relative_to(engine).as_posix()}")
            dn[:] = sorted(n for n in dn if n not in EXCLUDED_DIRS)
            for n in sorted(fn):
                if (d / n).is_symlink():                  # MACRO-06 (S3) : un lien de fichier aussi
                    raise BuildError(f"lien refuse : {(d / n).relative_to(engine).as_posix()}")
                rel = (d / n).relative_to(engine)
                if rel.as_posix() in EXCLUDED_FILES or n.endswith((".pyc", ".pyo")):
                    continue
                out.append(rel)
    return sorted(out, key=lambda p: p.as_posix())


def _compatibility(engine: pathlib.Path) -> str:
    sys.path.insert(0, str(engine))
    try:
        from osc import compat
        from osc.registry import Registry
        catalog = compat.user_catalog(Registry.load(engine / "profiles"))
    finally:
        sys.path.remove(str(engine))
    lines = ["# 1Screen Convert : compatibilite (generee depuis le catalogue livre)", "",
             "Ce fichier liste les profils VERIFIES (niveau 1) : un dump d'origine EXACT, reconnu par son empreinte",
             "SHA-256. Les autres ROM DS passent par la voie generique experimentale (1screenhgss-generic ou lr-swap,",
             "voir LISEZMOI.md / README.md). Aucune sortie n'est une validation globale du produit.", ""]
    for entry in catalog:
        lines += [f"## {entry['jeu']} ({entry['code']})", "",
                  f"- Profil : `{entry['profil']}` ; adaptateur : `{entry['adaptateur']}`",
                  f"- Empreinte SHA-256 du dump attendu : `{entry['empreinte_entree']}`", "",
                  "| Sortie | Statut | Par defaut | Experimentale | Validations |", "|---|---|---|---|---|"]
        for o in entry["sorties"]:
            lines.append(f"| `{o['sortie']}` | {o['statut']} | {'oui' if o.get('defaut') else 'non'} | "
                         f"{'oui (confirmation exigee)' if o.get('experimental') else 'non'} | "
                         f"{', '.join(o['validations']) or 'aucune'} |")
        lines.append("")
    lines += ["Les candidats de laboratoire (LAB-...) ne font pas partie de ce dossier et ne peuvent pas etre demandes.",
              ""]
    return "\n".join(lines)


def _licences(engine: pathlib.Path, base: str) -> dict[str, bytes]:
    tp = engine / "third_party" / "1screenhgss"
    provenance = (tp / "PROVENANCE.md").read_text(encoding="utf-8")
    kept = [line for line in provenance.splitlines() if "Source locale" not in line]
    notice = "\n".join([
        "# Licences et composants de ce dossier", "",
        "| Composant | Inclus ici | Licence constatee | Texte |",
        "|---|---|---|---|",
        "| Moteur et application 1Screen Convert (OSC), Copyright (C) 2026 Rob.nvr | oui (`moteur/osc`, "
        "`moteur/profiles`, lanceurs) | GPL-3.0-or-later | `GPL-3.0.txt` (texte integral) |",
        "| 1ScreenHGSS 0.3 (commit 67b725ab), y compris la charge utile `hook.bin` | oui, copie inchangee "
        "(`moteur/third_party/1screenhgss`) | MIT | `1ScreenHGSS-LICENSE.txt` (copie exacte) |",
        "| ndspy 4.2.0 | NON (dependance a fournir) | GPLv3 ou ulterieure (selon THIRD_PARTY.md du moteur) | "
        "fourni avec ndspy |",
        "| Python 3.12, tkinter / Tcl-Tk | NON (environnement a fournir) | PSF / licence de type BSD | "
        "fournis avec Python |", "",
        "Charge utile `hook.bin` : sa source (`src/hook.s`) est publiee par l'amont au meme commit, sous la meme "
        "licence MIT ; une reconstruction locale depuis cette source donne un binaire identique octet pour octet "
        "(constat MACRO-06). La source n'est pas recopiee ici.", "",
        "Le code source correspondant d'OSC est le contenu de `moteur/` et des lanceurs, livre ici sous forme "
        "lisible (GPLv3, article 6).", "",
        "1Screen Convert est un projet independant, ni affilie a Nintendo, The Pokemon Company, Game "
        "Freak ou Creatures, ni approuve par eux ; les noms de jeux ne servent qu'a indiquer la "
        "compatibilite (formulation a valider).", "",
        "Aucune ROM, sauvegarde, capture ou donnee extraite d'un jeu ne fait partie de ce dossier.",
        "Ce dossier est une candidate PRIVEE : il n'est autorise ni a la publication ni a la distribution.", "",
        f"Base du moteur : commit `{base[:12]}`.", ""])
    return {"LICENCES/1ScreenHGSS-LICENSE.txt": (tp / "LICENSE").read_bytes(),
            "LICENCES/1ScreenHGSS-PROVENANCE.md": ("\n".join(kept) + "\n").encode("utf-8"),
            "LICENCES/THIRD_PARTY.md": (engine / "THIRD_PARTY.md").read_bytes(),
            "LICENCES/LISEZ-MOI-LICENCES.md": notice.encode("utf-8"),
            "LICENCES/GPL-3.0.txt": (engine / "LICENSE").read_bytes()}          # R1 : licence d'OSC


def plan(engine: pathlib.Path = ENGINE) -> dict[str, bytes]:
    """Tous les fichiers du dossier portable : chemin relatif -> octets. Rien n'est ecrit."""
    sys.path.insert(0, str(engine))
    try:
        from osc.app import APP_VERSION, CANDIDATE_ID, version_line
        version = version_line()
    finally:
        sys.path.remove(str(engine))
    base = base_commit(engine)
    files = {}
    sources = _engine_files(engine)
    tree = _sha("\n".join(f"{_sha((engine / r).read_bytes())}  {r.as_posix()}" for r in sources).encode())
    for rel in sources:
        files[f"moteur/{rel.as_posix()}"] = (engine / rel).read_bytes()
    info = {"application": "1Screen Convert", "version": APP_VERSION, "candidate": CANDIDATE_ID,
            "experimental": True, "source": f"{CANDIDATE_ID}@{base[:12]}", "base_commit": base,
            "moteur_sha256": tree, "lab_m01": "exclu", "x8": "experimental, confirmation exigee",
            "defaut": "crossover-x7"}
    files["moteur/BUILD-INFO.json"] = (json.dumps(info, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
    for name in ("1Screen-Convert.cmd", "Diagnostic-1Screen-Convert.cmd", "1Screen-Convert.command", "1Screen-Convert.sh", "lancer.py",
                 "LISEZMOI.md", "README.md"):
        files[name] = (engine / "portable" / name).read_bytes()
    files["COMPATIBILITE.md"] = _compatibility(engine).encode("utf-8")
    files["VERSION.txt"] = (version + "\n" + f"Source : {info['source']}\n").encode("utf-8")
    files.update(_licences(engine, base))
    check(files)
    manifest = "".join(f"{_sha(files[k])}  {k}\n" for k in sorted(files))
    files["MANIFEST-SHA256.txt"] = manifest.encode("utf-8")
    return files


def check(files: dict[str, bytes]) -> None:
    """Refuse tout contenu interdit, quelle qu'en soit l'origine."""
    markers = private_markers()
    for rel, data in files.items():
        p = pathlib.PurePosixPath(rel)
        if p.suffix.lower() in FORBIDDEN_EXT:
            raise BuildError(f"fichier interdit dans le dossier portable : {rel}")
        if set(p.parts) & EXCLUDED_DIRS or "LAB-M01" in rel or "lab_m01" in rel:
            raise BuildError(f"element de laboratoire ou de test dans le dossier portable : {rel}")
        if p.suffix.lower() in TEXT_EXT or p.name in ("LICENSE",):
            text = data.decode("utf-8", "replace")
            for m in markers:
                if m.lower() in text.lower():
                    raise BuildError(f"chemin ou nom prive dans {rel}")
        else:                                           # MACRO-06 : binaires, en UTF-8 et en UTF-16
            low = data.lower()
            for m in markers:
                if m.lower().encode("utf-8") in low or m.lower().encode("utf-16-le") in low:
                    raise BuildError(f"chemin ou nom prive dans {rel}")
        problem = content_problem(data)
        if problem:
            raise BuildError(f"contenu interdit dans le dossier portable ({problem}) : {rel}")
        if p.suffix.lower() not in TEXT_EXT and len(data) in SAVE_SIZES:
            raise BuildError(f"binaire de la taille d'une memoire de sauvegarde : {rel}")
        secret = secret_problem(data)
        if secret:
            raise BuildError(f"secret probable ({secret}) dans {rel}")


def build(destination: pathlib.Path, engine: pathlib.Path = ENGINE) -> pathlib.Path:
    destination = pathlib.Path(destination)
    if destination.exists() and any(destination.iterdir()):
        raise BuildError("le dossier de destination n'est pas vide : rien n'est ecrase")
    files = plan(engine)
    root = destination / NAME
    for rel, data in sorted(files.items()):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            f.write(data)
    return root


def archive(files: dict[str, bytes]) -> bytes:
    """Archive deterministe : entrees triees, date et droits fixes, compression fixe."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for rel in sorted(files):
            info = zipfile.ZipInfo(f"{NAME}/{rel}", date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            # rc.5 : lanceurs Unix executables des la decompression (unzip, Ark, Fichiers de GNOME)
            info.external_attr = (0o755 if rel.endswith((".sh", ".command")) else 0o644) << 16
            info.create_system = 0
            z.writestr(info, files[rel], compresslevel=9)
    return buffer.getvalue()


def _tree_sha(files: dict[str, bytes]) -> str:
    """Empreinte du moteur telle que `plan` la calcule (fichiers de moteur/ sans BUILD-INFO.json)."""
    sources = sorted(k[len("moteur/"):] for k in files if k.startswith("moteur/") and k != "moteur/BUILD-INFO.json")
    return _sha("\n".join(f"{_sha(files['moteur/' + r])}  {r}" for r in sources).encode())


def verify_package(root: pathlib.Path) -> dict:
    """MACRO-06 : reverifie un dossier portable construit. Rien n'est ecrit ; `donnees-locales/` est ignore."""
    root = pathlib.Path(root)
    problems = []
    files = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if rel == "donnees-locales" or rel.startswith("donnees-locales/"):
            continue
        if p.is_symlink():
            problems.append(f"lien : {rel}")
        elif p.is_file():
            files[rel] = p.read_bytes()
    manifest = files.pop("MANIFEST-SHA256.txt", None)
    listed = {}
    if manifest is None:
        problems.append("manifeste absent")
    else:
        for line in manifest.decode("utf-8", "replace").splitlines():
            digest, sep, rel = line.partition("  ")
            if not sep or not re.fullmatch(r"[0-9a-f]{64}", digest):
                problems.append(f"ligne de manifeste invalide : {line[:40]}")
                continue
            listed[rel] = digest
    problems += [f"absent : {r}" for r in sorted(set(listed) - set(files))]
    problems += [f"non liste : {r}" for r in sorted(set(files) - set(listed))]
    problems += [f"modifie : {r}" for r in sorted(r for r in listed if r in files and _sha(files[r]) != listed[r])]
    info = None
    try:
        info = json.loads(files["moteur/BUILD-INFO.json"])
    except (KeyError, ValueError):
        problems.append("BUILD-INFO.json absent ou illisible")
    if isinstance(info, dict) and info.get("moteur_sha256") != _tree_sha(files):
        problems.append("empreinte du moteur differente de BUILD-INFO.json")
    try:
        check({**files, **({"MANIFEST-SHA256.txt": manifest} if manifest else {})})
    except BuildError as exc:
        problems.append(f"contenu : {exc}")
    return {"fichiers": len(files) + (manifest is not None), "conforme": not problems, "problemes": problems,
            "source": info.get("source") if isinstance(info, dict) else None}


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(__doc__)
        return 2
    destination = pathlib.Path(args[0])
    if "--zip" in args:                                 # MACRO-06 : jamais d'archive dans le dossier construit
        out = pathlib.Path(args[args.index("--zip") + 1]).resolve()
        if out.is_relative_to((destination / NAME).resolve()):
            raise BuildError("l'archive ne peut pas etre ecrite dans le dossier construit")
    root = build(destination)
    print(f"dossier : {root.name} ({sum(1 for p in root.rglob('*') if p.is_file())} fichiers)")
    if "--zip" in args:
        out = pathlib.Path(args[args.index("--zip") + 1])
        if out.exists():
            raise BuildError("l'archive existe deja : rien n'est ecrase")
        files = {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}
        out.write_bytes(archive(files))
        print(f"archive : {out.name} {_sha(out.read_bytes())}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BuildError as exc:
        print(f"Construction refusee : {exc}", file=sys.stderr)
        sys.exit(3)
