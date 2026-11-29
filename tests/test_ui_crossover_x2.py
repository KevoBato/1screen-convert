import inspect
import json
import pathlib
import struct
import unittest
from unittest import mock

from osc import ui
from osc.adapters import get_adapter
from osc.adapters import hgss_1screen as module
from osc.errors import Refusal
from osc.registry import EXPERIMENTAL, PROFILES_DIR, Registry
from osc.ui import crossover, crossover_x2 as x2

onescreen, _rom, labels, themes = module._load()
inject = __import__(f"{onescreen.__name__}.inject", fromlist=["inject"])
PAYLOAD = pathlib.Path(onescreen.__file__).parent / "payload"

ENTRIES = [(0, [1]), (1, [2]), (2, [3]), (3, [4]), (4, [5]), (5, [6]), (6, [7]), (8, [8]),
           (11, [9])]


class FakeFont:
    """Chaque glyphe fait 6 px de large, avec un seul pixel d'encre."""

    def __init__(self, width=6):
        self.size = width

    def glyph(self, _code):
        rows = [[labels.PAPER] * 16 for _ in range(16)]
        rows[8][0] = labels.FG
        return rows

    def width(self, _code):
        return self.size


def strip(codes, art=None, width=72, height=16):
    return x2.menu_strip(labels, FakeFont(), codes, width, height, art)


def luminance(value):
    total = 0
    for shift, weight in ((0, 0.2126), (5, 0.7152), (10, 0.0722)):
        channel = ((value >> shift) & 31) / 31
        channel = channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4
        total += weight * channel
    return total


def contrast(first, second):
    bright, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (bright + 0.05) / (dark + 0.05)


def startmenu(entries=ENTRIES):
    with mock.patch.object(labels, "_startmenu_labels", lambda _archive: entries):
        with x2.applied(labels, themes):
            return labels._startmenu(FakeFont(), [], 0, True)


class UpstreamSeam(unittest.TestCase):
    def test_upstream_shapes_are_the_ones_this_layer_was_written_for(self):
        self.assertEqual(list(inspect.signature(labels._startmenu_cell_w).parameters),
                         ["font", "labels"])
        self.assertEqual(list(inspect.signature(labels._startmenu_labels).parameters),
                         ["archive"])

    def state(self):
        return (labels._startmenu, labels._frame_tile, labels._render_strip,
                labels._startmenu_cell_w)

    def test_nothing_is_left_behind_after_a_success(self):
        before = self.state()
        with x2.applied(labels, themes) as name:
            self.assertIn(name, themes.THEMES)
            self.assertNotEqual(self.state(), before)
        self.assertEqual(self.state(), before)
        self.assertNotIn(x2.THEME_NAME, themes.THEMES)

    def test_nothing_is_left_behind_after_a_failure(self):
        before = self.state()
        with self.assertRaises(RuntimeError):
            with x2.applied(labels, themes):
                raise RuntimeError("echec")
        self.assertEqual(self.state(), before)
        self.assertNotIn(x2.THEME_NAME, themes.THEMES)

    def test_nothing_is_left_behind_after_a_refused_menu(self):
        before = self.state()
        with self.assertRaises(labels.LabelError):
            startmenu([(0, [1]), (1, [1]), *ENTRIES[2:]])
        self.assertEqual(self.state(), before)

    def test_lists_keep_the_upstream_strip(self):
        original = labels._render_strip
        with x2.applied(labels, themes):
            self.assertIs(labels._render_strip, original)
        self.assertEqual(list(inspect.signature(labels._listmenu).parameters),
                         ["font", "archive", "off", "region"])

    def test_list_frame_uses_the_shared_tile(self):
        with x2.applied(labels, themes):
            tile = labels._frame_tile(top=True, left=True)
        self.assertEqual(tile, crossover.frame_tile(labels, top=True, left=True))

    def test_an_existing_theme_is_never_overwritten(self):
        themes.THEMES[x2.THEME_NAME] = {}
        self.addCleanup(themes.THEMES.pop, x2.THEME_NAME, None)
        with self.assertRaises(ValueError):
            with x2.applied(labels, themes):
                pass
        self.assertEqual(themes.THEMES[x2.THEME_NAME], {})

    def test_both_layers_are_registered_by_name(self):
        self.assertIs(ui.get_layer(x2.NAME), x2)
        self.assertIs(ui.get_layer(crossover.NAME), crossover)

    def test_the_first_layer_is_not_affected(self):
        self.assertEqual(crossover.NAME, "crossover-x1")
        self.assertEqual(crossover.THEME_NAME, "osc-crossover-x1")
        with crossover.applied(labels, themes) as name:
            self.assertEqual(name, "osc-crossover-x1")
            self.assertNotIn(x2.THEME_NAME, themes.THEMES)


