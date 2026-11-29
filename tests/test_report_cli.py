import io
import json
import pathlib
import platform
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from osc import __version__, adapters, cli, pipeline, provenance, report
from osc.errors import EngineFailure, Refusal, RegistryError
from osc.registry import Registry
from tests.fixtures import (FakeAdapter, make_profile, make_registry, make_rom,
                            patched_arm9, sha256)

REAL_LOAD = Registry.load


class Reports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        self.rom = make_rom()
        self.out = make_rom(arm9=b"\x77" * 0x1000)
        self.input = self.tmp / "in.nds"
        self.input.write_bytes(self.rom)
        adapters.register("fake", lambda: FakeAdapter(self.out, log=("ligne",)))
        self.addCleanup(adapters.unregister, "fake")
        self.registry = make_registry(make_profile(self.rom, self.out))
        self.root = self.tmp / "out"

    def converted(self):
        job = pipeline.Conversion(self.input, self.root / "x.nds")
        pipeline.convert(job, self.registry, output_root=self.root)
        return report.build(job, report.CONVERTED)

    def test_success_report_has_the_facts(self):
        document = self.converted()
        self.assertEqual(document["outcome"], report.CONVERTED)
        self.assertEqual(document["input"]["identity"]["sha256"], sha256(self.rom))
        self.assertEqual(document["output"]["identity"]["sha256"], sha256(self.out))
        self.assertEqual(document["profile"]["limitations"], ["Factice."])
        self.assertEqual(document["compatibility"]["status"], "PARTIALLY_SUPPORTED")
        self.assertEqual(document["patch_log"], ["ligne"])
        self.assertEqual(document["ui_notice"],
                         "Interface inconnue : esthetique NOT_VALIDATED, qualification technique "
                         "NOT_QUALIFIED. Validation globale du produit : NO.")

    def test_report_never_claims_dod_validation(self):
        text = json.dumps(self.converted())
        self.assertNotIn("DOD_VALIDATED", text)

    def test_refusal_report(self):
        job = pipeline.Conversion(self.input, self.root / "x.nds")
        document = report.from_error(job, Refusal("ROM_UNKNOWN", "Inconnue."))
        self.assertEqual((document["outcome"], document["code"]),
                         (report.REFUSED, "ROM_UNKNOWN"))
        self.assertIsNone(document["output"])

    def test_failure_keeps_diagnostic_hashes(self):
        job = pipeline.Conversion(self.input, self.root / "x.nds")
        error = EngineFailure("OUTPUT_MISMATCH", "Ecart.", expected="a", actual="b")
        document = report.from_error(job, error)
        self.assertEqual(document["outcome"], report.FAILED)
        self.assertEqual(document["details"], {"expected": "a", "actual": "b"})

    def test_reports_are_never_overwritten(self):
        document = self.converted()
        reports = self.tmp / "reports"
        first = report.write(document, reports)
        second = report.write(document, reports)
        self.assertNotEqual(first, second)
        self.assertEqual(len(list(reports.glob("*.json"))), 2)
        self.assertEqual(len(list(reports.glob("*.txt"))), 2)

    def test_report_holds_no_rom_bytes(self):
        path = report.write(self.converted(), self.tmp / "reports")
        self.assertLess(path.stat().st_size, 8192)

    def test_text_rendering_handles_a_bare_refusal(self):
        job = pipeline.Conversion(self.input, self.root / "x.nds")
        text = report.render_text(report.from_error(job, Refusal("X", "Motif.")))
        self.assertIn("REFUSED", text)
        self.assertIn("Motif.", text)

    def test_success_report_states_the_output(self):
        document = self.converted()
        self.assertEqual(document["output"]["state"], pipeline.OUTPUT_PUBLISHED)
        self.assertIn(f"[{pipeline.OUTPUT_PUBLISHED}]", report.render_text(document))

    def test_failed_report_never_describes_a_delivered_output(self):
        job = pipeline.Conversion(self.input, self.root / "x.nds")
        pipeline.convert(job, self.registry, output_root=self.root)
        pipeline.withdraw(job)
        document = report.from_error(job, EngineFailure("X", "Echec tardif."))
        self.assertEqual(document["outcome"], report.FAILED)
        self.assertEqual(document["output"]["state"], pipeline.OUTPUT_REMOVED)
        self.assertIsNone(document["output"]["identity"])
        self.assertIn(f"[{pipeline.OUTPUT_REMOVED}]", report.render_text(document))

    def test_report_holds_no_private_path(self):
        document = self.converted()
        path = report.write(document, self.tmp / "reports")
        for text in (path.read_text(encoding="utf-8"),
                     path.with_suffix(".txt").read_text(encoding="utf-8")):
            self.assertNotIn(self.tmp.parent.name, text)
            self.assertNotIn(self.tmp.name, text)
        self.assertEqual(document["input"], {"name": "in.nds",
                                             "identity": document["input"]["identity"]})

    def test_report_holds_no_payload_of_the_rom(self):
        secret = b"CONTENU-PRIVE-DE-LA-ROM"
        rom = make_rom(arm9=secret + b"\x10" * 0x1000, title=b"ROM TEST")
        self.input.write_bytes(rom)
        registry = make_registry(make_profile(rom, self.out))
        job = pipeline.Conversion(self.input, self.root / "x.nds")
        pipeline.convert(job, registry, output_root=self.root)
        path = report.write(report.build(job, report.CONVERTED), self.tmp / "reports")
        for name in (path, path.with_suffix(".txt")):
            content = name.read_bytes()
            self.assertNotIn(secret, content)
            self.assertNotIn(secret.hex().encode(), content)

    def test_refusal_message_holds_no_private_path(self):
        target = self.tmp / "out" / "x.nds"
        target.parent.mkdir()
        target.write_bytes(b"deja la")
        job = pipeline.Conversion(self.input, target)
        with self.assertRaises(Refusal) as caught:
            pipeline.convert(job, self.registry, output_root=self.root)
        self.assertNotIn(self.tmp.name, json.dumps(report.from_error(job, caught.exception)))

    def test_no_lone_json_when_the_text_cannot_be_written(self):
        real = pathlib.Path.open

        def refuse_text(path, *args, **kwargs):
            if path.suffix == ".txt":
                raise OSError(28, "Plus de place")
            return real(path, *args, **kwargs)
        reports = self.tmp / "reports"
        with mock.patch("pathlib.Path.open", refuse_text):
            with self.assertRaises(OSError):
                report.write(self.converted(), reports)
        self.assertEqual(list(reports.iterdir()), [])

    def test_unrenderable_report_creates_nothing(self):
        document = self.converted()
        document["profile"]["validations"] = [{"id": "sans autre cle"}]
        reports = self.tmp / "reports"
        with self.assertRaises(KeyError):
            report.write(document, reports)
        self.assertFalse(reports.exists())

    def test_orphan_text_file_is_not_overwritten(self):
        document = self.converted()
        reports = self.tmp / "reports"
        first = report.write(document, reports)
        first.unlink()
        orphan = first.with_suffix(".txt")
        orphan.write_text("autre rapport", encoding="utf-8")
        second = report.write(document, reports)
        self.assertEqual(orphan.read_text(encoding="utf-8"), "autre rapport")
        self.assertTrue(second.with_suffix(".txt").is_file())
        self.assertEqual(len(list(reports.glob("*.json"))), 1)


