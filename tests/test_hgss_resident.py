"""Le bloc resident du Pokegear : epingle octet par octet, ajoute seulement a une sortie x7 exacte."""

import copy
import dataclasses
import hashlib
import json
import pathlib
import struct
import tempfile
import types
import unittest
from unittest import mock

from osc.adapters import get_adapter
from osc.adapters import hgss_1screen as adapter
from osc.adapters import hgss_resident as resident
from osc.errors import EngineFailure, Refusal
from osc.registry import EXPERIMENTAL, Registry

CHOSEN = resident.PATCH_SETS[resident.POKEGEAR_PHONE_SWAP]
FOLDER = resident.RESIDENT_ROOT / CHOSEN.folder
X7 = "a558ec7e74e691a3609db9425d276aedecc7a809e9030dde8561a8ce6418542b"
X8 = "0ca8aed6b8c3c6f38e26575a03769a23a0b7da64f375cdbac82ea7df324043e8"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def upstream():
    _onescreen, rom, _labels, _themes = adapter._load()
    return rom


def real_blob() -> bytes:
    return (FOLDER / CHOSEN.blob).read_bytes()


def reblob(blob: bytes, **changes):
    """Un jeu dont l'empreinte suit le bloc modifie : seuls les autres controles peuvent le refuser."""
    return dataclasses.replace(CHOSEN, blob_sha256=sha256(blob), blob_size=len(blob), **changes)


# --- ARM9 synthetique : la forme de HeartGold apres le patch amont, sans aucune donnee du jeu ---
SMALL_PAYLOAD = 0x40
LIST_OFF = 0x2000


def small_set(**changes):
    load = CHOSEN.payload_addr + SMALL_PAYLOAD
    fields = dict(payload_size=SMALL_PAYLOAD, load_addr=load,
                  bl_after=resident.thumb_bl(CHOSEN.main_loop_site, load))
    fields.update(changes)
    return dataclasses.replace(CHOSEN, **fields)


def synthetic_arm9(chosen=None, entries=None, compressed=0, magic=resident.PAYLOAD_MAGIC, version=36,
                   bl=None) -> bytes:
    chosen = chosen or small_set()
    arm9 = bytearray(b"\x11" * (LIST_OFF + 3 * 12 + 0x100))
    if entries is None:
        entries = ((0x01FF8000, 1568, 0), (0x027E0000, 96, 32), (chosen.payload_addr, chosen.payload_size, 0))
    start = LIST_OFF - chosen.payload_size
    arm9[start:LIST_OFF] = (magic + struct.pack("<I", version)).ljust(chosen.payload_size, b"\x22")
    for i, entry in enumerate(entries):
        struct.pack_into("<III", arm9, LIST_OFF + 12 * i, *entry)
    end = LIST_OFF + 12 * len(entries)
    struct.pack_into("<II", arm9, resident.AUTOLOAD_LIST, resident.ARM9_RAM + LIST_OFF, resident.ARM9_RAM + end)
    struct.pack_into("<I", arm9, resident.COMPRESSED_STATIC_END, compressed)
    site = chosen.main_loop_site - resident.ARM9_RAM
    arm9[site:site + 4] = chosen.bl_before if bl is None else bl
    return bytes(arm9)