class Width(unittest.TestCase):
    def test_the_cell_stays_within_the_upstream_guard(self):
        self.assertLessEqual(x2.CELL_WIDTH, labels.SM_CELL_W_MAX)

    def test_a_short_menu_still_gets_the_full_cell(self):
        with x2.applied(labels, themes):
            self.assertEqual(labels._startmenu_cell_w(FakeFont(), ENTRIES), x2.CELL_WIDTH)

    def test_a_word_wider_than_the_cell_is_refused(self):
        with x2.applied(labels, themes):
            with self.assertRaises(labels.LabelError):
                labels._startmenu_cell_w(FakeFont(8), ENTRIES[:1] + [(1, [1] * 10)])

    def test_upstream_refusal_is_not_masked(self):
        with x2.applied(labels, themes):
            with self.assertRaises(labels.LabelError):
                labels._startmenu_cell_w(FakeFont(), [(1, [1] * 20)])


class Theme(unittest.TestCase):
    def setUp(self):
        self.theme = x2.build_theme(themes)
        self.normal, self.selected = self.theme["panel"]

    def test_the_pill_contrasts_with_the_paper(self):
        self.assertGreaterEqual(contrast(self.selected[themes.PAPER], self.normal[themes.PAPER]), 1.8)

    def test_text_stays_readable_on_both(self):
        self.assertGreaterEqual(contrast(self.normal[themes.FG], self.normal[themes.PAPER]), 7)
        self.assertGreaterEqual(contrast(self.selected[themes.FG], self.selected[themes.PAPER]), 4.5)

    def test_corners_stay_paper_in_both_palettes(self):
        for palette in (self.normal, self.selected):
            self.assertEqual(palette[x2.CORNER], self.normal[themes.PAPER])

    def test_frame_and_icons_are_the_same_in_both_palettes(self):
        for index in (themes.BORDER, themes.BORDER_DK, x2.BORDER_LIGHT, *x2.ICON_INDICES):
            self.assertEqual(self.normal[index], self.selected[index])

    def test_other_prompts_keep_their_band(self):
        self.assertEqual(self.theme["band"], themes.THEMES["heartgold"]["band"])

    def test_new_indices_are_free_upstream(self):
        for theme in themes.THEMES.values():
            for palette in theme["panel"]:
                self.assertFalse({x2.CORNER, x2.BORDER_LIGHT, *x2.ICON_INDICES} & set(palette))

    def test_colours_fit_a_palette(self):
        for palette in self.theme["panel"]:
            self.assertEqual(len(labels._palette(palette)), 32)
            self.assertLess(max(palette), 16)
            self.assertEqual(palette[0], 0)

    def test_every_index_of_a_palette_is_accounted_for(self):
        self.assertEqual(set(self.normal), set(self.selected))
        self.assertEqual(set(self.normal), set(range(16)))


class Strips(unittest.TestCase):
    def test_size_matches_the_tile_grid(self):
        self.assertEqual(len(labels._to_tiles(strip([1]), x2.CELL_WIDTH, 2)), 18 * 32)

    def test_text_starts_after_the_icon(self):
        columns = [x for row in strip([1, 2]) for x, p in enumerate(row) if p == labels.FG]
        self.assertEqual(min(columns), x2.TEXT_X)

    def test_the_longest_word_keeps_its_margin(self):
        canvas = strip([1] * 9)
        ink = [x for row in canvas for x, p in enumerate(row) if p == labels.FG]
        self.assertLess(max(ink), 72 - x2.RIGHT_MARGIN)

    def test_a_word_that_leaves_no_margin_is_refused(self):
        with self.assertRaises(labels.LabelError):
            strip([1] * 10)

    def test_the_margin_is_refused_at_its_exact_limit(self):
        with self.assertRaises(labels.LabelError):
            x2.menu_strip(labels, FakeFont(7), [1] * 8, 72, 16)

    def test_two_lines_are_refused(self):
        with self.assertRaises(labels.LabelError):
            strip([1, labels.NEWLINE, 2])

    def test_no_cursor_is_drawn(self):
        self.assertFalse(hasattr(x2, "CURSOR"))
        allowed = {labels.FG, labels.PAPER, x2.CORNER}
        self.assertLessEqual({p for row in strip([1]) for p in row}, allowed)

    def test_corners_are_rounded_in_all_four_angles(self):
        canvas = strip([1])
        for x, y in ((0, 0), (71, 0), (0, 15), (71, 15), (1, 0), (70, 15), (0, 1), (71, 14)):
            self.assertEqual(canvas[y][x], x2.CORNER)
        self.assertEqual(sum(p == x2.CORNER for row in canvas for p in row), 12)

    def test_the_middle_of_the_cell_is_paper(self):
        self.assertEqual(strip([1])[3][8], labels.PAPER)


