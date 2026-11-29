"""Remplacement en place : NARC synthetiques, jamais la ROM privee."""

import dataclasses
import hashlib
import struct
import unittest
from unittest import mock

import ndspy.fnt
import ndspy.lz10
import ndspy.narc

from osc import resources
from osc.adapters import hgss_resources
from osc.resources import MemberCheck, MemberEdit, ResourceError, ResourceSet


def sha(data):
    return hashlib.sha256(data).hexdigest()


def nitro(file_tag, section):
    size = 16 + len(section)
    return file_tag + struct.pack("<HHIHH", 0xFEFF, 0x0100, size, 16, 1) + section


def nscr(cells, width=256, height=128, mode=0):
    data = struct.pack(f"<{len(cells)}H", *cells)
    return nitro(b"RCSN", b"NRCS" + struct.pack("<IHHII", 20 + len(data), width, height, mode, len(data)) + data)


def ncgr(tiles, depth=3):
    head = struct.pack("<IHHIHHIII", 32 + len(tiles), 0xFFFF, 0xFFFF, depth, 16, 0, 0, len(tiles), 24)
    return nitro(b"RGCN", b"RAHC" + head + tiles)


def narc(members, trailing=b""):
    """Membres alignes sur 4 octets, bourres de 0xFF, comme les archives du jeu."""
    body, entries = bytearray(), []
    for member in members:
        entries.append((len(body), len(body) + len(member)))
        body += member
        body += b"\xff" * (-len(body) % 4)
    body += trailing
    btaf = b"BTAF" + struct.pack("<IHH", 12 + 8 * len(members), len(members), 0)
    btaf += b"".join(struct.pack("<II", *entry) for entry in entries)
    btnf = b"BTNF" + struct.pack("<IIHH", 16, 4, 0, 1)
    gmif = b"GMIF" + struct.pack("<I", 8 + len(body)) + bytes(body)
    total = 16 + len(btaf) + len(btnf) + len(gmif)
    return b"NARC" + struct.pack("<HHIHH", 0xFFFE, 0x0100, total, 16, 3) + btaf + btnf + gmif


def rom_with(archive):
    """Image minimale : en-tete, table de noms, table de fichiers, un seul NARC."""
    leaf = ndspy.fnt.Folder(files=["4"], firstID=0)
    root = ndspy.fnt.Folder(folders=[("a", ndspy.fnt.Folder(folders=[("0", ndspy.fnt.Folder(folders=[("1", leaf)]))]))])
    names = ndspy.fnt.save(root)
    fnt_at, fat_at, file_at = 0x200, 0x200 + len(names), 0x200 + len(names) + 8
    header = bytearray(0x200)
    struct.pack_into("<IIII", header, 0x40, fnt_at, len(names), fat_at, 8)
    return bytes(header) + names + struct.pack("<II", file_at, file_at + len(archive)) + archive + b"\xff" * 32


class Fixture:
    def __init__(self):
        self.cells = [0xE000] * 512
        for index in range(136, 200):
            self.cells[index] = 0xE000 + (index % 7) + (0x400 if index % 2 else 0x800)
        self.screen = ndspy.lz10.compress(nscr(self.cells))
        self.tile_data = bytes(range(1, 129)) * 4
        self.tiles = ndspy.lz10.compress(ncgr(self.tile_data))
        self.band_tiles = ndspy.lz10.compress(ncgr(bytes(32) + b"\x11" * 96))
        members = [b"%03d" % i * (4 + i % 5) for i in range(78)]
        members[12], members[13], members[64] = self.band_tiles, self.screen, self.tiles
        self.members = members
        self.archive = narc(members)
        self.rules = ResourceSet("a/0/1/4", 78, (
            MemberEdit(13, sha(self.screen), resources.clear_screen),
            MemberEdit(64, sha(self.tiles), resources.clear_tiles)),
            (MemberCheck(12, sha(self.band_tiles), resources.require_blank_first_tile),))


