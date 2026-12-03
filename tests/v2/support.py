"""Outils des tests de la candidate V2 (MACRO-04) : dossier portable construit par la recette, interpretes
factices, environnement d'un poste ordinaire, refus d'ecriture par ACL, lancement reel par cmd.exe.

Rien n'est installe : un interprete factice est une copie du lanceur de l'environnement virtuel de la suite
(son python.exe) accompagnee d'un pyvenv.cfg qui designe le Python de base (sans ndspy). Chaque processus
recoit un PATH explicite. L'alias Microsoft Store du poste n'est jamais execute.
"""

from __future__ import annotations

import contextlib
import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ENGINE = pathlib.Path(__file__).resolve().parents[2]
SYS32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
EVERYONE = "*S-1-1-0"
WINDOWS = sys.platform == "win32"


def builder():
    spec = importlib.util.spec_from_file_location("construire_paquet", ENGINE / "portable" / "construire_paquet.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_package(parent: pathlib.Path) -> pathlib.Path:
    return builder().build(parent)


def venv_cfg() -> pathlib.Path | None:
    cfg = pathlib.Path(sys.executable).resolve().parent.parent / "pyvenv.cfg"
    return cfg if cfg.is_file() else None


def base_python() -> pathlib.Path | None:
    """Le Python de base de l'environnement virtuel de la suite (sans ndspy), ou None."""
    cfg = venv_cfg()
    if cfg is None:
        return None
    for line in cfg.read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "home":
            exe = pathlib.Path(value.strip()) / "python.exe"
            return exe if exe.is_file() else None
    return None


def fake_python(directory: pathlib.Path, name: str = "python.exe") -> pathlib.Path:
    """Copie du lanceur de venv + pyvenv.cfg : execute le Python de base, sans ndspy."""
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copy2(sys.executable, directory / name)
    shutil.copy2(venv_cfg(), directory / "pyvenv.cfg")
    return directory / name


def ordinary_env(path_dirs=(), **extra) -> dict:
    """Environnement d'un poste ordinaire : PATH explicite (System32 + dossiers du test), sans OSC_PYTHON ni
    NoDefaultCurrentDirectoryInExePath (que la session de travail definit, pas un Windows par defaut)."""
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in ("OSC_PYTHON", "PATH", "NODEFAULTCURRENTDIRECTORYINEXEPATH", "OSC_DATA_DIR")}
    env["PATH"] = ";".join([*map(str, path_dirs), SYS32])
    env["PYTHONIOENCODING"] = "utf-8"
    env["OSC_NO_PAUSE"] = "1"            # rc.5 : les lanceurs attendent une touche en cas d'erreur, pas en test
    env.update({k: str(v) for k, v in extra.items()})
    return env


def launch(script: pathlib.Path, args=(), env=None, cwd=None, timeout=900) -> tuple[int, str]:
    line = f'"{script}"' + "".join(f' "{a}"' for a in args)
    p = subprocess.run(f'cmd /d /c "{line}"', capture_output=True, env=env, cwd=cwd, timeout=timeout,
                       stdin=subprocess.DEVNULL)          # rc.5 : une pause oubliee ne bloque jamais la suite
    return p.returncode, p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")


@contextlib.contextmanager
def write_denied(path: pathlib.Path, rights: str = "WD,AD,WEA,WA"):
    """Refus d'ecriture (ACL) sur un dossier du test, retire a la sortie. rights="W" le rend aussi illisible."""
    subprocess.run(["icacls", str(path), "/deny", f"{EVERYONE}:(OI)(CI)({rights})"], capture_output=True,
                   check=True)
    try:
        yield path
    finally:
        subprocess.run(["icacls", str(path), "/remove:d", EVERYONE], capture_output=True, check=True)


class TempDir:
    """Dossier jetable au nom avec espaces et Unicode."""

    def __init__(self, label: str = "Dossier é 漢字 V2"):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name) / label
        self.root.mkdir()

    def cleanup(self):
        self._tmp.cleanup()
