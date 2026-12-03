"""Lanceur portable V2, execute pour de vrai (cmd.exe) dans le dossier construit par la recette, SANS fenetre.

Regressions des defauts demontres sur MACRO-03 (A : code de sortie perdu par la branche py, B : interprete
pris hors du dossier, C : alias du Microsoft Store, D : programme pris dans le dossier courant), et
portabilite : Unicode et espaces, autre emplacement, sans Python, Python sans ndspy, moteur ou fichier manquant,
dossier en lecture seule, aucun acces reseau.
"""

import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import textwrap
import unittest
from unittest import mock

from osc.adapters import synthetic_demo as synth

from .support import (TempDir, WINDOWS, base_python, build_package, fake_python, launch, ordinary_env,
                      venv_cfg, write_denied)


@unittest.skipUnless(WINDOWS and venv_cfg() is not None, "lanceur Windows et environnement virtuel requis")
class Launcher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TempDir("Mes programmes é 漢字")
        cls.pkg = build_package(cls.tmp.root / "a b")
        cls.cmd = cls.pkg / "1Screen-Convert.cmd"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def env(self, path_dirs=(), **extra):
        return ordinary_env(path_dirs, **extra)

    def with_python(self, **extra):
        return self.env(OSC_PYTHON=sys.executable, **extra)

    def fresh_dir(self, name):
        d = self.tmp.root / name
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        return d

    # ------------------------------------------------------------------ fonctionnement
    def test_the_diagnostic_passes_in_a_unicode_folder_with_spaces(self):
        code, text = launch(self.pkg / "Diagnostic-1Screen-Convert.cmd", (), self.with_python(), self.pkg)
        self.assertEqual(code, 0, text)
        self.assertIn("OSC-V2-1-RC4", text)
        self.assertIn("[OK] Dossier de donnees", text)
        self.assertNotIn("ECHEC", text)

    def test_the_diagnostic_leaves_nothing_behind(self):
        copy = self.fresh_dir("diag-propre") / "1Screen-Convert-V2"
        shutil.copytree(self.pkg, copy)
        before = sorted(p.relative_to(copy).as_posix() for p in copy.rglob("*"))
        code, text = launch(copy / "Diagnostic-1Screen-Convert.cmd", (), self.with_python(), copy)
        self.assertEqual(code, 0, text)
        self.assertEqual(sorted(p.relative_to(copy).as_posix() for p in copy.rglob("*")), before)

    def test_the_version(self):
        code, text = launch(self.cmd, ("--version",), self.with_python(), self.pkg)
        self.assertEqual(code, 0, text)
        self.assertIn("2.1.0-rc.4", text)

    def test_it_works_from_another_folder_and_another_current_directory(self):
        elsewhere = self.fresh_dir("autre emplacement é") / "copie"
        shutil.copytree(self.pkg, elsewhere)
        cwd = self.fresh_dir("ailleurs")
        code, text = launch(elsewhere / "1Screen-Convert.cmd", ("--diagnostic",), self.with_python(), cwd)
        self.assertEqual(code, 0, text)

    def test_an_unknown_rom_is_refused_and_nothing_is_written(self):
        work = self.fresh_dir("refus")
        rom = work / "fixture é.nds"
        rom.write_bytes(synth.build_fixture())
        out = work / "sorties"
        out.mkdir()
        code, text = launch(self.cmd, ("--convertir", rom, "--dossier", out), self.with_python(), work)
        self.assertEqual(code, 2, text)
        self.assertIn("pas reconnu", text)
        self.assertEqual(list(out.iterdir()), [])

    # ------------------------------------------------------------------ defauts A a D de MACRO-03
    def test_a_the_exit_code_survives_the_py_launcher_branch(self):
        fakebin = self.fresh_dir("fakebin-py")
        fake_python(fakebin, "py.exe")          # refuse l'option -3.12 : code 2
        code, text = launch(self.cmd, ("--diagnostic",), self.env([fakebin]), self.pkg)
        self.assertEqual(code, 2, text)

    def test_a_the_exit_code_survives_the_python_branch(self):
        fakebin = self.fresh_dir("fakebin-python")
        fake_python(fakebin, "python.exe")      # Python de base, sans ndspy
        code, text = launch(self.cmd, ("--convertir", "x.nds", "--dossier", "."), self.env([fakebin]), self.pkg)
        self.assertEqual(code, 9, text)
        self.assertIn("Dependance manquante : ndspy", text)

    def test_b_no_interpreter_is_taken_outside_the_folder(self):
        root = self.fresh_dir("b-racine")
        nested = root / "p1" / "p2"
        shutil.copytree(self.pkg, nested / "1Screen-Convert-V2")
        # Emplacement exact que le lanceur MACRO-03 essayait : ..\..\..\..\env\py312\Scripts\python.exe
        planted = fake_python(root / "env" / "py312" / "Scripts")
        shutil.move(str(planted.parent / "pyvenv.cfg"), str(planted.parent.parent / "pyvenv.cfg"))
        code, text = launch(nested / "1Screen-Convert-V2" / "1Screen-Convert.cmd", ("--diagnostic",), self.env(), root)
        self.assertEqual(code, 9, text)
        self.assertIn("Python 3.12 introuvable", text)
        self.assertNotIn("[OK] Python", text)

    def test_c_the_store_alias_location_is_skipped(self):
        apps = self.fresh_dir("c") / "Microsoft" / "WindowsApps"
        fake_python(apps, "python.exe")
        code, text = launch(self.cmd, ("--diagnostic",), self.env([apps]), self.pkg)
        self.assertEqual(code, 9, text)
        self.assertNotIn("[OK] Python", text)

    def test_d_the_current_folder_is_never_searched(self):
        # Controle STATIQUE (reprise MACRO-04 : aucun script place dans le dossier courant n'est execute par
        # les tests). La recherche dans le dossier courant est desactivee AVANT toute commande externe, et les
        # commandes systeme sont appelees par leur chemin complet.
        lines = [l.strip() for l in (self.pkg / "1Screen-Convert.cmd").read_text(encoding="ascii").splitlines()
                 if l.strip() and not l.lower().startswith(("rem", "@echo"))]
        self.assertEqual(lines[:2], ["setlocal", 'set "NoDefaultCurrentDirectoryInExePath=1"'])
        for line in lines:
            for tool in ("chcp", "where", "findstr", "icacls"):
                if tool in line.lower():
                    self.assertIn(f"%SystemRoot%\\System32\\{tool}", line)

    def test_d_a_current_folder_with_unicode_and_spaces_is_fine(self):
        cwd = self.fresh_dir("dossier courant é 漢字")
        code, text = launch(self.cmd, ("--diagnostic",), self.with_python(), cwd)
        self.assertEqual(code, 0, text)

    # ------------------------------------------------------------------ environnement incomplet
    def test_without_any_python_the_message_is_clear(self):
        code, text = launch(self.cmd, ("--diagnostic",), self.env(), self.pkg)
        self.assertEqual(code, 9, text)
        self.assertIn("Python 3.12 introuvable", text)

    @unittest.skipUnless(base_python() is not None, "Python de base introuvable")
    def test_a_python_without_ndspy_is_diagnosed_and_refused(self):
        env = self.env(OSC_PYTHON=base_python())
        code, text = launch(self.cmd, ("--diagnostic",), env, self.pkg)
        self.assertEqual(code, 1, text)
        self.assertIn("[ECHEC] Bibliotheque ndspy", text)
        code, text = launch(self.cmd, ("--convertir", "x.nds", "--dossier", "."), env, self.pkg)
        self.assertEqual(code, 9, text)
        self.assertIn("Dependance manquante : ndspy", text)

    def test_a_missing_engine_is_reported(self):
        copy = self.fresh_dir("sans-moteur") / "1Screen-Convert-V2"
        shutil.copytree(self.pkg, copy, ignore=shutil.ignore_patterns("moteur"))
        code, text = launch(copy / "1Screen-Convert.cmd", ("--diagnostic",), self.with_python(), copy)
        self.assertEqual(code, 9, text)
        self.assertIn("Moteur introuvable", text)

    def test_an_altered_component_is_diagnosed(self):
        copy = self.fresh_dir("composant-altere") / "1Screen-Convert-V2"
        shutil.copytree(self.pkg, copy)
        (copy / "moteur" / "third_party" / "1screenhgss" / "onescreen" / "payload" / "hook.bin").unlink()
        code, text = launch(copy / "Diagnostic-1Screen-Convert.cmd", (), self.with_python(), copy)
        self.assertEqual(code, 1, text)
        self.assertIn("[ECHEC] Copie de 1ScreenHGSS : VENDOR_ALTERED", text)

    def test_a_read_only_install_folder_is_diagnosed(self):
        copy = self.fresh_dir("lecture-seule") / "1Screen-Convert-V2"
        shutil.copytree(self.pkg, copy)
        with write_denied(copy):
            code, text = launch(copy / "Diagnostic-1Screen-Convert.cmd", (), self.with_python(), copy)
        self.assertEqual(code, 1, text)
        self.assertIn("[ECHEC] Dossier de donnees : REPORTS_UNWRITABLE", text)

    # ------------------------------------------------------------------ reseau et processus
    def test_the_packaged_app_opens_no_socket_and_starts_no_process(self):
        work = self.fresh_dir("audit")
        rom = work / "fixture.nds"
        rom.write_bytes(synth.build_fixture())
        (work / "sorties").mkdir()
        wrapper = work / "audit.py"
        wrapper.write_text(textwrap.dedent('''
            import json, runpy, sys
            events = []
            WATCH = ("socket.", "urllib.", "http.", "ftplib.", "smtplib.", "subprocess.", "os.system", "os.exec",
                     "os.spawn", "os.startfile", "webbrowser.")
            def hook(name, args):
                if name.startswith(WATCH):
                    events.append(name)
                    if name.startswith(("socket.", "urllib.", "http.")):
                        raise PermissionError("reseau interdit par le test")
            sys.addaudithook(hook)
            target, out, *argv = sys.argv[1:]
            sys.argv = [target, *argv]
            try:
                runpy.run_path(target, run_name="__main__")
                code = 0
            except SystemExit as exc:
                code = exc.code
            open(out, "w", encoding="utf-8").write(json.dumps({"code": code, "events": events}))
            '''), encoding="utf-8")
        results = {}
        for label, args in (("diagnostic", ["--diagnostic"]),
                            ("conversion", ["--convertir", str(rom), "--dossier", str(work / "sorties")])):
            out = work / f"{label}.json"
            subprocess.run([sys.executable, "-B", "-I", str(wrapper), str(self.pkg / "lancer.py"), str(out), *args],
                           capture_output=True, env=self.env(), cwd=self.pkg, timeout=600)
            results[label] = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(results["diagnostic"], {"code": 0, "events": []})
        self.assertEqual(results["conversion"], {"code": 2, "events": []})

    # ------------------------------------------------------------------ rc.5 : la fenetre ne se ferme plus aussitot
    def test_errors_wait_for_a_key_unless_disabled(self):
        text = (self.pkg / "1Screen-Convert.cmd").read_text(encoding="ascii").splitlines()
        self.assertEqual(text[-2:], ["if errorlevel 1 if not defined OSC_NO_PAUSE pause", "exit /b %ERRORLEVEL%"])
        self.assertLess(text.index("if not defined OSC_NO_PAUSE pause"), text.index("exit /b 9"))
        diag = (self.pkg / "Diagnostic-1Screen-Convert.cmd").read_text(encoding="ascii").splitlines()
        self.assertEqual(diag[-2:], ["if defined OSC_PAUSE_FIN pause", "exit /b %ERRORLEVEL%"])

    def test_the_pause_keeps_the_exit_code(self):
        env = {k: v for k, v in self.env().items() if k != "OSC_NO_PAUSE"}
        for script, expected in (("1Screen-Convert.cmd", 9), ("Diagnostic-1Screen-Convert.cmd", 9)):
            with self.subTest(script=script):
                p = subprocess.run(f'cmd /d /c ""{self.pkg / script}" --diagnostic"', capture_output=True, env=env,
                                   cwd=self.pkg, stdin=subprocess.DEVNULL, timeout=300)
                self.assertEqual(p.returncode, expected)
                self.assertIn("Python 3.12 or later was not found", p.stdout.decode("utf-8", "replace"))

    def test_a_newer_python_from_the_py_launcher_is_accepted(self):
        lines = (self.pkg / "1Screen-Convert.cmd").read_text(encoding="ascii").splitlines()
        self.assertLess(lines.index('py -3.12 -B -I "%OSC_DIR%lancer.py" %*'), lines.index(
            'py -3 -B -I "%OSC_DIR%lancer.py" %*'))

    # ------------------------------------------------------------------ texte du lanceur
    def test_the_launcher_text(self):
        raw = (self.pkg / "1Screen-Convert.cmd").read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))         # fins de ligne Windows
        text = raw.decode("ascii")
        for word in ("setx", "reg add", "PATH=", "pip install", "curl", "Invoke-WebRequest", "..\\",
                     "osc-private", "env\\py312", "\\Users\\"):
            self.assertNotIn(word, text)
        import re
        self.assertIsNone(re.search(r"(?<![A-Za-z0-9_%])[A-Za-z]:\\", text))      # aucun chemin absolu
        lines = [l for l in text.splitlines() if l and not l.lower().startswith(("rem", "@echo"))]
        self.assertEqual(lines[0], "setlocal")
        self.assertEqual(lines[1], 'set "NoDefaultCurrentDirectoryInExePath=1"')
        for line in text.splitlines():
            if "%ERRORLEVEL%" in line:
                self.assertEqual(line.strip(), "exit /b %ERRORLEVEL%")
        self.assertIn("exit /b 9", text)
        self.assertNotIn("(\r\n", text)                               # aucun bloc entre parentheses


