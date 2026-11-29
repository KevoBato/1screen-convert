"""Le correctif de navigation : la grille vient de ses octets, jamais d'une copie du tableau."""

import dataclasses
import hashlib
import struct
import types
import unittest
from unittest import mock

from osc.adapters import hgss_1screen as adapter
from osc.adapters import hgss_code as code
from osc.ui import gba_compact_grid as grid

from . import test_ui_gba_compact

CHOSEN = code.PATCH_SETS[code.BATTLE_GRID]
UP, DOWN, LEFT, RIGHT = "haut", "bas", "gauche", "droite"
KEYS = (UP, DOWN, LEFT, RIGHT)
FIGHT, BAG, POKEMON, RUN = 0, 1, 2, 3
POSITION = {FIGHT: (0, 0), BAG: (0, 1), POKEMON: (1, 0), RUN: (1, 1)}
CELL = {place: command for command, place in POSITION.items()}
CURSOR_ARRAY = CHOSEN.edits[:3]
RUN_UP, FIGHT_JUMP = CHOSEN.edits[3:]


def before(edit):
    return edit.before


def after(edit):
    return edit.after


def cells(side):
    return b"".join(struct.pack("<H", side(edit)) for edit in CURSOR_ARRAY)


def immediate(word):
    return word & 0xFF


def check_key(row, col, key, cursor):
    """0x0226A70C : pas de bouclage, 0xFF se saute, meme commande ne bouge pas."""
    def cell(r, c):
        return cursor[r * 3 + c]
    start = row, col
    step_row, step_col = {UP: (-1, 0), DOWN: (1, 0), LEFT: (0, -1), RIGHT: (0, 1)}[key]
    row = min(max(row + step_row, 0), 1)
    col = min(max(col + step_col, 0), 2)
    while cell(row, col) == 0xFF:
        row += step_row
        col += step_col
        if not (0 <= row < 2 and 0 <= col < 3):
            row, col = start
            break
    if cell(*start) == cell(row, col):
        return start
    return row, col


def step(state, key, cursor, blocked_up, jumper):
    """0x02269ABC : Haut bloque sur une commande, sauts depuis une autre."""
    command = cursor[state[0] * 3 + state[1]]
    if command == blocked_up and key == UP:
        return state
    moved = check_key(*state, key, cursor)
    if moved == state and command == jumper:
        if key == LEFT:
            return 1, 0
        if key == RIGHT:
            return 1, 2
    return moved


def expected(command, key):
    row, col = POSITION[command]
    row = {UP: 0, DOWN: 1}.get(key, row)
    col = {LEFT: 0, RIGHT: 1}.get(key, col)
    return CELL[row, col]


def reachable(cursor, blocked_up, jumper):
    seen, waiting = {(0, 0)}, [(0, 0)]
    while waiting:
        state = waiting.pop()
        for key in KEYS:
            target = step(state, key, cursor, blocked_up, jumper)
            if target not in seen:
                seen.add(target)
                waiting.append(target)
    return sorted(seen)


def failures(cursor, blocked_up, jumper):
    out = []
    for state in reachable(cursor, blocked_up, jumper):
        command = cursor[state[0] * 3 + state[1]]
        for key in KEYS:
            row, col = step(state, key, cursor, blocked_up, jumper)
            if cursor[row * 3 + col] != expected(command, key):
                out.append((command, key))
    return out


PATCHED = (cells(after), immediate(RUN_UP.after), immediate(FIGHT_JUMP.after))
NATIVE = (cells(before), immediate(RUN_UP.before), immediate(FIGHT_JUMP.before))


def sized(chosen=CHOSEN):
    """Un faux overlay et son jeu de correctifs, avec de vraies empreintes."""
    data = bytearray(0x40000)
    for edit in chosen.edits:
        struct.pack_into("<H", data, edit.offset, edit.before)
    fixed = bytearray(data)
    for edit in chosen.edits:
        struct.pack_into("<H", fixed, edit.offset, edit.after)
    return bytes(data), bytes(fixed), dataclasses.replace(
        chosen, overlay_size=len(data), overlay_sha256=hashlib.sha256(bytes(data)).hexdigest(),
        patched_sha256=hashlib.sha256(bytes(fixed)).hexdigest())