class Replace(unittest.TestCase):
    def setUp(self):
        self.fix = Fixture()
        self.out, self.changes = resources.rewrite_members(self.fix.archive, self.fix.rules)
        self.before = resources.read_layout(self.fix.archive)
        self.after = resources.read_layout(self.out)

    def member(self, layout, data, index):
        start, end = layout.entries[index]
        return data[layout.data + start:layout.data + end]

    def test_the_archive_keeps_its_size(self):
        self.assertEqual(len(self.out), len(self.fix.archive))

    def test_all_members_stay_present(self):
        self.assertEqual(len(self.after.entries), 78)

    def test_no_member_moves(self):
        self.assertEqual([e[0] for e in self.after.entries], [e[0] for e in self.before.entries])

    def test_other_members_are_identical(self):
        for index in set(range(78)) - {13, 64}:
            self.assertEqual(self.member(self.after, self.out, index),
                             self.member(self.before, self.fix.archive, index), index)
            self.assertEqual(self.after.entries[index], self.before.entries[index], index)

    def test_declared_length_is_the_real_one(self):
        for index, old, new in self.changes:
            start, end = self.after.entries[index]
            self.assertEqual(end - start, new)
            self.assertLessEqual(new, old)

    def test_freed_space_holds_the_padding_byte(self):
        for index, old, new in self.changes:
            start, _end = self.after.entries[index]
            gap = self.out[self.after.data + start + new:self.after.data + start + old]
            self.assertEqual(gap, b"\xff" * (old - new))

    def test_only_the_two_slots_and_their_entries_change(self):
        allowed = set()
        for index, old, _new in self.changes:
            start = self.before.entries[index][0]
            allowed |= set(range(self.before.data + start, self.before.data + start + old))
            entry = self.before.btaf + 12 + index * 8 + 4
            allowed |= set(range(entry, entry + 4))
        changed = {i for i, (a, b) in enumerate(zip(self.fix.archive, self.out)) if a != b}
        self.assertTrue(changed)
        self.assertLessEqual(changed, allowed)

    def test_an_ordinary_reader_finds_the_same_members(self):
        read = ndspy.narc.NARC(self.out)
        self.assertEqual(len(read.files), 78)
        self.assertEqual(ndspy.lz10.decompress(bytes(read.files[13]))[:16],
                         ndspy.lz10.decompress(self.fix.screen)[:16])

    def test_map_keeps_size_and_palette_and_loses_tiles_and_mirrors(self):
        plain = ndspy.lz10.decompress(self.member(self.after, self.out, 13))
        original = ndspy.lz10.decompress(self.fix.screen)
        self.assertEqual(len(plain), len(original))
        self.assertEqual(plain[:36], original[:36])
        cells = struct.unpack("<512H", plain[36:])
        self.assertEqual(set(cells), {0xE000})

    def test_cells_outside_the_band_are_untouched(self):
        plain = ndspy.lz10.decompress(self.member(self.after, self.out, 13))
        original = ndspy.lz10.decompress(self.fix.screen)
        self.assertEqual(plain[:36 + 136 * 2], original[:36 + 136 * 2])
        self.assertEqual(plain[36 + 200 * 2:], original[36 + 200 * 2:])

    def test_tiles_are_blank_with_the_same_header(self):
        plain = ndspy.lz10.decompress(self.member(self.after, self.out, 64))
        original = ndspy.lz10.decompress(self.fix.tiles)
        self.assertEqual(len(plain), len(original))
        self.assertEqual(plain[:48], original[:48])
        self.assertEqual(set(plain[48:]), {0})

    def test_result_is_reproducible(self):
        self.assertEqual(resources.rewrite_members(self.fix.archive, self.fix.rules)[0], self.out)

    def test_the_tiles_member_is_never_rewritten(self):
        self.assertEqual([c[0] for c in self.changes], [13, 64])

    def test_the_input_is_left_alone(self):
        self.assertEqual(self.fix.archive, narc(self.fix.members))


