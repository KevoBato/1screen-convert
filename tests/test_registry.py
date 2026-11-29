import hashlib
import pathlib
import tempfile
import tomllib
import unittest

from osc import identify as ident
from osc.errors import RegistryError
from osc.registry import (EXPERIMENTAL, PARTIALLY_SUPPORTED, PROFILES_DIR, Registry,
                          UNKNOWN, UNSUPPORTED, parse_families, parse_profile)
from tests.fixtures import make_profile, make_registry, make_rom, patched_arm9


class Decide(unittest.TestCase):
    def setUp(self):
        self.rom = make_rom()
        self.out = make_rom(arm9=b"\x77" * 0x1000)
        self.registry = make_registry(make_profile(self.rom, self.out))

    def decide(self, data, **kw):
        return self.registry.decide(ident.describe(data), **kw)

    def test_exact_hash_matches(self):
        decision = self.decide(self.rom)
        self.assertTrue(decision.convertible)
        self.assertEqual(decision.status, PARTIALLY_SUPPORTED)

    def test_same_game_code_other_dump_is_refused(self):
        other = make_rom(title=b"OTHER DUMP")
        decision = self.decide(other)
        self.assertFalse(decision.convertible)
        self.assertEqual(decision.code, "ROM_UNKNOWN")
        self.assertEqual(decision.status, UNKNOWN)

    def test_modified_rom_is_refused(self):
        rom = bytearray(self.rom)
        rom[-1] ^= 0xFF
        self.assertEqual(self.decide(bytes(rom)).code, "ROM_UNKNOWN")

    def test_other_language_is_refused(self):
        self.assertEqual(self.decide(make_rom(code=b"IPKE")).code, "ROM_UNKNOWN")

    def test_unknown_game_is_refused(self):
        decision = self.decide(make_rom(code=b"ZZZF"))
        self.assertEqual(decision.code, "GAME_UNKNOWN")
        self.assertEqual(decision.status, UNKNOWN)

    def test_other_generations_are_unsupported(self):
        for code in (b"CPUF", b"IRBF"):
            decision = self.decide(make_rom(code=code))
            self.assertEqual(decision.code, "GAME_UNSUPPORTED")
            self.assertEqual(decision.status, UNSUPPORTED)

    def test_invalid_header_is_refused(self):
        rom = bytearray(self.rom)
        rom[0x20] ^= 0x01
        self.assertEqual(self.decide(bytes(rom)).code, "ROM_INVALID")

    def test_known_output_is_already_patched(self):
        self.assertEqual(self.decide(self.out).code, "ROM_ALREADY_PATCHED")

    def test_marker_is_already_patched(self):
        rom = make_rom(arm9=patched_arm9())
        self.assertEqual(self.decide(rom).code, "ROM_ALREADY_PATCHED")

    def test_marker_wins_even_with_a_profile(self):
        rom = make_rom(arm9=patched_arm9())
        registry = make_registry(make_profile(rom, self.out))
        decision = registry.decide(ident.describe(rom))
        self.assertEqual(decision.code, "ROM_ALREADY_PATCHED")

    def test_hint_on_uncompressed_arm9(self):
        arm9 = bytearray(b"\x10" * 0x1000)
        arm9[0xBBC:0xBC0] = ident.NITROCODE
        arm9[0xBB4:0xBB8] = b"\0\0\0\0"
        decision = self.decide(make_rom(arm9=bytes(arm9)))
        self.assertEqual(decision.code, "ROM_UNKNOWN")
        self.assertIn("modifiee", decision.reason)

    def test_profile_field_mismatch(self):
        profile = make_profile(self.rom, self.out, code="IPKE")
        decision = make_registry(profile).decide(ident.describe(self.rom))
        self.assertEqual(decision.code, "PROFILE_MISMATCH")

    def test_experimental_needs_explicit_request(self):
        profile = make_profile(self.rom, status=EXPERIMENTAL)
        registry = make_registry(profile)
        identity = ident.describe(self.rom)
        self.assertEqual(registry.decide(identity).code, "EXPERIMENTAL_NOT_ALLOWED")
        self.assertTrue(registry.decide(identity, allow_experimental=True).convertible)

    def test_adding_a_profile_needs_no_engine_change(self):
        second = make_rom(code=b"CPUF")
        registry = make_registry(
            make_profile(self.rom, self.out),
            make_profile(second, make_rom(code=b"CPUF", arm9=b"\x78" * 0x1000),
                         profile_id="FAKE-2", code="CPUF"))
        self.assertTrue(registry.decide(ident.describe(second)).convertible)