if __name__ == "__main__":
    unittest.main()


class LancerUnit(unittest.TestCase):
    """lancer.py en processus, par mocks : version de Python, moteur absent, dependance absente (code 9)."""

    def setUp(self):
        import importlib.util
        from .support import ENGINE
        spec = importlib.util.spec_from_file_location("lancer_v2", ENGINE / "portable" / "lancer.py")
        self.lancer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.lancer)
        self.err = mock.patch("sys.stderr", io.StringIO())
        self.stderr = self.err.start()
        self.addCleanup(self.err.stop)

    def test_an_old_python_gets_a_clear_message(self):
        with mock.patch.object(self.lancer.sys, "version_info", (3, 11, 9)):
            self.assertEqual(self.lancer.main(["--diagnostic"]), 9)
        self.assertIn("Python 3.12 est exige", self.stderr.getvalue())

    def test_a_missing_engine_gets_a_clear_message(self):
        with mock.patch.object(self.lancer, "engine_root", return_value=None):
            self.assertEqual(self.lancer.main(["--diagnostic"]), 9)
        self.assertIn("Moteur introuvable", self.stderr.getvalue())

    def test_a_missing_dependency_stops_before_the_app(self):
        with mock.patch.object(self.lancer, "missing_dependency", return_value="ndspy 4.2.0"):
            self.assertEqual(self.lancer.main(["--convertir", "x.nds", "--dossier", "."]), 9)
        self.assertIn("Dependance manquante : ndspy", self.stderr.getvalue())

    # ------------------------------------------------------------------ rc.5 : installation moins technique
    def test_the_missing_dependency_message_gives_the_exact_command(self):
        with mock.patch.object(self.lancer, "missing_dependency", return_value="ndspy 4.2.0"):
            self.lancer.main(["--convertir", "x.nds", "--dossier", "."])
        text = self.stderr.getvalue()
        self.assertIn("Missing dependency: ndspy 4.2.0", text)
        self.assertIn(f'"{sys.executable}" -m pip install ndspy==4.2.0', text)

    def test_a_wrong_ndspy_version_is_reported_early(self):
        with mock.patch.object(self.lancer, "ndspy_version", return_value="4.1.0"):
            self.assertEqual(self.lancer.missing_dependency(["--convertir"]), "ndspy 4.2.0 (version 4.1.0 trouvee)")
        with mock.patch.object(self.lancer, "ndspy_version", return_value="4.2.0"):
            self.assertIsNone(self.lancer.missing_dependency(["--convertir"]))

    def test_a_user_site_ndspy_is_found_despite_isolated_mode(self):
        import site
        import tempfile
        with tempfile.TemporaryDirectory() as user:
            with mock.patch.object(site, "getusersitepackages", return_value=user),                     mock.patch.object(self.lancer.sys, "path", list(sys.path)):
                self.assertFalse(self.lancer.user_site_fallback())          # dossier sans ndspy : rien n'est ajoute
                (pathlib.Path(user) / "ndspy").mkdir()
                (pathlib.Path(user) / "ndspy" / "__init__.py").write_text("", encoding="utf-8")
                self.assertTrue(self.lancer.user_site_fallback())
                self.assertEqual(self.lancer.sys.path[-1], user)            # ajoute EN DERNIER

    def test_the_diagnostic_is_never_stopped_by_a_dependency(self):
        with mock.patch.object(self.lancer, "missing_dependency", side_effect=AssertionError("non")), \
                mock.patch.dict("sys.modules", {}), mock.patch("sys.stdout", io.StringIO()):
            self.assertIn(self.lancer.main(["--version"]), (0,))
