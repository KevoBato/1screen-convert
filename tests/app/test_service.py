"""Orchestration commune : parcours, refus clairs, destination sure, progression reelle, atomicite."""

import ast
import pathlib
import socket
import sys
import threading
import unittest
from unittest import mock

from osc import pipeline, report, service
from osc.adapters import synthetic_demo as synth
from osc.errors import Refusal
from osc.registry import Registry

from .support import AppCase, sha, synthetic_registry

PINNED = {"synth-beta": "9cac27954cfe3a633f9939f0cac6ca2cf7aa527c937d0ead013d32b2202cc35c",
          "synthetique-base": "b3d315bbed1106f36987149a7b629e734306a1b58deb804d3899e8c9fda17a4f"}


class Inspection(AppCase):
    def test_the_shipped_catalogue_refuses_the_fixture_clearly(self):
        found = service.inspect(self.rom)
        self.assertFalse(found.supported)
        self.assertEqual(found.code, "GAME_UNKNOWN")
        self.assertIn("pas reconnu", found.explanation)
        self.assertEqual(found.outputs, ())

    def test_a_synthetic_profile_is_never_offered_by_default(self):
        found = service.inspect(self.rom, synthetic_registry())
        self.assertFalse(found.supported)
        self.assertEqual(found.outputs, ())

    def test_with_the_test_switch_the_outputs_are_listed(self):
        found = service.inspect(self.rom, synthetic_registry(), include_synthetic=True)
        self.assertTrue(found.supported)
        self.assertEqual([o.name for o in found.outputs], ["synthetique-base", "synth-beta", "synth-resident"])
        self.assertTrue(all(o.experimental for o in found.outputs))
        self.assertFalse(any(o.name.startswith("LAB-") for o in found.outputs))

    def test_rom_texts_are_only_displayed(self):
        self.assertEqual(service.display_text("A\x1b[2J\nB\tC"), "A?[2J?B?C")
        self.assertEqual(len(service.display_text("x" * 500)), 64)
        name = service.suggest_name(pathlib.Path("../..\\mauvais nom;rm -rf.nds"), "crossover-x7")
        self.assertNotIn("/", name)
        self.assertNotIn("\\", name)
        self.assertNotIn(" ", name)
        self.assertTrue(name.endswith("-crossover-x7.nds"))

    def test_every_refusal_code_has_an_explanation(self):
        for code in ("GAME_UNKNOWN", "ROM_UNKNOWN", "ROM_ALREADY_PATCHED", "NOT_A_ROM", "INPUT_UNREADABLE",
                     "OUTPUT_EXISTS", "OUTPUT_IS_INPUT", "INTERRUPTED", "IO_ERROR", "EXPERIMENTAL_NOT_CONFIRMED",
                     "ADAPTER_GAME_MISMATCH", "STAGE_TRACE_INVALID", "OUTPUT_MISMATCH", "VERIFY_FAILED"):
            self.assertNotEqual(service.explain(code), service.explain("__inconnu__"), code)

    def test_a_file_that_is_not_a_rom_is_refused(self):
        bad = self.src_dir / "notes.nds"
        bad.write_bytes(b"pas une rom")
        with self.assertRaises(Refusal) as e:
            service.inspect(bad)
        self.assertEqual(e.exception.code, "NOT_A_ROM")

    @unittest.skipUnless(sys.platform == "win32", "verrou Windows")
    def test_a_locked_rom_is_refused_without_change(self):
        import msvcrt
        handle = open(self.rom, "r+b")
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1024)
            with self.assertRaises(Refusal) as e:
                service.inspect(self.rom)
            self.assertEqual(e.exception.code, "INPUT_UNREADABLE")
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1024)
            handle.close()
        self.assertOriginalsIntact()