class Refused(unittest.TestCase):
    def setUp(self):
        self.fix = Fixture()

    def assert_code(self, code, data=None, rules=None):
        with self.assertRaises(ResourceError) as caught:
            resources.rewrite_members(self.fix.archive if data is None else data, rules or self.fix.rules)
        self.assertEqual(caught.exception.code, code)

    def test_unexpected_hash_on_each_edited_member(self):
        for index in (13, 64):
            members = list(self.fix.members)
            member = bytearray(members[index])
            member[6] ^= 1
            members[index] = bytes(member)
            self.assert_code(resources.HASH_MISMATCH, narc(members))

    def test_unexpected_hash_on_the_kept_tiles(self):
        members = list(self.fix.members)
        members[12] = ndspy.lz10.compress(ncgr(bytes(64)))
        self.assert_code(resources.HASH_MISMATCH, narc(members))

    def test_kept_tiles_must_start_with_a_transparent_tile(self):
        visible = ndspy.lz10.compress(ncgr(b"\x11" * 64))
        members = list(self.fix.members)
        members[12] = visible
        rules = ResourceSet("a/0/1/4", 78, self.fix.rules.edits,
                            (MemberCheck(12, sha(visible), resources.require_blank_first_tile),))
        self.assert_code(resources.CHECK_FAILED, narc(members), rules)

    def test_kept_tiles_must_be_four_bits(self):
        other = ndspy.lz10.compress(ncgr(bytes(64), depth=4))
        members = list(self.fix.members)
        members[12] = other
        rules = ResourceSet("a/0/1/4", 78, self.fix.rules.edits,
                            (MemberCheck(12, sha(other), resources.require_blank_first_tile),))
        self.assert_code(resources.FORMAT_INVALID, narc(members), rules)

    def test_member_count_is_exact(self):
        self.assert_code(resources.FORMAT_INVALID, narc(self.fix.members[:77]))

    def test_index_outside_the_archive(self):
        rules = ResourceSet("a/0/1/4", 78, (MemberEdit(78, "0" * 64, resources.clear_screen),))
        self.assert_code(resources.INDEX_INVALID, rules=rules)

    def test_negative_index(self):
        rules = ResourceSet("a/0/1/4", 78, (MemberEdit(-1, "0" * 64, resources.clear_screen),))
        self.assert_code(resources.INDEX_INVALID, rules=rules)

    def test_same_member_twice(self):
        edit = self.fix.rules.edits[0]
        self.assert_code(resources.INDEX_INVALID, rules=ResourceSet("a/0/1/4", 78, (edit, edit)))

    def test_empty_edit_list(self):
        self.assert_code(resources.INDEX_INVALID, rules=ResourceSet("a/0/1/4", 78, ()))

    def test_a_member_that_grows_is_refused_and_nothing_moves(self):
        grow = lambda member: member + b"\x00"
        edit = MemberEdit(13, sha(self.fix.screen), grow)
        self.assert_code(resources.TOO_LARGE, rules=ResourceSet("a/0/1/4", 78, (edit,)))

    def test_same_length_is_accepted(self):
        edit = MemberEdit(13, sha(self.fix.screen), lambda member: b"\x10" + member[1:])
        out, changes = resources.rewrite_members(self.fix.archive, ResourceSet("a/0/1/4", 78, (edit,)))
        self.assertEqual(changes[0][1], changes[0][2])
        self.assertEqual(len(out), len(self.fix.archive))

    def test_a_rewrite_touching_the_size_of_plain_data_is_refused(self):
        with self.assertRaises(ResourceError) as caught:
            resources._rewritten(self.fix.screen, lambda plain: plain.extend(b"\x00"))
        self.assertEqual(caught.exception.code, resources.CHECK_FAILED)

    def test_a_stream_that_does_not_read_back_is_refused(self):
        with mock.patch("ndspy.lz10.compress", return_value=ndspy.lz10.compress(b"autre")):
            with self.assertRaises(ResourceError) as caught:
                resources.clear_tiles(self.fix.tiles)
        self.assertEqual(caught.exception.code, resources.CHECK_FAILED)

    def test_any_change_outside_the_slots_is_refused(self):
        with mock.patch.object(resources, "_masked", side_effect=[b"apres", b"avant"]):
            self.assert_code(resources.CHECK_FAILED)

    def test_a_moved_member_is_refused(self):
        real = resources.read_layout(self.fix.archive)
        shifted = dataclasses.replace(real, entries=((4, 8),) + real.entries[1:])
        with mock.patch.object(resources, "read_layout", side_effect=[real, shifted]):
            self.assert_code(resources.CHECK_FAILED)

    def test_wrong_file_byte_order(self):
        plain = bytearray(nscr([0] * 512))
        plain[4:6] = b"\xfe\xff"
        with self.assertRaises(ResourceError):
            resources.clear_screen(ndspy.lz10.compress(bytes(plain)))

    def test_no_tiles_at_all(self):
        with self.assertRaises(ResourceError):
            resources.clear_tiles(ndspy.lz10.compress(ncgr(b"")))

    def test_uncompressed_member(self):
        with self.assertRaises(ResourceError) as caught:
            resources.clear_screen(nscr([0] * 512))
        self.assertEqual(caught.exception.code, resources.FORMAT_INVALID)

    def test_corrupt_stream(self):
        with self.assertRaises(ResourceError) as caught:
            resources.clear_screen(b"\x10\xff\xff\xff\xff")
        self.assertEqual(caught.exception.code, resources.FORMAT_INVALID)

    def test_wrong_file_type(self):
        for rewrite, member in ((resources.clear_screen, self.fix.tiles),
                                (resources.clear_tiles, self.fix.screen)):
            with self.assertRaises(ResourceError) as caught:
                rewrite(member)
            self.assertEqual(caught.exception.code, resources.FORMAT_INVALID)

    def test_screen_dimensions_must_match_its_data(self):
        wrong = ndspy.lz10.compress(nscr([0] * 512, width=32))
        with self.assertRaises(ResourceError):
            resources.clear_screen(wrong)

    def test_screen_of_another_mode(self):
        wrong = ndspy.lz10.compress(nscr([0] * 512, mode=1))
        with self.assertRaises(ResourceError):
            resources.clear_screen(wrong)

    def test_truncated_screen(self):
        whole = nscr([0] * 512)
        short = ndspy.lz10.compress(whole[:-2])
        with self.assertRaises(ResourceError):
            resources.clear_screen(short)

    def test_tiles_with_a_wrong_declared_size(self):
        plain = bytearray(ncgr(bytes(64)))
        struct.pack_into("<I", plain, 16 + 24, 128)
        with self.assertRaises(ResourceError) as caught:
            resources.clear_tiles(ndspy.lz10.compress(bytes(plain)))
        self.assertEqual(caught.exception.code, resources.FORMAT_INVALID)

    def test_right_section_in_a_file_of_another_type(self):
        plain = bytearray(nscr([0] * 512))
        plain[:4] = b"RGCN"
        with self.assertRaises(ResourceError) as caught:
            resources.clear_screen(ndspy.lz10.compress(bytes(plain)))
        self.assertIn("RCSN", caught.exception.message)

    def test_right_file_type_with_another_section(self):
        plain = bytearray(nscr([0] * 512))
        plain[16:20] = b"XXXX"
        with self.assertRaises(ResourceError) as caught:
            resources.clear_screen(ndspy.lz10.compress(bytes(plain)))
        self.assertIn("RCSN", caught.exception.message)

    def test_a_section_after_the_tiles_is_kept(self):
        tail = b"SOPC" + bytes(12)
        member = ndspy.lz10.compress(ncgr(b"\x11" * 64) + tail)
        plain = ndspy.lz10.decompress(resources.clear_tiles(member))
        self.assertTrue(plain.endswith(tail))
        self.assertEqual(set(plain[48:48 + 64]), {0})