class RegistryIntegrity(unittest.TestCase):
    def test_duplicate_input_rejected(self):
        rom = make_rom()
        with self.assertRaises(RegistryError):
            make_registry(make_profile(rom, make_rom(arm9=b"\x77" * 0x1000)),
                          make_profile(rom, make_rom(arm9=b"\x78" * 0x1000)))

    def test_output_cannot_be_an_input(self):
        rom, out = make_rom(), make_rom(arm9=b"\x77" * 0x1000)
        with self.assertRaises(RegistryError):
            make_registry(make_profile(rom, out),
                          make_profile(out, make_rom(arm9=b"\x78" * 0x1000)))

    def base(self):
        with (PROFILES_DIR / "IPKF-f0901656.toml").open("rb") as handle:
            return tomllib.load(handle)

    def test_unknown_status_rejected(self):
        for status in ("UNKNOWN", "UNSUPPORTED", "PASS", None):
            raw = self.base()
            raw["status"] = status
            with self.assertRaises(RegistryError):
                parse_profile(raw, "test")

    def test_bad_hash_rejected(self):
        raw = self.base()
        raw["rom"]["sha256"] = raw["rom"]["sha256"].upper()
        with self.assertRaises(RegistryError):
            parse_profile(raw, "test")

    def test_claimed_support_needs_output_hash(self):
        raw = self.base()
        del raw["output"]
        with self.assertRaises(RegistryError):
            parse_profile(raw, "test")

    def test_claimed_support_needs_a_validation(self):
        raw = self.base()
        raw["validations"] = []
        with self.assertRaises(RegistryError):
            parse_profile(raw, "test")

    def test_bad_schema_rejected(self):
        raw = self.base()
        raw["schema"] = 99
        with self.assertRaises(RegistryError):
            parse_profile(raw, "test")

    def test_validation_must_be_readable_by_the_report(self):
        for broken in ({"id": "X"}, {"id": "X", "result": "PASS", "environment": 1}, "PASS"):
            raw = self.base()
            raw["validations"] = [broken]
            with self.assertRaises(RegistryError):
                parse_profile(raw, "test")

    def test_malformed_tables_rejected(self):
        for key, value in (("output", "x"), ("validations", 5)):
            raw = self.base()
            raw[key] = value
            with self.assertRaises(RegistryError):
                parse_profile(raw, "test")

    def test_malformed_family_entry_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            (pathlib.Path(tmp) / "families.toml").write_text("family = [1]", encoding="utf-8")
            with self.assertRaises(RegistryError):
                Registry.load(pathlib.Path(tmp))

    def test_file_that_is_not_utf8_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            (pathlib.Path(tmp) / "bad.toml").write_bytes(b"id = \"\xff\"")
            with self.assertRaises(RegistryError):
                Registry.load(pathlib.Path(tmp))

    def test_family_cannot_grant_support(self):
        raw = {"family": [{"prefix": "IPG", "name": "x", "engine": "e",
                           "status": "SUPPORTED", "basis": "b", "note": "n"}]}
        with self.assertRaises(RegistryError):
            parse_families(raw, "test")

    def test_broken_toml_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            (pathlib.Path(tmp) / "bad.toml").write_text("= = =", encoding="utf-8")
            with self.assertRaises(RegistryError):
                Registry.load(pathlib.Path(tmp))


class ShippedRegistry(unittest.TestCase):
    """DOD-12 : ce que le depot annonce est exactement ce qui est demontre."""

    def setUp(self):
        self.registry = Registry.load()

    def test_exactly_one_profile(self):
        # Un seul profil standard (HeartGold) ; SoulSilver est livre a part, dans profiles/experimental/,
        # charge APRES, et toujours EXPERIMENTAL.
        self.assertEqual([p.id for p in self.registry.profiles], ["IPKF-f0901656", "IPGF-ba78f6ff"])
        standard = [p.id for p in self.registry.profiles if p.status != EXPERIMENTAL]
        self.assertEqual(standard, ["IPKF-f0901656"])
        self.assertEqual(self.registry.profiles[1].status, EXPERIMENTAL)

    def test_profile_is_partial_not_supported(self):
        profile = self.registry.profiles[0]
        self.assertEqual(profile.status, PARTIALLY_SUPPORTED)
        self.assertEqual(profile.transform["theme"], "heartgold")
        self.assertEqual(profile.output_sha256,
                         "39a8324d31d45f130573748d9ef63db6528434f0cc95f29a94eeff2e552187e9")

    def test_no_other_game_is_claimed(self):
        self.assertTrue(self.registry.families)
        for family in self.registry.families:
            self.assertIn(family.status, (UNKNOWN, UNSUPPORTED))

    def test_interface_is_not_claimed_as_validated(self):
        profile = self.registry.profiles[0]
        self.assertFalse(profile.ui["validated"])
        self.assertEqual(profile.ui["crossover_gba_hgss"], "NOT_STARTED")

    def test_ftm01_reserves_are_recorded(self):
        profile = self.registry.profiles[0]
        text = " ".join(profile.limitations)
        for reserve in ("AN-04", "artefacts visuels", "Clic souris", "RG35XX SP",
                        "stylet", "non validee", "Compatibilite complete"):
            self.assertIn(reserve, text)
        self.assertIn("Run8", " ".join(profile.validations[0]["reserves"]))

    def test_profile_fingerprint_is_the_file_itself(self):
        path = PROFILES_DIR / "IPKF-f0901656.toml"
        self.assertEqual(self.registry.profiles[0].source_sha256,
                         hashlib.sha256(path.read_bytes()).hexdigest())