class Icons(unittest.TestCase):
    def test_eight_entries_have_an_icon(self):
        self.assertEqual(sorted(x2.ICONS), [0, 1, 2, 3, 4, 5, 8, 11])

    def test_exit_has_none(self):
        self.assertNotIn(x2.EXIT_ACTION, x2.ICONS)

    def test_icons_are_all_different(self):
        self.assertEqual(len(set(x2.ICONS.values())), 8)

    def test_every_icon_stays_in_its_box(self):
        for art in x2.ICONS.values():
            self.assertLessEqual(len(art), x2.ICON_HEIGHT)
            self.assertLessEqual(max(len(row) for row in art), x2.ICON_WIDTH)

    def test_icons_leave_a_gap_before_the_text(self):
        self.assertGreaterEqual(x2.TEXT_X - (x2.ICON_X + x2.ICON_WIDTH), 2)
        for art in x2.ICONS.values():
            canvas = strip([], art)
            drawn = [x for row in canvas for x, p in enumerate(row) if p in {1, *x2.ICON_INDICES}]
            self.assertLess(max(drawn), x2.TEXT_X - 1)

    def test_icons_never_touch_the_rounded_corners(self):
        for art in x2.ICONS.values():
            self.assertEqual(sum(p == x2.CORNER for row in strip([], art) for p in row), 12)

    def test_icons_only_use_their_own_colours_and_the_ink(self):
        allowed = {labels.FG, labels.PAPER, x2.CORNER, *x2.ICON_INDICES}
        for art in x2.ICONS.values():
            self.assertLessEqual({p for row in strip([], art) for p in row}, allowed)

    def test_neighbouring_colours_stay_apart(self):
        palette = x2.build_theme(themes)["panel"][0]
        for art in x2.ICONS.values():
            for y, row in enumerate(art):
                for x, key in enumerate(row):
                    if key == ".":
                        continue
                    for other in (row[x + 1:x + 2], art[y + 1][x:x + 1] if y + 1 < len(art) else ""):
                        if other and other not in (".", key):
                            self.assertGreaterEqual(contrast(palette[x2.ICON_KEYS[key]],
                                                             palette[x2.ICON_KEYS[other]]), 1.5)

    def test_a_tall_icon_is_refused(self):
        with self.assertRaises(labels.LabelError):
            strip([1], ("K",) * (x2.ICON_HEIGHT + 1))

    def test_a_wide_icon_is_refused(self):
        with self.assertRaises(labels.LabelError):
            strip([1], ("K" * (x2.ICON_WIDTH + 1),))

    def test_an_unknown_colour_is_refused(self):
        with self.assertRaises(labels.LabelError):
            strip([1], ("?",))

    def test_exit_stays_an_empty_strip(self):
        canvas = x2.strip_for(labels, FakeFont(), [1], 72, 16, x2.EXIT_ACTION)
        self.assertEqual({p for row in canvas for p in row}, {labels.PAPER})

    def test_an_entry_without_icon_is_still_drawn(self):
        canvas = x2.strip_for(labels, FakeFont(), [1], 72, 16, None)
        self.assertTrue(any(labels.FG in row for row in canvas))


class Panel(unittest.TestCase):
    def test_geometry_is_160_by_80_in_the_native_grid(self):
        record, _payload, _plans = startmenu()
        self.assertEqual(record[23], x2.CELL_WIDTH)
        self.assertEqual(record[24], 2)
        self.assertEqual(record[25], 8)
        self.assertEqual((record[0x78] * 8, record[0x79] * 8), (80, 160))

    def test_seven_entries_of_the_normal_grid_are_placed(self):
        _record, _payload, plans = startmenu()
        self.assertEqual(list(plans[:8]), [0, 1, 2, 8, 3, 4, 5, 0xFF])

    def test_retire_is_placed_in_the_safari_grid(self):
        _record, _payload, plans = startmenu()
        self.assertEqual(plans[8], 7)

    def test_tiles_stop_before_the_map_name(self):
        record, _payload, _plans = startmenu()
        count = (len(ENTRIES) + 1) * record[22] + len(labels.FRAME_SHAPES)
        self.assertLessEqual(labels.SM_BASE_TILE + count, 0x197)

    def test_too_many_tiles_are_refused(self):
        extra = [(100 + i, [20 + i]) for i in range(7)]
        with self.assertRaises(labels.LabelError):
            startmenu(ENTRIES + extra)