def fake_upstream():
    payload = bytes(0x104) + CHOSEN.hook_before + bytes(10)
    rom = types.SimpleNamespace(
        sites=types.SimpleNamespace(find=lambda modules: ["amont"]),
        load_payload=lambda: (payload, {"meta": 1}),
        table=types.SimpleNamespace(FLIP="FLIP", SITE_INTENT={}))
    labels = types.SimpleNamespace(build=mock.Mock(return_value=b"blob"), _narc_files=mock.Mock())
    return rom, labels, payload


class Data(unittest.TestCase):
    def test_the_cursor_array_is_the_validated_one(self):
        self.assertEqual(cells(before), bytes((0, 0, 0, 1, 3, 2)))
        self.assertEqual(cells(after), bytes((0, 1, 0xFF, 2, 3, 0xFF)))

    def test_the_hook_table_is_the_validated_one(self):
        self.assertEqual(CHOSEN.hook_before, bytes((0, 0, 0, 1, 3, 2)))
        self.assertEqual(CHOSEN.hook_after, bytes((0, 1, 0, 2, 3, 0)))
        self.assertEqual(CHOSEN.hook_offset, 0x104)

    def test_the_offsets_are_the_verified_ones(self):
        self.assertEqual([edit.offset for edit in CHOSEN.edits],
                         [0x36960, 0x36962, 0x36964, 0x32290, 0x322B0])
        self.assertEqual(RUN_UP.offset, 0x02269B70 - 0x022378E0)
        self.assertEqual(FIGHT_JUMP.offset, 0x02269B90 - 0x022378E0)

    def test_exactly_six_overlay_bytes_change(self):
        changed = 0
        for edit in CHOSEN.edits:
            changed += sum(a != b for a, b in zip(struct.pack("<H", edit.before),
                                                  struct.pack("<H", edit.after)))
        self.assertEqual(changed, 6)

    def test_the_two_special_cases_are_compare_instructions(self):
        for edit in (RUN_UP, FIGHT_JUMP):
            self.assertEqual(edit.before >> 8, 0x28)        # cmp r0, #imm
            self.assertEqual(edit.after, 0x28FF)

    def test_no_command_is_ever_255(self):
        self.assertNotIn(0xFF, [CHOSEN.hook_after[i] for i in range(6)])

    def test_the_site_is_the_array_in_ram(self):
        self.assertEqual(CHOSEN.site, 0x022378E0 + CURSOR_ARRAY[0].offset)

    def test_the_park_array_is_not_touched(self):
        park = 0x0226E21C - 0x022378E0
        for edit in CHOSEN.edits:
            self.assertFalse(edit.offset <= park < edit.offset + 2)

    def test_the_overlay_is_the_battle_one(self):
        self.assertEqual(CHOSEN.overlay, 12)
        self.assertEqual(CHOSEN.overlay_size, 226176)

    def test_the_expected_fingerprints(self):
        self.assertTrue(CHOSEN.overlay_sha256.startswith("a4c91349"))
        self.assertTrue(CHOSEN.patched_sha256.startswith("8abb13a7"))
        self.assertTrue(CHOSEN.hook_sha256.startswith("6eda569b"))
        self.assertTrue(CHOSEN.palette_sha256.startswith("21dde45a"))

    def test_the_palette_is_the_battle_one(self):
        self.assertEqual((CHOSEN.palette_archive, CHOSEN.palette_member), ("a/0/1/6", 8))


