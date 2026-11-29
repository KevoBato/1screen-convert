import pathlib
import struct
import tempfile
import unittest
from unittest import mock

from osc import identify as ident
from osc.errors import Refusal
from tests.fixtures import make_rom, patched_arm9, sha1, sha256


class Describe(unittest.TestCase):
    def test_reads_header_and_hashes(self):
        rom = make_rom()
        found = ident.describe(rom)
        self.assertEqual(found.game_code, "IPKF")
        self.assertEqual(found.title, "FAKE ROM")
        self.assertEqual(found.region, "France")
        self.assertEqual(found.language, "fr")
        self.assertEqual(found.size, len(rom))
        self.assertEqual(found.sha1, sha1(rom))
        self.assertEqual(found.sha256, sha256(rom))
        self.assertEqual(found.problems, ())

    def test_crc16_known_vector(self):
        self.assertEqual(ident.crc16(b"123456789"), 0x4B37)

    def test_too_short_is_refused(self):
        for data in (b"", b"texte", b"\0" * (ident.HEADER_BYTES - 1)):
            with self.assertRaises(Refusal) as caught:
                ident.describe(data)
            self.assertEqual(caught.exception.code, "NOT_A_ROM")

    def test_text_file_has_problems(self):
        found = ident.describe(b"bonjour " * 200)
        self.assertIn("code de jeu illisible", found.problems)
        self.assertIn("CRC de l'en-tete invalide", found.problems)

    def test_flipped_header_byte_breaks_crc(self):
        rom = bytearray(make_rom())
        rom[0x20] ^= 0x01
        self.assertFalse(ident.describe(bytes(rom)).header_crc_ok)

    def test_truncation_detected(self):
        rom = make_rom()
        found = ident.describe(rom[:-0x100])
        self.assertTrue(any("tronquee" in p for p in found.problems))

    def test_unknown_region_letter(self):
        found = ident.describe(make_rom(code=b"IPKZ"))
        self.assertEqual(found.region, "inconnue")

    def test_payload_marker_found(self):
        found = ident.describe(make_rom(arm9=patched_arm9(36)))
        self.assertEqual(found.patch_marker, "1ScreenHGSS")
        self.assertEqual(found.payload_version, 36)

    def test_stray_magic_is_not_a_marker(self):
        # Quatre octets peuvent apparaitre par hasard dans un ARM9 compresse.
        arm9 = b"\x20" * 0x100 + ident.PAYLOAD_MAGIC + struct.pack("<I", 0xFFFFFFFF) + b"\x30" * 0x100
        self.assertIsNone(ident.describe(make_rom(arm9=arm9)).patch_marker)
        lone = b"\x20" * 0x100 + ident.PAYLOAD_MAGIC + struct.pack("<I", 36) + b"\x30" * 0x100
        self.assertIsNone(ident.describe(make_rom(arm9=lone)).patch_marker)

    def test_uncompressed_arm9_detected(self):
        arm9 = bytearray(b"\x10" * 0x1000)
        arm9[0xBBC:0xBC0] = ident.NITROCODE
        arm9[0xBB4:0xBB8] = b"\0\0\0\0"
        self.assertTrue(ident.describe(make_rom(arm9=bytes(arm9))).arm9_uncompressed)
        arm9[0xBB4:0xBB8] = b"\x78\xA3\x0B\x02"
        self.assertFalse(ident.describe(make_rom(arm9=bytes(arm9))).arm9_uncompressed)


class ReadRom(unittest.TestCase):
    def test_missing_file(self):
        with self.assertRaises(Refusal) as caught:
            ident.read_rom(pathlib.Path("absent-osc-test.nds"))
        self.assertEqual(caught.exception.code, "INPUT_NOT_FOUND")

    def test_directory(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(Refusal) as caught:
            ident.read_rom(pathlib.Path(tmp))
        self.assertEqual(caught.exception.code, "INPUT_NOT_A_FILE")

    def test_unreadable_file_is_a_clean_refusal(self):
        error = PermissionError(13, "Acces refuse", r"C:\Users\quelquun\secret.nds")
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "x.nds"
            path.write_bytes(make_rom())
            with mock.patch("pathlib.Path.read_bytes", side_effect=error):
                with self.assertRaises(Refusal) as caught:
                    ident.read_rom(path)
        self.assertEqual(caught.exception.code, "INPUT_UNREADABLE")
        self.assertNotIn("secret", caught.exception.message)

    def test_refusal_names_the_file_not_its_folder(self):
        with self.assertRaises(Refusal) as caught:
            ident.read_rom(pathlib.Path("dossier-prive") / "absent.nds")
        self.assertNotIn("dossier-prive", caught.exception.message)