class Pins(unittest.TestCase):
    def test_the_expected_fingerprints(self):
        self.assertEqual(CHOSEN.blob_sha256,
                         "1f8e4673d478c5cedc66207d4ece2f535acd3f7218eec0b59389264f44c33951")
        self.assertEqual(CHOSEN.base_sha256, X7)
        self.assertEqual(CHOSEN.result_sha256, X8)
        self.assertEqual(CHOSEN.hook_sha256,
                         "6eda569b1f091694d9a55ad1bbfdaccdcb677f954917ac5fbb30faf248b88cae")

    def test_the_block_ends_the_payload(self):
        self.assertEqual(CHOSEN.load_addr, CHOSEN.payload_addr + CHOSEN.payload_size)
        self.assertEqual(CHOSEN.load_addr, 0x01FFF870)

    def test_the_itcm_budget(self):
        self.assertEqual(CHOSEN.blob_size, 832)
        self.assertLessEqual(CHOSEN.load_addr + CHOSEN.blob_size, CHOSEN.itcm_end)
        self.assertEqual(CHOSEN.itcm_end - (CHOSEN.load_addr + CHOSEN.blob_size), 1104)

    def test_the_loop_branches_are_the_upstream_encoding(self):
        inject = upstream().inject
        self.assertEqual(CHOSEN.main_loop_site, inject.MAIN_LOOP_SITE)
        self.assertEqual(CHOSEN.bl_before, inject.thumb_bl(inject.MAIN_LOOP_SITE, 0x01FFA6C8))
        self.assertEqual(CHOSEN.bl_after, inject.thumb_bl(inject.MAIN_LOOP_SITE, CHOSEN.load_addr))

    def test_the_local_encoder_matches_upstream(self):
        inject = upstream().inject
        for site, target in ((0x02000DB0, 0x01FFF870), (0x01FFF872, 0x01FFA6C8), (0x02000000, 0x02001000),
                             (0x01FF8000, 0x023F0000)):
            self.assertEqual(resident.thumb_bl(site, target), inject.thumb_bl(site, target))

    def test_the_hook_matches_its_metadata(self):
        rom = upstream()
        payload, meta = rom.load_payload()
        resident.check_hook(payload, meta, rom.inject.CONFIG_FIELDS, CHOSEN)
        self.assertEqual(meta["symbols"]["OneScreen_Config"] + 4, CHOSEN.config_addr)

    def test_the_pinned_variables_are_not_exported(self):
        _payload, meta = upstream().load_payload()
        for name, _addr in CHOSEN.pinned:
            self.assertNotIn(name, meta["symbols"])

    def test_the_shipped_files_match_their_manifest(self):
        lines = (FOLDER / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines()
        listed = dict(reversed(line.split("  ", 1)) for line in lines if line)
        self.assertEqual(set(listed), {"phone_swap.bin", "phone_swap.s", "symboles_officiels.inc"})
        for name, digest in listed.items():
            self.assertEqual(sha256((FOLDER / name).read_bytes()), digest, name)
        self.assertEqual(listed["phone_swap.bin"], CHOSEN.blob_sha256)

    def test_the_build_notes_name_the_shipped_binary(self):
        self.assertIn(CHOSEN.blob_sha256, (FOLDER / "BUILD.md").read_text(encoding="utf-8"))

    def test_the_options_are_those_of_x7(self):
        x7 = next(v for v in Registry.load().variants if v.id == "crossover-x7")
        self.assertEqual(dict(CHOSEN.requires), x7.transform)


class Blob(unittest.TestCase):
    def test_the_shipped_blob_passes(self):
        self.assertEqual(resident.load_blob(CHOSEN), real_blob())

    def test_exactly_the_sixteen_calls(self):
        found = resident.branch_pairs(real_blob(), CHOSEN.load_addr)
        self.assertEqual([(s, t) for s, t, _blx in found], list(CHOSEN.calls))
        self.assertEqual(len(found), 16)
        self.assertFalse(any(blx for *_x, blx in found))

    def test_the_first_call_is_the_untouched_frame(self):
        self.assertEqual(CHOSEN.calls[0], (CHOSEN.load_addr + 2, 0x01FFA6C8))

    def test_one_altered_byte_is_refused(self):
        blob = bytearray(real_blob())
        blob[0x100] ^= 1
        with self.assertRaises(resident.ResidentPatchError) as caught:
            resident.check_blob(bytes(blob), CHOSEN)
        self.assertEqual(caught.exception.code, resident.BLOB_MISMATCH)

    def test_a_wrong_size_is_refused(self):
        with self.assertRaises(resident.ResidentPatchError):
            resident.check_blob(real_blob() + b"\0\0\0\0", CHOSEN)

    def test_a_broken_signature_is_refused_even_with_the_right_hash(self):
        blob = bytearray(real_blob())
        blob[CHOSEN.signature_offset] = ord("X")
        with self.assertRaises(resident.ResidentPatchError) as caught:
            resident.check_blob(bytes(blob), reblob(bytes(blob)))
        self.assertIn("signature", caught.exception.message)

    def test_a_redirected_call_is_refused_even_with_the_right_hash(self):
        blob = bytearray(real_blob())
        site = CHOSEN.calls[13][0] - CHOSEN.load_addr          # l'appel a OneScreen_SetSwap
        blob[site:site + 4] = resident.thumb_bl(CHOSEN.calls[13][0], 0x01FF8830)   # OneScreen_Toggle
        with self.assertRaises(resident.ResidentPatchError) as caught:
            resident.check_blob(bytes(blob), reblob(bytes(blob)))
        self.assertIn("appels", caught.exception.message)

    def test_a_blx_is_refused(self):
        blob = bytearray(real_blob())
        site = CHOSEN.calls[0][0] - CHOSEN.load_addr
        lo = struct.unpack_from("<H", blob, site + 2)[0]
        struct.pack_into("<H", blob, site + 2, lo & ~0x1000)
        with self.assertRaises(resident.ResidentPatchError) as caught:
            resident.check_blob(bytes(blob), reblob(bytes(blob)))
        self.assertIn("blx", caught.exception.message)

    def test_an_external_target_must_be_a_hook_symbol(self):
        chosen = dataclasses.replace(CHOSEN, exported=CHOSEN.exported[:2])
        with self.assertRaises(resident.ResidentPatchError) as caught:
            resident.check_blob(real_blob(), chosen)
        self.assertIn("cible", caught.exception.message)

    def test_a_missing_file_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(resident.ResidentPatchError) as caught:
                resident.load_blob(CHOSEN, pathlib.Path(folder))
        self.assertEqual(caught.exception.code, resident.BLOB_MISMATCH)


class Hook(unittest.TestCase):
    def setUp(self):
        rom = upstream()
        self.payload, self.meta = rom.load_payload()
        self.fields = rom.inject.CONFIG_FIELDS

    def refused(self, payload=None, meta=None, fields=None, chosen=CHOSEN):
        with self.assertRaises(resident.ResidentPatchError) as caught:
            resident.check_hook(self.payload if payload is None else payload,
                                self.meta if meta is None else meta,
                                self.fields if fields is None else fields, chosen)
        self.assertEqual(caught.exception.code, resident.HOOK_MISMATCH)

    def test_another_payload_is_refused(self):
        self.refused(payload=self.payload[:-1] + b"\x01")

    def test_another_version_is_refused(self):
        self.refused(meta={**self.meta, "payload_version": 37})

    def test_a_moved_symbol_is_refused(self):
        for name, addr in CHOSEN.exported:
            self.refused(meta={**self.meta, "symbols": {**self.meta["symbols"], name: addr + 2}})

    def test_a_reordered_config_is_refused(self):
        self.refused(fields=tuple(f for f in self.fields if f != "pad_held"))

    def test_a_block_away_from_the_payload_end_is_refused(self):
        self.refused(chosen=dataclasses.replace(CHOSEN, load_addr=CHOSEN.load_addr + 4))


class Options(unittest.TestCase):
    def test_the_x7_options_pass(self):
        resident.check_options(dict(CHOSEN.requires), CHOSEN)

    def test_any_other_base_is_refused(self):
        for key, _value in CHOSEN.requires:
            options = dict(CHOSEN.requires)
            for broken in (None, "autre"):
                options[key] = broken
                with self.assertRaises(resident.ResidentPatchError) as caught:
                    resident.check_options(options, CHOSEN)
                self.assertEqual(caught.exception.code, resident.BASE_MISMATCH)


class Arm9(unittest.TestCase):
    BLOB = bytes(range(32))

    def test_the_block_goes_between_the_payload_and_the_list(self):
        chosen = small_set()
        arm9 = synthetic_arm9(chosen)
        out = resident.patch_arm9(arm9, self.BLOB, chosen)
        n = len(self.BLOB)
        self.assertEqual(len(out), len(arm9) + n)
        self.assertEqual(out[LIST_OFF:LIST_OFF + n], self.BLOB)
        self.assertEqual(out[LIST_OFF - SMALL_PAYLOAD:LIST_OFF], arm9[LIST_OFF - SMALL_PAYLOAD:LIST_OFF])
        list_addr, list_end = struct.unpack_from("<II", out, resident.AUTOLOAD_LIST)
        self.assertEqual((list_addr, list_end),
                         (resident.ARM9_RAM + LIST_OFF + n, resident.ARM9_RAM + LIST_OFF + n + 36))
        entries = [struct.unpack_from("<III", out, LIST_OFF + n + 12 * i) for i in range(3)]
        self.assertEqual(entries[2], (chosen.payload_addr, SMALL_PAYLOAD + n, 0))
        self.assertEqual(entries[:2], [(0x01FF8000, 1568, 0), (0x027E0000, 96, 32)])

    def test_only_the_expected_bytes_change(self):
        chosen = small_set()
        arm9 = synthetic_arm9(chosen)
        out = resident.patch_arm9(arm9, self.BLOB, chosen)
        n = len(self.BLOB)
        moved = out[:LIST_OFF] + out[LIST_OFF + n:]
        changed = [i for i in range(len(arm9)) if arm9[i] != moved[i]]
        site = chosen.main_loop_site - resident.ARM9_RAM
        allowed = set(range(resident.AUTOLOAD_LIST, resident.AUTOLOAD_LIST + 8)) | set(range(site, site + 4)) \
            | set(range(LIST_OFF + 28, LIST_OFF + 32))
        self.assertTrue(changed)
        self.assertLessEqual(set(changed), allowed)
        self.assertEqual(out[site:site + 4], chosen.bl_after)

    def test_the_input_is_not_altered(self):
        arm9 = synthetic_arm9()
        copy_before = bytes(arm9)
        resident.patch_arm9(arm9, self.BLOB, small_set())
        self.assertEqual(arm9, copy_before)

    def refused(self, arm9, code, chosen=None, blob=None):
        with self.assertRaises(resident.ResidentPatchError) as caught:
            resident.patch_arm9(arm9, self.BLOB if blob is None else blob, chosen or small_set())
        self.assertEqual(caught.exception.code, code)

    def test_a_compressed_arm9_is_refused(self):
        self.refused(synthetic_arm9(compressed=0x1234), resident.LAYOUT_UNEXPECTED)

    def test_a_short_arm9_is_refused(self):
        self.refused(b"\0" * 0x100, resident.LAYOUT_UNEXPECTED)

    def test_two_entries_are_refused(self):
        self.refused(synthetic_arm9(entries=((0x01FF8000, 1568, 0), (0x027E0000, 96, 32))),
                     resident.LAYOUT_UNEXPECTED)

    def test_a_fourth_entry_is_refused(self):
        chosen = small_set()
        entries = ((0x01FF8000, 1568, 0), (0x027E0000, 96, 32), (chosen.payload_addr, SMALL_PAYLOAD, 0),
                   (0x01FFF000, 16, 0))
        self.refused(synthetic_arm9(chosen, entries=entries), resident.LAYOUT_UNEXPECTED)

    def test_another_last_entry_is_refused(self):
        chosen = small_set()
        for entry in ((chosen.payload_addr, SMALL_PAYLOAD + 4, 0), (chosen.payload_addr + 4, SMALL_PAYLOAD, 0),
                      (chosen.payload_addr, SMALL_PAYLOAD, 4)):
            self.refused(synthetic_arm9(entries=((0x01FF8000, 1568, 0), (0x027E0000, 96, 32), entry)),
                         resident.LAYOUT_UNEXPECTED)

    def test_a_missing_payload_is_refused(self):
        self.refused(synthetic_arm9(magic=b"XXXX"), resident.LAYOUT_UNEXPECTED)
        self.refused(synthetic_arm9(version=35), resident.LAYOUT_UNEXPECTED)

    def test_an_itcm_overflow_is_refused(self):
        chosen = small_set()
        too_big = b"\0" * (chosen.itcm_end - chosen.load_addr + 4)
        self.refused(synthetic_arm9(chosen), resident.ITCM_OVERFLOW, chosen, too_big)

    def test_the_real_block_fits_the_real_layout_exactly(self):
        self.assertEqual(CHOSEN.itcm_end - CHOSEN.load_addr - CHOSEN.blob_size, 1104)

    def test_an_unexpected_loop_call_is_refused(self):
        self.refused(synthetic_arm9(bl=b"\0\0\0\0"), resident.SITE_UNEXPECTED)

    def test_incoherent_branches_are_refused(self):
        chosen = small_set(bl_after=CHOSEN.bl_after)
        self.refused(synthetic_arm9(chosen), resident.SITE_UNEXPECTED, chosen)

    def test_a_second_application_is_refused(self):
        chosen = small_set()
        once = resident.patch_arm9(synthetic_arm9(chosen), self.BLOB, chosen)
        with self.assertRaises(resident.ResidentPatchError):
            resident.patch_arm9(once, self.BLOB, chosen)


class Apply(unittest.TestCase):
    def test_another_base_is_refused_before_anything_is_read(self):
        with mock.patch.object(resident, "load_blob") as loader:
            with self.assertRaises(resident.ResidentPatchError) as caught:
                resident.apply(b"pas une sortie x7", CHOSEN)
        self.assertEqual(caught.exception.code, resident.BASE_MISMATCH)
        loader.assert_not_called()

    def test_a_wrong_blob_is_refused_with_the_right_base(self):
        base = b"base"
        chosen = dataclasses.replace(CHOSEN, base_sha256=sha256(base))
        with self.assertRaises(resident.ResidentPatchError) as caught:
            resident.apply(base, chosen, blob=b"\0" * 832)
        self.assertEqual(caught.exception.code, resident.BLOB_MISMATCH)


class Verify(unittest.TestCase):
    """La relecture, sur des ROM decodees simulees : seul l'ARM9 peut differer."""

    PARTS = ("files", "arm7", "arm9OverlayTable", "arm7OverlayTable", "iconBanner", "arm9PostData")

    def decoded(self, arm9=b"neuf", **changes):
        fields = {name: f"{name}-base" for name in self.PARTS}
        fields.update(changes)
        return types.SimpleNamespace(arm9=arm9, **fields)

    def run_verify(self, out_rom, chosen, out=b"sortie"):
        roms = {b"base": self.decoded(arm9=b"ancien"), out: out_rom}
        with mock.patch("ndspy.rom.NintendoDSRom", side_effect=lambda data: roms[data]):
            resident.verify(out, b"base", b"neuf", chosen)

    def test_only_the_arm9_may_change(self):
        self.run_verify(self.decoded(), dataclasses.replace(CHOSEN, result_sha256=None))

    def test_any_other_change_is_refused(self):
        for part in self.PARTS:
            with self.assertRaises(resident.ResidentPatchError) as caught:
                self.run_verify(self.decoded(**{part: "autre"}), dataclasses.replace(CHOSEN, result_sha256=None))
            self.assertEqual(caught.exception.code, resident.NOT_APPLIED)

    def test_an_arm9_other_than_the_patched_one_is_refused(self):
        with self.assertRaises(resident.ResidentPatchError):
            self.run_verify(self.decoded(arm9=b"autre"), dataclasses.replace(CHOSEN, result_sha256=None))

    def test_the_expected_output_fingerprint_is_enforced(self):
        self.run_verify(self.decoded(), dataclasses.replace(CHOSEN, result_sha256=sha256(b"sortie")))
        with self.assertRaises(resident.ResidentPatchError) as caught:
            self.run_verify(self.decoded(), CHOSEN)
        self.assertEqual(caught.exception.code, resident.NOT_APPLIED)


class AdapterPath(unittest.TestCase):
    def setUp(self):
        self.adapter = get_adapter("hgss_1screen")
        x8 = next(v for v in Registry.load().variants if v.id == "crossover-x8")
        self.options = {**copy.deepcopy(Registry.load().profiles[0].transform), **x8.transform}

    def test_preflight_names_the_resident_set(self):
        versions = self.adapter.preflight(self.options)
        self.assertEqual(versions["resident_patch_set"], resident.POKEGEAR_PHONE_SWAP)
        self.assertEqual(versions["code_patch_set"], "battle-grid-2x2")

    def test_preflight_without_the_key_has_no_resident_set(self):
        del self.options["resident_patch_set"]
        self.assertNotIn("resident_patch_set", self.adapter.preflight(self.options))

    def test_an_unknown_set_is_refused(self):
        self.options["resident_patch_set"] = "autre"
        with self.assertRaises(Refusal) as caught:
            self.adapter.preflight(self.options)
        self.assertEqual(caught.exception.code, "PROFILE_OPTION_INVALID")

    def test_another_base_is_refused_at_preflight(self):
        self.options["resource_set"] = None
        with self.assertRaises(Refusal) as caught:
            self.adapter.preflight(self.options)
        self.assertEqual(caught.exception.code, resident.BASE_MISMATCH)

    def test_a_missing_blob_is_refused_at_preflight(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.object(resident, "RESIDENT_ROOT", pathlib.Path(folder)):
                with mock.patch.object(resident.load_blob, "__defaults__", (pathlib.Path(folder),)):
                    with self.assertRaises(Refusal) as caught:
                        self.adapter.preflight(self.options)
        self.assertEqual(caught.exception.code, resident.BLOB_MISMATCH)

    def test_another_hook_is_refused_at_preflight(self):
        rom = upstream()
        payload, meta = rom.load_payload()
        with mock.patch.object(rom, "load_payload", return_value=(payload[:-1] + b"", meta)):
            with self.assertRaises(Refusal) as caught:
                self.adapter.preflight(self.options)
        self.assertEqual(caught.exception.code, resident.HOOK_MISMATCH)

    def test_without_the_key_the_output_is_untouched(self):
        data = b"sortie x7"
        self.assertIs(adapter.Hgss1ScreenAdapter._apply_resident(data, [].append, {}), data)

    def test_the_block_comes_last_after_the_resources(self):
        order = []
        with mock.patch.object(adapter.Hgss1ScreenAdapter, "_patch",
                               side_effect=lambda *a, **k: order.append("patch") or b"x7a"), \
                mock.patch.object(adapter.Hgss1ScreenAdapter, "_apply_resources",
                                  side_effect=lambda out, log, t: order.append("resources") or b"x7"), \
                mock.patch.object(resident, "apply",
                                  side_effect=lambda out, chosen: order.append(("resident", out)) or b"x8"):
            result = self.adapter.convert(b"in", self.options)
        self.assertEqual(order, ["patch", "resources", ("resident", b"x7")])
        self.assertEqual(result.data, b"x8")
        self.assertEqual(result.degradations, ())
        self.assertTrue(any("Resident" in line for line in result.log))

    def test_a_resident_error_becomes_a_refusal(self):
        error = resident.ResidentPatchError(resident.BASE_MISMATCH, "base")
        with mock.patch.object(resident, "apply", side_effect=error):
            with self.assertRaises(Refusal) as caught:
                adapter.Hgss1ScreenAdapter._apply_resident(b"x7", [].append, self.options)
        self.assertEqual(caught.exception.code, resident.BASE_MISMATCH)

    def test_an_unexpected_error_is_an_adapter_failure(self):
        with mock.patch.object(resident, "apply", side_effect=struct.error("x")):
            with self.assertRaises(EngineFailure) as caught:
                adapter.Hgss1ScreenAdapter._apply_resident(b"x7", [].append, self.options)
        self.assertEqual(caught.exception.code, "ADAPTER_FAILED")

    def test_the_log_line_is_not_a_degradation(self):
        line = (f"  Resident : {resident.POKEGEAR_PHONE_SWAP}, 832 bytes at 0x01fff870, "
                "main loop 0x02000db0 -> 0x01fff870")
        self.assertEqual(adapter.find_degradations([line]), ())


class Catalogue(unittest.TestCase):
    def setUp(self):
        self.registry = Registry.load()
        self.x7 = next(v for v in self.registry.variants if v.id == "crossover-x7")
        self.x8 = next(v for v in self.registry.variants if v.id == "crossover-x8")

    def test_x8_is_experimental_and_x7_stays_the_default(self):
        self.assertEqual(self.x8.status, EXPERIMENTAL)
        self.assertEqual(self.registry.profiles[0].default_variant, "crossover-x7")

    def test_x8_is_x7_plus_the_resident_set(self):
        self.assertEqual(self.x8.transform, {**self.x7.transform,
                                             "resident_patch_set": resident.POKEGEAR_PHONE_SWAP})

    def test_x8_output_is_the_poc_rom(self):
        self.assertEqual((self.x8.output_size, self.x8.output_sha256), (127474888, X8))
        self.assertEqual(self.x7.output_sha256, X7)

    def test_x8_output_belongs_to_no_other_variant(self):
        outputs = [v.output_sha256 for v in self.registry.variants]
        self.assertEqual(len(outputs), len(set(outputs)))

    def test_only_x8_declares_a_resident_set(self):
        """x8 : le seul bloc resident en ITCM ; x9 : la barre des attaques (RAM, hgss_movebar), rien d'autre."""
        from osc.adapters import hgss_movebar
        declared = {v.id: v.transform["resident_patch_set"] for v in self.registry.variants
                    if "resident_patch_set" in v.transform}
        self.assertEqual(sorted(declared), ["crossover-x8", "crossover-x9"])
        self.assertIn(declared["crossover-x8"], resident.PATCH_SETS)
        self.assertIn(declared["crossover-x9"], hgss_movebar.PATCH_SETS)
        self.assertNotIn(declared["crossover-x9"], resident.PATCH_SETS)
        self.assertNotIn("resident_patch_set", self.registry.profiles[0].transform)


class Rollback(unittest.TestCase):
    """Retirer le fichier de x8 suffit : x8 disparait, rien d'autre ne bouge."""

    def test_without_its_file_x8_is_unknown_and_x7_unchanged(self):
        from osc import registry as reg
        with tempfile.TemporaryDirectory() as folder:
            target = pathlib.Path(folder)
            for path in reg.PROFILES_DIR.rglob("*.toml"):
                if path.name != "IPKF-f0901656-crossover-x8.toml":
                    dest = target / path.relative_to(reg.PROFILES_DIR)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(path.read_bytes())
            without = Registry.load(target)
        full = Registry.load()
        self.assertNotIn("crossover-x8", [v.id for v in without.variants])
        self.assertEqual([(v.id, v.output_sha256, v.transform) for v in without.variants],
                         [(v.id, v.output_sha256, v.transform) for v in full.variants if v.id != "crossover-x8"])
        self.assertEqual(without.profiles[0].default_variant, "crossover-x7")


if __name__ == "__main__":
    unittest.main()