class Navigation(unittest.TestCase):
    def test_every_key_from_every_command_goes_where_the_grid_says(self):
        self.assertEqual(len(reachable(*PATCHED)), 4)
        self.assertEqual(failures(*PATCHED), [])

    def test_the_sixteen_moves_one_by_one(self):
        table = {FIGHT: (FIGHT, POKEMON, FIGHT, BAG), BAG: (BAG, RUN, FIGHT, BAG),
                 POKEMON: (FIGHT, POKEMON, POKEMON, RUN), RUN: (BAG, RUN, POKEMON, RUN)}
        cursor, blocked, jumper = PATCHED
        for command, targets in table.items():
            for key, target in zip(KEYS, targets):
                row, col = step(POSITION[command], key, cursor, blocked, jumper)
                self.assertEqual(cursor[row * 3 + col], target, (command, key))

    def test_the_dead_column_is_never_reached(self):
        self.assertEqual(reachable(*PATCHED), [(0, 0), (0, 1), (1, 0), (1, 1)])

    def test_the_native_game_would_not_match_the_grid(self):
        self.assertEqual(len(failures(*NATIVE)), 14)

    def test_the_array_alone_is_not_enough(self):
        cursor = cells(after)
        self.assertEqual(sorted(failures(cursor, *NATIVE[1:])), sorted([(RUN, UP), (FIGHT, LEFT)]))

    def test_lifting_only_the_block_leaves_the_jump(self):
        self.assertEqual(failures(cells(after), PATCHED[1], NATIVE[2]), [(FIGHT, LEFT)])

    def test_lifting_only_the_jump_leaves_the_block(self):
        self.assertEqual(failures(cells(after), NATIVE[1], PATCHED[2]), [(RUN, UP)])