class Destination(AppCase):
    def refused(self, name, code, directory=None):
        with self.assertRaises(Refusal) as e:
            service.check_destination(directory or self.dest, name, self.rom)
        self.assertEqual(e.exception.code, code, name)

    def test_unsafe_names_are_refused(self):
        for name in ("../x.nds", "..\\x.nds", "a/b.nds", "a\\b.nds", "..", "C:x.nds", "x?.nds", "x*.nds",
                     "x\x00.nds", "x\n.nds", " x.nds", "x.nds ", "x.nds.", "CON.nds", "nul.nds", "LPT1.nds",
                     "com9.x.nds", "", "x" * 121 + ".nds", "a..b.nds"):
            self.refused(name, "NAME_INVALID")

    def test_only_nds_outputs(self):
        for name in ("x.sav", "x.nds.txt", "x", ".nds", "x.dsv"):
            self.refused(name, "NAME_EXTENSION" if name != ".nds" else "NAME_EXTENSION")

    def test_the_destination_must_be_an_existing_folder(self):
        self.refused("x.nds", "DEST_MISSING", self.tmp / "absent")
        self.refused("x.nds", "DEST_NOT_A_DIRECTORY", self.rom)

    def test_never_the_input_never_an_existing_file(self):
        self.refused(self.rom.name, "OUTPUT_IS_INPUT", self.src_dir)
        (self.dest / "deja.nds").write_bytes(b"x")
        self.refused("deja.nds", "OUTPUT_EXISTS")

    def test_spaces_and_unicode_are_fine(self):
        target = service.check_destination(self.dest, "Ma sortie é 漢字.nds", self.rom)
        self.assertEqual(target.parent, self.dest)