class Provenance(unittest.TestCase):
    KEYS = {"osc_version", "python_version", "git_commit", "git_state", "adapter",
            "adapter_version", "profile_sha256", "upstream_manifest_sha256", "ndspy_version"}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.tmp), "-c", "user.name=t",
                        "-c", "user.email=t@example.invalid", *args],
                       check=True, capture_output=True)

    def test_real_values(self):
        data = provenance.collect({"adapter_version": "7", "ndspy": "4.2.0",
                                   "upstream_manifest_sha256": "abc"},
                                  make_profile(make_rom()))
        self.assertEqual(set(data), self.KEYS)
        self.assertEqual(data["osc_version"], __version__)
        self.assertEqual(data["python_version"], platform.python_version())
        self.assertEqual(data["adapter"], "fake")
        self.assertEqual(data["adapter_version"], "7")
        self.assertEqual(data["upstream_manifest_sha256"], "abc")
        self.assertEqual(data["ndspy_version"], "4.2.0")

    def test_missing_data_is_unknown(self):
        data = provenance.collect({})
        for key in ("adapter", "adapter_version", "profile_sha256",
                    "upstream_manifest_sha256", "ndspy_version"):
            self.assertEqual(data[key], provenance.UNKNOWN)

    def test_git_absent_is_unknown(self):
        with mock.patch("osc.provenance.subprocess.run", side_effect=FileNotFoundError):
            data = provenance.collect({})
        self.assertEqual((data["git_commit"], data["git_state"]),
                         (provenance.UNKNOWN, provenance.UNKNOWN))

    def test_git_timeout_is_unknown(self):
        slow = subprocess.TimeoutExpired("git", 5)
        with mock.patch("osc.provenance.subprocess.run", side_effect=slow):
            self.assertEqual(provenance.git_commit(), provenance.UNKNOWN)

    def test_folder_outside_git_is_unknown(self):
        self.assertEqual(provenance.git_commit(self.tmp), provenance.UNKNOWN)
        self.assertEqual(provenance.git_state(self.tmp), provenance.UNKNOWN)

    def test_real_repository_states(self):
        self.git("init", "-q")
        (self.tmp / "a.txt").write_text("a", encoding="utf-8")
        self.git("add", "a.txt")
        self.git("commit", "-q", "-m", "a")
        commit = subprocess.run(["git", "-C", str(self.tmp), "rev-parse", "HEAD"],
                                check=True, capture_output=True, text=True).stdout.strip()
        self.assertEqual(provenance.git_commit(self.tmp), commit)
        self.assertEqual(provenance.git_state(self.tmp), "CLEAN")
        (self.tmp / "a.txt").write_text("b", encoding="utf-8")
        self.assertEqual(provenance.git_state(self.tmp), "DIRTY")

    def test_every_report_has_provenance(self):
        job = pipeline.Conversion(self.tmp / "in.nds", self.tmp / "x.nds")
        document = report.from_error(job, Refusal("X", "Motif."))
        self.assertEqual(set(document["provenance"]), self.KEYS)
        self.assertIn("Origine", report.render_text(document))

    def test_conversion_report_names_the_shipped_profile_file(self):
        registry = Registry.load()
        profile = registry.profiles[0]
        data = provenance.collect({}, profile)
        self.assertEqual(data["profile_sha256"], profile.source_sha256)
        self.assertEqual(data["adapter"], "hgss_1screen")