class Mapping(unittest.TestCase):
    """Le mot surligne doit etre la commande que A execute."""

    def test_the_hook_shows_the_command_the_game_runs(self):
        for row, col in reachable(*PATCHED):
            index = row * 3 + col
            self.assertEqual(CHOSEN.hook_after[index], PATCHED[0][index])

    def test_each_command_sits_where_the_layer_draws_it(self):
        for command, (row, col) in POSITION.items():
            self.assertEqual((command % 2, command // 2), (col, row))
            self.assertEqual(PATCHED[0][row * 3 + col], command)

    def test_the_drawn_grid_puts_each_word_on_its_logical_cell(self):
        _onescreen, _rom, labels, _themes = adapter._load()
        words = [[command + 1] for command in POSITION]
        items = grid.grid(labels, test_ui_gba_compact.FakeFont(), words)
        for command, (row, col) in POSITION.items():
            x, y, codes, rect = items[command]
            self.assertEqual(codes, words[command])
            self.assertEqual((y, x, rect[0]), (row * 16, grid.TEXT_X[col], grid.CURSOR_X[col]))
            self.assertEqual(rect[1], row * 16 + 3)

    def test_each_command_has_a_single_cell_for_the_cursor_memory(self):
        for command in POSITION:
            self.assertEqual(PATCHED[0].count(bytes((command,))), 1)

    def test_the_first_cell_stays_fight_for_the_rival_menu(self):
        self.assertEqual(PATCHED[0][0], FIGHT)


class OverlayPatch(unittest.TestCase):
    def test_a_valid_overlay_is_patched(self):
        data, fixed, chosen = sized()
        self.assertEqual(code.patched_overlay(data, chosen), fixed)

    def test_a_wrong_size_is_refused_even_with_the_right_hash(self):
        data, _fixed, chosen = sized()
        chosen = dataclasses.replace(chosen, overlay_sha256=hashlib.sha256(data + b"\0").hexdigest())
        with self.assertRaises(code.CodePatchError) as caught:
            code.patched_overlay(data + b"\0", chosen)
        self.assertEqual(caught.exception.code, code.HASH_MISMATCH)

    def test_a_wrong_fingerprint_is_refused(self):
        data, _fixed, chosen = sized()
        changed = data[:-1] + b"\1"
        with self.assertRaises(code.CodePatchError) as caught:
            code.patched_overlay(changed, chosen)
        self.assertEqual(caught.exception.code, code.HASH_MISMATCH)

    def test_the_real_set_refuses_any_other_overlay(self):
        data, _fixed, _chosen = sized()
        with self.assertRaises(code.CodePatchError):
            code.patched_overlay(data, CHOSEN)

    def test_an_unexpected_word_is_refused_even_with_the_right_hash(self):
        data, _fixed, chosen = sized()
        changed = bytearray(data)
        changed[RUN_UP.offset] ^= 1
        chosen = dataclasses.replace(chosen, overlay_sha256=hashlib.sha256(bytes(changed)).hexdigest())
        with self.assertRaises(code.CodePatchError) as caught:
            code.patched_overlay(bytes(changed), chosen)
        self.assertEqual(caught.exception.code, code.CONTENT_MISMATCH)

    def test_an_unexpected_result_is_refused(self):
        data, _fixed, chosen = sized()
        with self.assertRaises(code.CodePatchError) as caught:
            code.patched_overlay(data, dataclasses.replace(chosen, patched_sha256="0" * 64))
        self.assertEqual(caught.exception.code, code.NOT_APPLIED)

    def test_the_site_names_every_edit(self):
        data, _fixed, chosen = sized()
        site = code.overlay_site([("arm9", 0, b""), ("ov012", 0, data)], chosen)
        self.assertEqual(site["module"], "ov012")
        self.assertEqual(site["addr"], chosen.site)
        self.assertEqual(site["patches"], tuple((e.offset, 2, e.after) for e in chosen.edits))

    def test_the_site_needs_the_overlay(self):
        with self.assertRaises(code.CodePatchError) as caught:
            code.overlay_site([("arm9", 0, b"")], CHOSEN)
        self.assertEqual(caught.exception.code, code.NOT_APPLIED)

    def test_the_site_refuses_a_wrong_overlay(self):
        with self.assertRaises(code.CodePatchError):
            code.overlay_site([("ov012", 0, b"\0" * 16)], CHOSEN)


class Payload(unittest.TestCase):
    def chosen(self, payload):
        return dataclasses.replace(CHOSEN, hook_sha256=hashlib.sha256(payload).hexdigest())

    def test_only_the_table_changes(self):
        payload = b"\x11" * 0x104 + CHOSEN.hook_before + b"\x22" * 16
        out = code.patched_payload(payload, self.chosen(payload))
        self.assertEqual(out, b"\x11" * 0x104 + CHOSEN.hook_after + b"\x22" * 16)

    def test_a_wrong_payload_is_refused(self):
        with self.assertRaises(code.CodePatchError) as caught:
            code.patched_payload(b"\0" * 300, CHOSEN)
        self.assertEqual(caught.exception.code, code.HASH_MISMATCH)

    def test_an_unexpected_table_is_refused(self):
        payload = b"\0" * 300
        with self.assertRaises(code.CodePatchError) as caught:
            code.patched_payload(payload, self.chosen(payload))
        self.assertEqual(caught.exception.code, code.CONTENT_MISMATCH)


class Palette(unittest.TestCase):
    def image(self):
        return types.SimpleNamespace(files={7: b"narc"},
                                     filenames=types.SimpleNamespace(idOf=lambda path: 7))

    def labels(self, members):
        return types.SimpleNamespace(_narc_files=lambda archive: members)

    def chosen(self, member):
        return dataclasses.replace(CHOSEN, palette_sha256=hashlib.sha256(member).hexdigest())

    def test_the_expected_palette_passes(self):
        members = [b""] * 8 + [b"palette"]
        code.check_palette(self.image(), self.labels(members), self.chosen(b"palette"))

    def test_another_palette_is_refused(self):
        members = [b""] * 8 + [b"autre"]
        with self.assertRaises(code.CodePatchError) as caught:
            code.check_palette(self.image(), self.labels(members), self.chosen(b"palette"))
        self.assertEqual(caught.exception.code, code.HASH_MISMATCH)

    def test_a_missing_member_is_refused(self):
        with self.assertRaises(code.CodePatchError):
            code.check_palette(self.image(), self.labels([b""] * 8), CHOSEN)


class Verify(unittest.TestCase):
    def rom(self, data, compressed=False):
        overlay = types.SimpleNamespace(data=data, compressed=compressed)
        return types.SimpleNamespace(loadArm9Overlays=lambda: {12: overlay})

    def run_on(self, overlay_rom, chosen):
        with mock.patch("ndspy.rom.NintendoDSRom", return_value=overlay_rom):
            code.verify(b"out", chosen)

    def test_a_patched_uncompressed_overlay_passes(self):
        _data, fixed, chosen = sized()
        self.run_on(self.rom(fixed), chosen)

    def test_the_unpatched_overlay_is_refused(self):
        data, _fixed, chosen = sized()
        with self.assertRaises(code.CodePatchError) as caught:
            self.run_on(self.rom(data), chosen)
        self.assertEqual(caught.exception.code, code.NOT_APPLIED)

    def test_a_compressed_overlay_is_refused(self):
        _data, fixed, chosen = sized()
        with self.assertRaises(code.CodePatchError):
            self.run_on(self.rom(fixed, compressed=True), chosen)


class Applied(unittest.TestCase):
    def test_the_upstream_sites_are_kept_and_the_overlay_added(self):
        rom, labels, _payload = fake_upstream()
        data, _fixed, chosen = sized()
        with code.applied(rom, labels, chosen):
            found = rom.sites.find([("ov012", 0, data)])
        self.assertEqual(found[0], "amont")
        self.assertEqual(found[1]["module"], "ov012")

    def test_the_site_is_rewritten_during_the_patch_only(self):
        rom, labels, _payload = fake_upstream()
        with code.applied(rom, labels, CHOSEN):
            self.assertEqual(rom.table.SITE_INTENT[CHOSEN.site], "FLIP")
        self.assertEqual(rom.table.SITE_INTENT, {})

    def test_the_payload_is_patched_during_the_patch_only(self):
        rom, labels, payload = fake_upstream()
        chosen = dataclasses.replace(CHOSEN, hook_sha256=hashlib.sha256(payload).hexdigest())
        with code.applied(rom, labels, chosen):
            out, meta = rom.load_payload()
        self.assertEqual(out[0x104:0x10A], CHOSEN.hook_after)
        self.assertEqual(meta, {"meta": 1})
        self.assertEqual(rom.load_payload()[0], payload)

    def test_the_palette_is_checked_before_the_labels_are_built(self):
        rom, labels, _payload = fake_upstream()
        upstream = labels.build
        problem = code.CodePatchError(code.HASH_MISMATCH, "Palette.")
        with code.applied(rom, labels, CHOSEN), \
                mock.patch.object(code, "check_palette", side_effect=problem):
            with self.assertRaises(code.CodePatchError):
                labels.build("rom", log=print)
        upstream.assert_not_called()

    def test_the_labels_are_built_with_their_options(self):
        rom, labels, _payload = fake_upstream()
        upstream = labels.build
        with code.applied(rom, labels, CHOSEN), mock.patch.object(code, "check_palette"):
            self.assertEqual(labels.build("rom", log=print, theme="t"), b"blob")
        upstream.assert_called_once_with("rom", log=print, theme="t")

    def test_everything_is_restored_after_a_success(self):
        rom, labels, _payload = fake_upstream()
        before_state = rom.sites.find, rom.load_payload, labels.build
        with code.applied(rom, labels, CHOSEN):
            self.assertIsNot(rom.sites.find, before_state[0])
            self.assertIsNot(rom.load_payload, before_state[1])
            self.assertIsNot(labels.build, before_state[2])
        self.assertEqual((rom.sites.find, rom.load_payload, labels.build), before_state)

    def test_everything_is_restored_after_a_failure(self):
        rom, labels, _payload = fake_upstream()
        before_state = rom.sites.find, rom.load_payload, labels.build
        with self.assertRaises(RuntimeError):
            with code.applied(rom, labels, CHOSEN):
                raise RuntimeError("echec")
        self.assertEqual((rom.sites.find, rom.load_payload, labels.build), before_state)
        self.assertEqual(rom.table.SITE_INTENT, {})


if __name__ == "__main__":
    unittest.main()