class Layout(unittest.TestCase):
    def setUp(self):
        self.archive = narc([b"aaaa", b"bb", b"cccc"])

    def refused(self, data):
        with self.assertRaises(ResourceError) as caught:
            resources.read_layout(data)
        self.assertEqual(caught.exception.code, resources.FORMAT_INVALID)

    def test_valid(self):
        self.assertEqual(resources.read_layout(self.archive).entries, ((0, 4), (4, 6), (8, 12)))

    def test_bad_magic(self):
        self.refused(b"CRAN" + self.archive[4:])

    def test_bad_byte_order(self):
        self.refused(self.archive[:4] + b"\xff\xfe" + self.archive[6:])

    def test_declared_size_must_be_exact(self):
        self.refused(self.archive + b"\xff")
        self.refused(self.archive[:-1])

    def test_truncated_header(self):
        self.refused(self.archive[:10])

    def test_section_order(self):
        self.refused(self.archive[:16] + b"BTNF" + self.archive[20:])

    def test_overlapping_members(self):
        broken = bytearray(self.archive)
        struct.pack_into("<I", broken, 16 + 12 + 8, 2)
        self.refused(bytes(broken))

    def test_member_ending_before_its_start(self):
        broken = bytearray(self.archive)
        struct.pack_into("<I", broken, 16 + 12 + 12, 3)
        self.refused(bytes(broken))

    def test_member_past_the_end(self):
        broken = bytearray(self.archive)
        struct.pack_into("<I", broken, 16 + 12 + 16 + 4, 4096)
        self.refused(bytes(broken))

    def test_table_longer_than_its_section(self):
        broken = bytearray(self.archive)
        struct.pack_into("<H", broken, 16 + 8, 40)
        with self.assertRaises(ResourceError) as caught:
            resources.read_layout(bytes(broken))
        self.assertIn("BTAF", caught.exception.message)

    def test_size_field_alone_is_wrong(self):
        broken = bytearray(self.archive)
        struct.pack_into("<I", broken, 8, len(broken) + 4)
        self.refused(bytes(broken))