class Exit(unittest.TestCase):
    def test_the_real_plans_do_not_use_it(self):
        record, _payload, plans = startmenu()
        self.assertNotIn(x2.EXIT_SLOT, plans)
        self.assertNotIn(x2.EXIT_SLOT, record[32:40])

    def test_a_layout_showing_it_stops_the_conversion(self):
        with mock.patch.dict(labels.TOUCH_ICON_LABEL, {0: x2.EXIT_ACTION}):
            with self.assertRaises(labels.LabelError):
                startmenu()

    def test_the_fallback_grid_showing_it_stops_the_conversion(self):
        plan = ((x2.EXIT_ACTION, 0), *labels.SM_CELL_PLAN[1:])
        with mock.patch.object(labels, "SM_CELL_PLAN", plan):
            with self.assertRaises(labels.LabelError):
                startmenu()

    def test_its_index_cannot_move(self):
        moved = [ENTRIES[6], *ENTRIES[:6], *ENTRIES[7:]]
        with self.assertRaises(labels.LabelError):
            startmenu(moved)

    def test_its_absence_is_refused(self):
        with self.assertRaises(labels.LabelError):
            startmenu(ENTRIES[:6] + ENTRIES[7:])

    def test_another_index_is_refused_even_if_nothing_uses_it(self):
        entries = [(x2.EXIT_ACTION, [1]), (1, [2])]
        with self.assertRaises(labels.LabelError):
            x2.check_exit(labels, entries, bytes(48), b"")

    def test_a_missing_entry_is_refused_even_if_nothing_uses_it(self):
        with self.assertRaises(labels.LabelError):
            x2.check_exit(labels, ENTRIES[:6], bytes(48), b"")

    def test_the_expected_index_passes(self):
        x2.check_exit(labels, ENTRIES, bytes(48), b"")

    def test_two_entries_with_the_same_text_are_refused(self):
        with self.assertRaises(labels.LabelError):
            startmenu([(0, [1]), (1, [1]), *ENTRIES[2:]])


class Blob(unittest.TestCase):
    def setUp(self):
        meta = json.loads((PAYLOAD / "hook.json").read_text())
        self.payload = (PAYLOAD / "hook.bin").read_bytes()
        self.address = int(meta["symbols"]["OneScreen_Labels"], 16)
        self.load = self.address - (len(self.payload) - 20864)

    def test_the_reserved_space_has_not_moved(self):
        self.assertEqual(len(self.payload) - (self.address - self.load), 20864)

    def test_a_full_blob_is_accepted(self):
        inject.fill_labels(self.payload, self.address, self.load, b"\xAA" * 20864)

    def test_one_byte_too_many_is_refused(self):
        with self.assertRaises(ValueError):
            inject.fill_labels(self.payload, self.address, self.load, b"\xAA" * 20865)


class Default(unittest.TestCase):
    def setUp(self):
        self.registry = Registry.load()

    def test_the_reference_profile_uses_no_layer(self):
        self.assertNotIn("ui_layer", self.registry.profiles[0].transform)

    def test_the_variant_stays_experimental_and_tied_to_the_profile(self):
        variant = next(v for v in self.registry.variants if v.id == x2.NAME)
        self.assertEqual(variant.input_sha256, self.registry.profiles[0].sha256)
        self.assertEqual(variant.transform, {"ui_layer": x2.NAME})
        self.assertIs(variant.ui.get("validated"), False)
        self.assertEqual(variant.profile, self.registry.profiles[0].id)

    def test_it_has_its_own_exact_output(self):
        outputs = [v.output_sha256 for v in self.registry.variants]
        self.assertEqual(len(set(outputs)), len(outputs))
        self.assertNotIn(self.registry.profiles[0].output_sha256, outputs)

    def test_a_status_other_than_experimental_is_not_shipped(self):
        path = PROFILES_DIR / "variants" / "IPKF-f0901656-crossover-x2.toml"
        self.assertIn(f'status = "{EXPERIMENTAL}"', path.read_text(encoding="utf-8"))

    def test_an_unknown_layer_is_still_refused(self):
        options = {**self.registry.profiles[0].transform, "ui_layer": "crossover-x3"}
        with self.assertRaises(Refusal):
            get_adapter("hgss_1screen").preflight(options)

    def test_the_new_layer_passes_the_preflight(self):
        options = {**self.registry.profiles[0].transform, "ui_layer": x2.NAME}
        self.assertEqual(get_adapter("hgss_1screen").preflight(options)["ui_layer"], x2.NAME)

    def test_the_cell_label_offset_matches_the_record(self):
        record, _payload, _plans = startmenu()
        self.assertEqual(list(record[x2.CELL_LABEL_OFFSET:x2.CELL_LABEL_OFFSET + 8]),
                         [0, 1, 2, 8, 3, 4, 5, 0xFF])
        self.assertEqual(struct.calcsize("<IIIIIHBBBBBBBBH"), x2.CELL_LABEL_OFFSET)


if __name__ == "__main__":
    unittest.main()
