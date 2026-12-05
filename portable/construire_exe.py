# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Dossier portable AVEC `1Screen-Convert.exe` (fork, Windows) : aucun Python a installer chez l'utilisateur.

    python -B portable/construire_exe.py <dossier-vide> [--zip <archive.zip>]

1. Construit le dossier portable habituel (construire_paquet.build : memes exclusions, memes controles).
2. Construit avec PyInstaller (outil de construction seulement, `pip install pyinstaller`) un executable dont le
   dossier `runtime/` ne contient que Python, tkinter et ndspy : les modules `osc` et `onescreen` sont retires de
   l'archive de l'executable, qui les importe depuis `moteur/` (sources lisibles, verification 1ScreenHGSS intacte).
3. Ajoute `1Screen-Convert.exe`, `runtime/` et la source `lancer_exe.py` (GPLv3, article 6), controle le contenu et
   recrit le manifeste. Le dossier `runtime/` (bibliotheques de Python, dont `base_library.zip`) n'est pas soumis
   au controle des archives du dossier portable, mais reste controle : aucun chemin ou nom prive, aucun secret.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import construire_paquet as paquet  # noqa: E402

EXE = "1Screen-Convert"
RUNTIME = "runtime"
OWN = ("osc", "onescreen")          # importes depuis moteur/, jamais depuis l'executable

SPEC = """# genere par construire_exe.py
from PyInstaller.utils.hooks import copy_metadata
a = Analysis([{entry!r}], pathex={paths!r}, hiddenimports={hidden!r}, datas=copy_metadata("ndspy"),
             excludes=["PyInstaller", "setuptools", "pip", "unittest", "pydoc"], noarchive=False)
own = {own!r}
a.pure = [e for e in a.pure if e[0].split(".")[0] not in own]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name={name!r}, console=False, upx=False,
          contents_directory={runtime!r})
coll = COLLECT(exe, a.binaries, a.datas, name={name!r}, upx=False)
"""


def modules(engine: pathlib.Path) -> list[str]:
    """Modules du moteur livre (pour que PyInstaller trouve leurs dependances de la bibliotheque standard)."""
    out = []
    for rel in paquet._engine_files(engine):
        if rel.suffix != ".py":
            continue
        parts = list(rel.with_suffix("").parts)
        if parts[0] == "third_party":
            parts = parts[2:]                       # third_party/1screenhgss/onescreen/... -> onescreen...
        if parts[-1] == "__init__":
            parts = parts[:-1]
        if parts and parts[0] in OWN:
            out.append(".".join(parts))
    return sorted(set(out))


def freeze(engine: pathlib.Path, work: pathlib.Path) -> pathlib.Path:
    from PyInstaller.__main__ import run
    spec = work / f"{EXE}.spec"
    spec.write_text(SPEC.format(entry=str(HERE / "lancer_exe.py"), name=EXE, runtime=RUNTIME, own=OWN,
                                paths=[str(engine), str(engine / "third_party" / "1screenhgss")],
                                hidden=modules(engine)), encoding="utf-8")
    run([str(spec), "--noconfirm", "--clean", "--log-level", "WARN",
         "--distpath", str(work / "dist"), "--workpath", str(work / "build")])
    return work / "dist" / EXE


def is_runtime(rel: str) -> bool:
    return rel == f"{EXE}.exe" or rel.startswith(f"{RUNTIME}/")


def check(files: dict[str, bytes]) -> None:
    """Controle complet du dossier portable, et controle des chemins prives et des secrets pour `runtime/`."""
    paquet.check({k: v for k, v in files.items() if not is_runtime(k)})
    # marqueurs du poste seulement : la bibliotheque standard cite des chemins d'exemple (« c:/users/barney »)
    markers = [m.lower() for m in paquet.private_markers() if m not in paquet.STATIC_PRIVATE]
    for rel, data in files.items():
        if not is_runtime(rel):
            continue
        low = data.lower()
        for m in markers:
            if m.encode("utf-8") in low or m.encode("utf-16-le") in low:
                raise paquet.BuildError(f"chemin ou nom prive dans {rel}")
        secret = paquet.secret_problem(data)
        if secret:
            raise paquet.BuildError(f"secret probable ({secret}) dans {rel}")


def read(root: pathlib.Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
            and not p.relative_to(root).as_posix().startswith("donnees-locales/")}


def verify(root: pathlib.Path) -> list[str]:
    """Reverifie un dossier construit : manifeste exact, empreinte du moteur, contenu. Liste des problemes."""
    files = read(pathlib.Path(root))
    manifest = files.pop("MANIFEST-SHA256.txt", b"").decode("utf-8", "replace")
    listed = dict(reversed(line.split("  ", 1)) for line in manifest.splitlines() if "  " in line)
    problems = [f"absent : {r}" for r in sorted(set(listed) - set(files))]
    problems += [f"non liste : {r}" for r in sorted(set(files) - set(listed))]
    problems += [f"modifie : {r}" for r in sorted(r for r in listed if r in files and paquet._sha(files[r]) != listed[r])]
    try:
        info = paquet.json.loads(files["moteur/BUILD-INFO.json"])
        if info.get("moteur_sha256") != paquet._tree_sha(files):
            problems.append("empreinte du moteur differente de BUILD-INFO.json")
    except (KeyError, ValueError):
        problems.append("BUILD-INFO.json absent ou illisible")
    try:
        check(files)
    except paquet.BuildError as exc:
        problems.append(f"contenu : {exc}")
    return problems


def build(destination: pathlib.Path, engine: pathlib.Path = paquet.ENGINE) -> pathlib.Path:
    if sys.platform != "win32":
        raise paquet.BuildError("l'executable se construit sous Windows")
    root = paquet.build(destination, engine)
    with tempfile.TemporaryDirectory() as tmp:
        frozen = freeze(engine, pathlib.Path(tmp))
        leaked = [p.name for p in (frozen / RUNTIME).rglob("*") if p.is_dir() and p.name in OWN]
        if leaked:
            raise paquet.BuildError(f"module du moteur embarque dans l'executable : {leaked[0]}")
        shutil.copy2(frozen / f"{EXE}.exe", root / f"{EXE}.exe")
        shutil.copytree(frozen / RUNTIME, root / RUNTIME)
    shutil.copy2(HERE / "lancer_exe.py", root / "lancer_exe.py")
    files = read(root)
    files.pop("MANIFEST-SHA256.txt")
    check(files)
    manifest = "".join(f"{paquet._sha(files[k])}  {k}\n" for k in sorted(files))
    (root / "MANIFEST-SHA256.txt").write_bytes(manifest.encode("utf-8"))
    return root


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(__doc__)
        return 2
    root = build(pathlib.Path(args[0]))
    problems = verify(root)
    print(f"dossier : {root.name} ({len(read(root))} fichiers), conforme : {not problems}")
    for problem in problems:
        print(f"  - {problem}")
    if "--zip" in args and not problems:
        out = pathlib.Path(args[args.index("--zip") + 1])
        if out.exists():
            raise paquet.BuildError("l'archive existe deja : rien n'est ecrase")
        out.write_bytes(paquet.archive(read(root)))
        print(f"archive : {out.name} {paquet._sha(out.read_bytes())}")
    return 0 if not problems else 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    except paquet.BuildError as exc:
        print(f"Construction refusee : {exc}", file=sys.stderr)
        sys.exit(3)