class Conversion(AppCase):
    def setUp(self):
        super().setUp()
        self.inspection = service.inspect(self.rom, synthetic_registry(), include_synthetic=True)

    def run_it(self, output="synth-beta", name="sortie.nds", confirmed=True, **kw):
        return service.run(self.inspection, output, self.dest, name, experimental_confirmed=confirmed,
                           registry=synthetic_registry(), reports_root=self.reports, **kw)

    def test_a_conversion_is_published_verified_and_reported(self):
        seen = []
        result = self.run_it(listener=lambda c, s, d: seen.append((c, s)))
        self.assertTrue(result.ok and result.verified)
        self.assertEqual(result.output_sha256, PINNED["synth-beta"])
        self.assertEqual(sha(result.output_path), PINNED["synth-beta"])
        self.assertEqual(self.nds_in_dest(), ["sortie.nds"])
        self.assertTrue(result.report_path.is_file())
        self.assertEqual([t["stage"] for t in result.trace], ["fixture_check", "tag"])
        self.assertOriginalsIntact()
        order = [c for c, _s in seen if c in service.STEP_LABELS]
        self.assertEqual(order, [name for name, _l in service.STEPS])

    def test_the_progress_steps_are_the_real_pipeline_checks(self):
        result = self.run_it()
        checks = [c["check"] for c in result.checks]
        self.assertEqual(checks, [n for n, _l in service.STEPS if n != "transform"])

    def test_same_bytes_and_same_checks_as_the_engine_alone(self):
        result = self.run_it()
        job = pipeline.Conversion(input_path=self.rom, output_path=self.dest / "moteur.nds")
        pipeline.convert(job, synthetic_registry(), output_root=self.dest, allow_experimental=True,
                         variant="synth-beta")
        self.assertEqual(sha(job.output_path), sha(result.output_path))
        self.assertEqual([c["check"] for c in job.checks], [c["check"] for c in result.checks])

    def test_an_experimental_output_needs_explicit_confirmation(self):
        result = self.run_it(confirmed=False)
        self.assertEqual(result.code, "EXPERIMENTAL_NOT_CONFIRMED")
        self.assertEqual(self.nds_in_dest(), [])

    def test_lab_candidates_cannot_be_requested(self):
        for name in ("LAB-M01-GUARD", "LAB-M01-MON", "crossover-x9"):
            result = self.run_it(output=name)
            self.assertEqual(result.code, "OUTPUT_NOT_OFFERED", name)
        self.assertEqual(self.nds_in_dest(), [])

    def test_an_unsupported_rom_cannot_be_converted(self):
        refused = service.inspect(self.rom)
        result = service.run(refused, "synth-beta", self.dest, "x.nds", experimental_confirmed=True,
                             reports_root=self.reports)
        self.assertEqual(result.code, "GAME_UNKNOWN")
        self.assertEqual(self.nds_in_dest(), [])

    def test_an_interruption_at_any_step_publishes_nothing(self):
        for step, _label in service.STEPS:
            with self.subTest(step=step):
                cancel = threading.Event()

                def listener(check, state, detail, step=step):
                    if check == step:
                        cancel.set()
                result = self.run_it(name=f"{step}.nds", listener=listener, cancel=cancel)
                self.assertEqual(result.code, "INTERRUPTED")
                self.assertIsNone(result.output_path)
                self.assertEqual(self.nds_in_dest(), [])
                self.assertTrue(result.report_path.is_file())
        self.assertOriginalsIntact()

    def test_an_unwritable_destination_publishes_nothing(self):
        real_open = pathlib.Path.open

        def deny(path, mode="r", *a, **k):
            if "x" in mode and path.name.endswith(".tmp"):
                raise PermissionError(13, "acces refuse")
            return real_open(path, mode, *a, **k)
        with mock.patch.object(pathlib.Path, "open", deny):
            result = self.run_it()
        self.assertEqual(result.code, "IO_ERROR")
        self.assertEqual(self.nds_in_dest(), [])

    def test_only_this_conversions_temporary_files_are_removed(self):
        foreign_same = self.dest / f".sortie.nds.{'a' * 32}.tmp"
        foreign_other = self.dest / f".autre.nds.{'b' * 32}.tmp"
        mine = self.dest / f".sortie.nds.{'c' * 32}.tmp"
        foreign_same.write_bytes(b"avant")
        foreign_other.write_bytes(b"autre")

        concurrent = self.dest / f".autre.nds.{'d' * 32}.tmp"     # une AUTRE conversion, pendant la notre

        def crash(data, target, check):
            mine.write_bytes(b"orphelin")
            concurrent.write_bytes(b"en cours ailleurs")
            raise OSError(5, "panne simulee")
        with mock.patch.object(pipeline, "publish", crash):
            result = self.run_it()
        self.assertEqual(result.code, "IO_ERROR")
        self.assertEqual(result.cleaned, [mine.name])
        self.assertFalse(mine.exists())
        self.assertTrue(foreign_same.exists() and foreign_other.exists() and concurrent.exists())

    def test_a_lost_report_cancels_the_conversion(self):
        with mock.patch.object(report, "write", side_effect=OSError(28, "disque plein")):
            result = self.run_it()
        self.assertEqual(result.code, "REPORT_FAILED")
        self.assertEqual(self.nds_in_dest(), [])

    def test_a_failed_final_verification_withdraws_the_output(self):
        with mock.patch.object(service, "_sha256", return_value="0" * 64):
            result = self.run_it()
        self.assertEqual(result.code, "VERIFY_FAILED")
        self.assertEqual(self.nds_in_dest(), [])

    def test_no_network_is_needed(self):
        def forbidden(*a, **k):
            raise AssertionError("acces reseau")
        with mock.patch.object(socket, "socket", forbidden), \
                mock.patch.object(socket, "create_connection", forbidden):
            result = self.run_it()
        self.assertTrue(result.ok)


class Sources(unittest.TestCase):
    def test_no_network_or_process_module_in_the_app(self):
        root = pathlib.Path(service.__file__).parent
        files = [root / "service.py", *sorted((root / "app").glob("*.py"))]
        banned = {"socket", "urllib", "http", "ftplib", "subprocess", "smtplib", "ssl", "webbrowser"}
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                for name in names:
                    self.assertNotIn(name.split(".")[0], banned, f"{path.name} : {name}")
            self.assertNotIn("eval(", path.read_text(encoding="utf-8"), path.name)
            self.assertNotIn("exec(", path.read_text(encoding="utf-8"), path.name)

    def test_no_switch_bypasses_a_check(self):
        import inspect as pyinspect
        params = set(pyinspect.signature(service.run).parameters) | set(pyinspect.signature(service.inspect).parameters)
        for word in ("force", "skip", "ignore", "unsafe", "bypass", "overwrite", "no_check"):
            self.assertFalse(any(word in p for p in params), word)


if __name__ == "__main__":
    unittest.main()
