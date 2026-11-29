import copy
import hashlib
import importlib.metadata
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from osc import vendor
from osc.adapters import get_adapter
from osc.adapters import hgss_1screen as module
from osc.errors import EngineFailure, Refusal
from osc.pipeline import ENGINE_ROOT
from osc.registry import Registry


def transform():
    return copy.deepcopy(Registry.load().profiles[0].transform)


class Preflight(unittest.TestCase):
    def setUp(self):
        self.adapter = get_adapter("hgss_1screen")

    def test_versions_match_the_shipped_profile(self):
        versions = self.adapter.preflight(transform())
        self.assertEqual(versions["upstream"], "0.3")
        self.assertEqual(versions["payload"], 36)
        self.assertEqual(versions["ndspy"], "4.2.0")

    def test_versions_identify_the_adapter_and_the_manifest(self):
        versions = self.adapter.preflight(transform())
        manifest = (vendor.VENDOR_ROOT / vendor.MANIFEST).read_bytes()
        self.assertEqual(versions["adapter_version"], module.VERSION)
        self.assertEqual(versions["upstream_manifest_sha256"],
                         hashlib.sha256(manifest).hexdigest())

    def test_version_drift_is_refused(self):
        for key, value in (("upstream_version", "0.4"), ("payload_version", 37),
                           ("ndspy_version", "9.9.9")):
            options = transform()
            options[key] = value
            with self.assertRaises(Refusal) as caught:
                self.adapter.preflight(options)
            self.assertEqual(caught.exception.code, "ENGINE_VERSION_MISMATCH")

    def test_bad_options_are_refused(self):
        for key, value in (("theme", "gba"), ("auto_battle", "oui")):
            options = transform()
            options[key] = value
            with self.assertRaises(Refusal) as caught:
                self.adapter.preflight(options)
            self.assertEqual(caught.exception.code, "PROFILE_OPTION_INVALID")


class Convert(unittest.TestCase):
    def setUp(self):
        self.adapter = get_adapter("hgss_1screen")
        _onescreen, self.rom, _labels, _themes = module._load()

    def test_passes_profile_options_to_upstream(self):
        def fake(data, log, auto_battle, theme):
            log("  Sites : ok")
            self.assertEqual((data, auto_battle, theme), (b"in", True, "heartgold"))
            return b"out"
        with mock.patch.object(self.rom, "patch", fake):
            result = self.adapter.convert(b"in", transform())
        self.assertEqual(result.data, b"out")
        self.assertEqual(result.log, ("  Sites : ok",))
        self.assertEqual(result.degradations, ())

    def test_upstream_errors_become_failures(self):
        for error in (SystemExit("pas HGSS"), ValueError("site inattendu"), KeyError("x")):
            with mock.patch.object(self.rom, "patch", side_effect=error):
                with self.assertRaises(EngineFailure) as caught:
                    self.adapter.convert(b"in", transform())
            self.assertEqual(caught.exception.code, "ADAPTER_FAILED")

    def test_unplanned_upstream_error_hides_its_text(self):
        error = RuntimeError(r"C:\Users\quelquun\secret")
        with mock.patch.object(self.rom, "patch", side_effect=error):
            with self.assertRaises(EngineFailure) as caught:
                self.adapter.convert(b"in", transform())
        self.assertEqual(caught.exception.code, "ADAPTER_CRASHED")
        self.assertIn("RuntimeError", caught.exception.message)
        self.assertNotIn("secret", caught.exception.message)


class MissingDependency(unittest.TestCase):
    def test_real_interpreter_without_ndspy(self):
        script = ("import sys\n"
                  "sys.modules['ndspy'] = None\n"
                  "from osc.adapters import get_adapter\n"
                  "from osc.errors import EngineFailure\n"
                  "try:\n"
                  "    get_adapter('hgss_1screen').preflight({})\n"
                  "except EngineFailure as error:\n"
                  "    print(error.code, error.message)\n")
        done = subprocess.run([sys.executable, "-B", "-c", script], cwd=ENGINE_ROOT,
                              capture_output=True, text=True, check=True)
        self.assertIn("DEPENDENCY_MISSING", done.stdout)
        self.assertIn("ndspy", done.stdout)

    def test_package_metadata_missing(self):
        missing = importlib.metadata.PackageNotFoundError("ndspy")
        with mock.patch("importlib.metadata.version", side_effect=missing):
            with self.assertRaises(EngineFailure) as caught:
                get_adapter("hgss_1screen").preflight(transform())
        self.assertEqual(caught.exception.code, "DEPENDENCY_MISSING")


class Degradations(unittest.TestCase):
    def test_every_upstream_warning_is_recognised(self):
        cases = {
            "  Pokedex  : template not found; area map will stay": "template",
            "  Intro    : scenes not found; the opening cinematic is left alone": "intro",
            "  Lists    : overlay 1 not available; NPC lists keep the touch screen": "touch_lists",
            "  Labels   : NOT BUILT - bad font": "labels",
            "  App      : evolution 0x0 CODE DOES NOT MATCH - entry dropped": "app",
            "  Battles  : also drawn - cancel; left to the touch screen - safari": "battle_menus",
            "  X menu   : touch layouts NOT found - normal menu only, drawn for []": "x_menu",
            "  ITCM     : skipped (--no-hook): static screen flips only": "no_hook",
        }
        for line, name in cases.items():
            self.assertEqual(module.find_degradations([line]), (name,), line)

    def test_ftm01_log_lines_are_clean(self):
        lines = ["  Lists    : the game's top-screen list; table 0x020face4",
                 "  Battles  : also drawn - cancel, safari, bug, park, rival",
                 "  X menu   : touch layouts confirmed in overlay 27, drawn for [0, 1]",
                 "  App      : name entry   0x02083141 verified",
                 "  WARNING  : IPKF recognised but the SHA-1 does not match the tested dump."]
        self.assertEqual(module.find_degradations(lines), ())

    def test_each_kind_reported_once(self):
        line = "  Pokedex  : template not found"
        self.assertEqual(module.find_degradations([line, line]), ("template",))


class VendorIntegrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / "onescreen").mkdir()
        self.file = self.root / "onescreen" / "a.py"
        self.file.write_bytes(b"x = 1\n")
        digest = hashlib.sha256(self.file.read_bytes()).hexdigest()
        (self.root / vendor.MANIFEST).write_text(f"{digest}  onescreen/a.py\n", encoding="utf-8")

    def assert_altered(self):
        with self.assertRaises(Refusal) as caught:
            vendor.verify(self.root)
        self.assertEqual(caught.exception.code, "VENDOR_ALTERED")

    def test_shipped_copy_is_intact(self):
        vendor.verify()

    def test_clean_copy_passes(self):
        vendor.verify(self.root)

    def test_modified_file(self):
        self.file.write_bytes(b"x = 2\n")
        self.assert_altered()

    def test_missing_file(self):
        self.file.unlink()
        self.assert_altered()

    def test_added_file(self):
        (self.root / "onescreen" / "b.py").write_bytes(b"")
        self.assert_altered()

    def test_missing_manifest(self):
        (self.root / vendor.MANIFEST).unlink()
        self.assert_altered()