class Cli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        self.rom = make_rom()
        self.out = make_rom(arm9=b"\x77" * 0x1000)
        self.input = self.tmp / "in.nds"
        self.input.write_bytes(self.rom)
        adapters.register("fake", lambda: FakeAdapter(self.out))
        self.addCleanup(adapters.unregister, "fake")
        registry = make_registry(make_profile(self.rom, self.out))
        for target, value in (("osc.cli.Registry.load", registry),):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target, value in (("osc.pipeline.OUTPUT_ROOT", self.tmp / "out"),
                              ("osc.report.REPORTS_ROOT", self.tmp / "reports")):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_cli(self, *argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main([str(a) for a in argv])
        return code, stdout.getvalue() + stderr.getvalue()

    def test_identify(self):
        code, text = self.run_cli("identify", self.input)
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn(sha256(self.rom), text)

    def test_check_known(self):
        code, text = self.run_cli("check", self.input)
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("PROFILE_MATCH", text)

    def test_check_unknown_returns_refusal_code(self):
        other = self.tmp / "o.nds"
        other.write_bytes(make_rom(title=b"OTHER"))
        code, text = self.run_cli("check", other)
        self.assertEqual(code, cli.EXIT_REFUSED)
        self.assertIn("ROM_UNKNOWN", text)

    def test_missing_file_is_a_clean_refusal(self):
        code, text = self.run_cli("identify", self.tmp / "absent.nds")
        self.assertEqual(code, cli.EXIT_REFUSED)
        self.assertNotIn("Traceback", text)

    def test_convert_writes_output_and_report(self):
        code, text = self.run_cli("convert", self.input)
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual((self.tmp / "out" / "in-osc.nds").read_bytes(), self.out)
        self.assertEqual(len(list((self.tmp / "reports").glob("*-converted-*.json"))), 1)
        self.assertIn(sha256(self.out), text)

    def test_second_convert_is_refused_and_reported(self):
        self.run_cli("convert", self.input)
        code, text = self.run_cli("convert", self.input)
        self.assertEqual(code, cli.EXIT_REFUSED)
        self.assertIn("OUTPUT_EXISTS", text)
        self.assertEqual(len(list((self.tmp / "reports").glob("*-refused-*.json"))), 1)

    def test_patched_rom_is_refused_and_reported(self):
        patched = self.tmp / "p.nds"
        patched.write_bytes(make_rom(arm9=patched_arm9()))
        code, text = self.run_cli("convert", patched)
        self.assertEqual(code, cli.EXIT_REFUSED)
        self.assertIn("ROM_ALREADY_PATCHED", text)

    def test_engine_failure_exit_code(self):
        adapters.register("fake", lambda: FakeAdapter(make_rom(arm9=b"\x78" * 0x1000)))
        code, text = self.run_cli("convert", self.input)
        self.assertEqual(code, cli.EXIT_FAILED)
        self.assertIn("OUTPUT_MISMATCH", text)
        self.assertEqual(list((self.tmp / "out").glob("*.nds")), [])

    def test_profiles_listing(self):
        code, text = self.run_cli("profiles")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("FAKE-1", text)
        self.assertIn("UNSUPPORTED", text)

    def failing_adapter(self, error):
        def boom():
            raise error
        adapters.register("fake", lambda: FakeAdapter(self.out, on_convert=boom))

    def reports(self, pattern="*.json"):
        return [json.loads(path.read_text(encoding="utf-8"))
                for path in (self.tmp / "reports").glob(pattern)]

    def block_reports(self):
        # Un fichier a la place du dossier : `mkdir` echoue reellement.
        (self.tmp / "reports").write_bytes(b"")

    def test_report_failure_cancels_a_successful_conversion(self):
        self.block_reports()
        code, text = self.run_cli("convert", self.input)
        self.assertEqual(code, cli.EXIT_FAILED)
        self.assertIn("REPORT_FAILED", text)
        self.assertIn(pipeline.OUTPUT_REMOVED, text)
        self.assertIn("Rapport : NON ECRIT", text)
        self.assertNotIn("CONVERTED", text)
        self.assertNotIn("Conversion terminee", text)
        self.assertEqual(list((self.tmp / "out").glob("*.nds")), [])

    def test_report_failure_keeps_the_exit_code_of_a_refusal(self):
        self.block_reports()
        other = self.tmp / "o.nds"
        other.write_bytes(make_rom(title=b"OTHER"))
        code, text = self.run_cli("convert", other)
        self.assertEqual(code, cli.EXIT_REFUSED)
        self.assertIn("ROM_UNKNOWN", text)
        self.assertIn("Rapport : NON ECRIT", text)

    def test_report_failure_keeps_the_exit_code_of_a_failure(self):
        self.block_reports()
        self.failing_adapter(RuntimeError("x"))
        code, text = self.run_cli("convert", self.input)
        self.assertEqual(code, cli.EXIT_FAILED)
        self.assertIn("UNEXPECTED_ERROR", text)
        self.assertIn("Rapport : NON ECRIT", text)

    def test_report_is_announced_only_when_written(self):
        _code, text = self.run_cli("convert", self.input)
        path = pathlib.Path(text.rsplit("Rapport : ", 1)[1].strip())
        self.assertTrue(path.is_file())
        self.assertTrue(path.with_suffix(".txt").is_file())

    def test_late_failure_is_reported_with_the_fate_of_the_output(self):
        real = pipeline._sha256
        with mock.patch("osc.pipeline._sha256",
                        lambda p: "0" * 64 if p.name == "in-osc.nds" else real(p)):
            code, text = self.run_cli("convert", self.input)
        self.assertEqual(code, cli.EXIT_FAILED)
        self.assertIn(pipeline.OUTPUT_REMOVED, text)
        document = self.reports("*-failed-*.json")[0]
        self.assertEqual(document["code"], "OUTPUT_WRITE_MISMATCH")
        self.assertEqual(document["output"]["state"], pipeline.OUTPUT_REMOVED)
        self.assertEqual(list((self.tmp / "out").glob("*.nds")), [])

    def test_os_error_is_reported_without_traceback(self):
        self.failing_adapter(PermissionError(13, "Acces refuse", r"C:\secret\x.nds"))
        code, text = self.run_cli("convert", self.input)
        self.assertEqual(code, cli.EXIT_FAILED)
        self.assertIn("IO_ERROR", text)
        self.assertNotIn("Traceback", text)
        self.assertNotIn("secret", json.dumps(self.reports("*-failed-*.json")[0]))

    def test_unexpected_error_is_reported_without_its_text(self):
        self.failing_adapter(RuntimeError(r"C:\Users\quelquun\secret-jeton"))
        code, text = self.run_cli("convert", self.input)
        self.assertEqual(code, cli.EXIT_FAILED)
        self.assertIn("UNEXPECTED_ERROR", text)
        self.assertNotIn("Traceback", text)
        self.assertNotIn("secret-jeton", text)
        self.assertNotIn("secret-jeton", json.dumps(self.reports("*-failed-*.json")[0]))

    def test_missing_dependency_is_reported(self):
        registry = make_registry(make_profile(self.rom, self.out, adapter="hgss_1screen"))
        missing = ModuleNotFoundError("absent", name="ndspy")
        with mock.patch("osc.cli.Registry.load", return_value=registry), \
                mock.patch("osc.adapters.hgss_1screen._load", side_effect=missing):
            code, text = self.run_cli("convert", self.input)
        self.assertEqual(code, cli.EXIT_FAILED)
        self.assertIn("DEPENDENCY_MISSING", text)
        self.assertEqual(self.reports("*-failed-*.json")[0]["code"], "DEPENDENCY_MISSING")

    def test_invalid_profile_is_reported_on_convert(self):
        broken = self.tmp / "profiles"
        broken.mkdir()
        (broken / "x.toml").write_text('schema = 1\nstatus = "PARTIALLY_SUPPORTED"\n'
                                       'output = "x"\n[rom]\n[transform]\n', encoding="utf-8")
        with mock.patch("osc.cli.Registry.load", side_effect=lambda: REAL_LOAD(broken)):
            code, text = self.run_cli("convert", self.input)
        self.assertEqual(code, cli.EXIT_FAILED)
        self.assertIn("REGISTRY_INVALID", text)
        self.assertEqual(self.reports("*-failed-*.json")[0]["code"], "REGISTRY_INVALID")

    def test_invalid_registry_on_check(self):
        with mock.patch("osc.cli.Registry.load", side_effect=RegistryError("x.toml : casse")):
            code, text = self.run_cli("check", self.input)
        self.assertEqual(code, cli.EXIT_FAILED)
        self.assertIn("x.toml", text)

    def test_identify_does_not_need_the_registry(self):
        with mock.patch("osc.cli.Registry.load", side_effect=RegistryError("casse")):
            code, _text = self.run_cli("identify", self.input)
        self.assertEqual(code, cli.EXIT_OK)

    def test_unexpected_error_outside_convert_is_contained(self):
        error = RuntimeError(r"C:\Users\quelquun\secret-jeton")
        with mock.patch("osc.cli.Registry.load", side_effect=error):
            code, text = self.run_cli("profiles")
        self.assertEqual(code, cli.EXIT_FAILED)
        self.assertIn("RuntimeError", text)
        self.assertNotIn("secret-jeton", text)

    def test_os_error_outside_convert_is_contained(self):
        with mock.patch("osc.cli.Registry.load", side_effect=PermissionError(13, "Acces refuse")):
            code, text = self.run_cli("profiles")
        self.assertEqual(code, cli.EXIT_FAILED)
        self.assertIn("Acces refuse", text)

    def test_console_that_cannot_show_a_name_does_not_fail_a_conversion(self):
        named = self.tmp / "ポケモン.nds"
        named.write_bytes(self.rom)
        console = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        with redirect_stdout(console):
            code = cli.main(["convert", str(named)])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertTrue((self.tmp / "out" / "ポケモン-osc.nds").is_file())
