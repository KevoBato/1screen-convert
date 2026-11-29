import struct
import unittest
from unittest import mock

from osc import ui
from osc.adapters import hgss_1screen as module
from osc.ui import crossover, gba_compact, gba_compact_160 as wide

from . import test_ui_gba_compact as base

_onescreen, _rom, labels, themes = module._load()


class Seam(unittest.TestCase):
    def test_the_layer_is_registered_by_name(self):
        self.assertIs(ui.get_layer(wide.NAME), wide)

    def test_the_144_layer_stays_registered(self):
        self.assertIs(ui.get_layer(gba_compact.NAME), gba_compact)

    def test_both_layers_keep_their_own_name_and_theme(self):
        self.assertNotEqual(wide.NAME, gba_compact.NAME)
        self.assertNotEqual(wide.THEME_NAME, gba_compact.THEME_NAME)

    def test_the_144_layer_keeps_its_width(self):
        self.assertEqual(gba_compact.CELL_WIDTH, 8)

    def test_nothing_is_left_behind(self):
        before = labels._startmenu, labels._frame_tile, labels._render_strip, labels._startmenu_cell_w
        with wide.applied(labels, themes) as name:
            self.assertEqual(name, wide.THEME_NAME)
            self.assertIn(name, themes.THEMES)
        self.assertEqual((labels._startmenu, labels._frame_tile, labels._render_strip,
                          labels._startmenu_cell_w), before)
        self.assertNotIn(wide.THEME_NAME, themes.THEMES)

    def test_nothing_is_left_behind_after_a_failure(self):
        before = labels._startmenu, labels._startmenu_cell_w
        with self.assertRaises(RuntimeError):
            with wide.applied(labels, themes):
                raise RuntimeError("echec")
        self.assertEqual((labels._startmenu, labels._startmenu_cell_w), before)
        self.assertNotIn(wide.THEME_NAME, themes.THEMES)

    def test_an_existing_theme_is_never_overwritten(self):
        themes.THEMES[wide.THEME_NAME] = {}
        self.addCleanup(themes.THEMES.pop, wide.THEME_NAME, None)
        with self.assertRaises(ValueError):
            with wide.applied(labels, themes):
                pass
        self.assertEqual(themes.THEMES[wide.THEME_NAME], {})

    def test_it_is_the_same_renderer(self):
        with mock.patch.object(gba_compact, "layer", wraps=gba_compact.layer) as rendered:
            with wide.applied(labels, themes):
                pass
        self.assertEqual(rendered.call_args.args[2:], (wide.THEME_NAME, 9))

    def test_a_word_too_wide_for_the_cell_is_refused_not_clipped(self):
        too_long = [(0, [1] * 11)]
        with wide.applied(labels, themes), \
                mock.patch.object(labels, "_startmenu_labels", return_value=too_long), \
                mock.patch.object(labels, "_optional_labels", return_value=[]):
            with self.assertRaises(labels.LabelError):
                labels._startmenu(base.FakeFont(), [], 0)


class Panel(unittest.TestCase):
    def setUp(self):
        self.record, self.payload, self.plans = base.build(wide)
        self.narrow = base.build(gba_compact)

    def test_cells_are_nine_tiles_by_two(self):
        self.assertEqual((self.record[0x17], self.record[0x18]), (9, 2))

    def test_the_panel_is_160_by_80_in_the_top_right_corner(self):
        rows, cols = self.record[0x78], self.record[0x79]
        self.assertEqual((cols * 8, rows * 8), (160, 80))
        frame_base = struct.unpack_from("<I", self.record, 0x74)[0]
        self.assertEqual(frame_base, labels.SM_SCREEN_BASE + (32 - cols) * 2)

    def test_the_columns_stay_where_the_dpad_walks(self):
        rows = struct.unpack_from("<16I", self.record, 0x30)
        for cell in range(8):
            col, row = cell // 4, cell % 4
            self.assertEqual(rows[cell * 2], labels.SM_SCREEN_BASE
                             + ((1 + row * 2) * 32 + 13 + col * 9) * 2)

    def test_every_strip_fits_the_tile_budget(self):
        last = labels.SM_BASE_TILE + (self.record[0x1C] + 1) * 18 + len(labels.FRAME_SHAPES)
        self.assertEqual(last, 0x165)
        self.assertLessEqual(last, 0x197)

    def test_layouts_are_those_of_the_144_panel(self):
        self.assertEqual(self.plans, self.narrow[2])

    def test_the_grid_of_cells_is_the_same(self):
        self.assertEqual(self.record[0x20:0x30], self.narrow[0][0x20:0x30])

    def test_every_strip_is_drawn_by_the_shared_renderer(self):
        with mock.patch.object(crossover, "menu_strip", wraps=crossover.menu_strip) as drawn:
            base.build(wide)
        self.assertEqual(drawn.call_count, 11)
        self.assertEqual({call.args[3] for call in drawn.call_args_list}, {72})


class Margins(unittest.TestCase):
    def test_the_longest_word_gets_nine_pixels_of_margin(self):
        self.assertEqual(72 - (crossover.TEXT_X + base.WORDS[11] * 6), 9)

    def test_every_word_fits_with_the_cursor(self):
        for length in {**base.WORDS, **base.OPTIONAL}.values():
            canvas = base.strip([1] * length, width=72)
            text = [x for row in canvas for x, p in enumerate(row) if p == labels.FG]
            cursor = [x for row in canvas for x, p in enumerate(row) if p == crossover.CURSOR]
            self.assertLess(max(cursor), min(text))
            self.assertLess(max(text), 72)


if __name__ == "__main__":
    unittest.main()