class Rom(unittest.TestCase):
    def setUp(self):
        self.fix = Fixture()
        self.rom = rom_with(self.fix.archive)

    def test_file_is_found_by_its_path(self):
        start, end = resources.file_range(self.rom, "a/0/1/4")
        self.assertEqual(self.rom[start:end], self.fix.archive)

    def test_apply_keeps_the_image_size_and_touches_only_the_archive(self):
        start, end = resources.file_range(self.rom, "a/0/1/4")
        out, changes = resources.apply(self.rom, self.fix.rules)
        self.assertEqual(len(out), len(self.rom))
        self.assertEqual(out[:start], self.rom[:start])
        self.assertEqual(out[end:], self.rom[end:])
        self.assertNotEqual(out[start:end], self.rom[start:end])
        self.assertEqual(len(changes), 2)

    def test_unknown_path(self):
        rules = ResourceSet("a/0/1/5", 78, self.fix.rules.edits)
        with self.assertRaises(ResourceError) as caught:
            resources.apply(self.rom, rules)
        self.assertEqual(caught.exception.code, resources.FORMAT_INVALID)
        self.assertIn("absent", caught.exception.message)

    def test_file_past_the_end_of_the_table(self):
        broken = bytearray(self.rom)
        struct.pack_into("<I", broken, 0x4C, 0)
        with self.assertRaises(ResourceError) as caught:
            resources.apply(bytes(broken), self.fix.rules)
        self.assertIn("absent", caught.exception.message)

    def test_image_too_short(self):
        with self.assertRaises(ResourceError):
            resources.apply(b"in", self.fix.rules)

    def test_file_outside_the_image(self):
        broken = bytearray(self.rom)
        fat = struct.unpack_from("<I", broken, 0x48)[0]
        struct.pack_into("<I", broken, fat + 4, len(broken) + 1)
        with self.assertRaises(ResourceError) as caught:
            resources.apply(bytes(broken), self.fix.rules)
        self.assertIn("hors de la ROM", caught.exception.message)


class HgssData(unittest.TestCase):
    def setUp(self):
        self.chosen = hgss_resources.RESOURCE_SETS[hgss_resources.XMENU_NO_BAND]

    def test_archive_and_members(self):
        self.assertEqual(self.chosen.path, "a/0/1/4")
        self.assertEqual(self.chosen.members, 78)
        self.assertEqual([e.index for e in self.chosen.edits], [13, 64])

    def test_each_member_gets_the_right_rewrite(self):
        self.assertIs(self.chosen.edits[0].rewrite, resources.clear_screen)
        self.assertIs(self.chosen.edits[1].rewrite, resources.clear_tiles)

    def test_audited_hashes(self):
        self.assertEqual(self.chosen.edits[0].sha256[:16], "d4e01f1489a291e5")
        self.assertEqual(self.chosen.edits[1].sha256[:16], "206dfd00fba679ed")

    def test_band_tiles_are_guarded_and_never_edited(self):
        self.assertEqual([c.index for c in self.chosen.checks], [12])
        self.assertEqual(self.chosen.checks[0].sha256[:16], "14d39c7c63a90154")
        self.assertIs(self.chosen.checks[0].check, resources.require_blank_first_tile)
        self.assertNotIn(12, [e.index for e in self.chosen.edits])


if __name__ == "__main__":
    unittest.main()
