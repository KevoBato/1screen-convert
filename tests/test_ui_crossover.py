import inspect
import unittest

from osc import ui
from osc.adapters import hgss_1screen as module
from osc.ui import crossover

_onescreen, _rom, labels, themes = module._load()


class FakeFont:
    """Chaque glyphe fait 6 px de large, avec un seul pixel d'encre."""

    def glyph(self, _code):
        rows = [[labels.PAPER] * 16 for _ in range(16)]
        rows[8][0] = labels.FG
        return rows

    def width(self, _code):
        return 6


def strip(codes, width=64, height=16):
    return crossover.menu_strip(labels, FakeFont(), codes, width, height)


class UpstreamSeam(unittest.TestCase):
    def test_upstream_shapes_are_the_ones_this_layer_was_written_for(self):
        self.assertEqual(list(inspect.signature(labels._startmenu).parameters),
                         ["font", "archive", "off", "layouts_ok"])
        self.assertEqual(list(inspect.signature(labels._frame_tile).parameters),
                         ["top", "bottom", "left", "right"])
        self.assertEqual(list(inspect.signature(labels._render_strip).parameters),
                         ["font", "codes", "width", "height"])

    def test_nothing_is_left_behind_after_a_success(self):
        before = labels._startmenu, labels._frame_tile, labels._render_strip
        with crossover.applied(labels, themes) as name:
            self.assertIn(name, themes.THEMES)
            self.assertIsNot(labels._startmenu, before[0])
        self.assertEqual((labels._startmenu, labels._frame_tile, labels._render_strip), before)
        self.assertNotIn(crossover.THEME_NAME, themes.THEMES)

    def test_nothing_is_left_behind_after_a_failure(self):
        before = labels._startmenu, labels._frame_tile
        with self.assertRaises(RuntimeError):
            with crossover.applied(labels, themes):
                raise RuntimeError("echec")
        self.assertEqual((labels._startmenu, labels._frame_tile), before)
        self.assertNotIn(crossover.THEME_NAME, themes.THEMES)

    def test_strip_is_only_replaced_while_the_menu_is_built(self):
        seen = []
        upstream = labels._startmenu

        def fake(_font, _archive, _off, _ok=True):
            seen.append(labels._render_strip)
            raise labels.LabelError("trop large")

        labels._startmenu = fake
        self.addCleanup(setattr, labels, "_startmenu", upstream)
        original = labels._render_strip
        with crossover.applied(labels, themes):
            self.assertIs(labels._render_strip, original)
            with self.assertRaises(labels.LabelError):
                labels._startmenu(None, None, 0)
            self.assertIs(labels._render_strip, original)
        self.assertIsNot(seen[0], original)

    def test_an_existing_theme_is_never_overwritten(self):
        themes.THEMES[crossover.THEME_NAME] = {}
        self.addCleanup(themes.THEMES.pop, crossover.THEME_NAME, None)
        with self.assertRaises(ValueError):
            with crossover.applied(labels, themes):
                pass
        self.assertEqual(themes.THEMES[crossover.THEME_NAME], {})

    def test_the_layer_is_registered_by_name(self):
        self.assertIs(ui.get_layer(crossover.NAME), crossover)
        self.assertIsNone(ui.get_layer("autre"))


class Theme(unittest.TestCase):
    def setUp(self):
        self.theme = crossover.build_theme(themes)
        self.normal, self.selected = self.theme["panel"]

    def test_the_cursor_only_shows_on_the_selected_entry(self):
        self.assertEqual(self.normal[crossover.CURSOR], self.normal[themes.PAPER])
        self.assertEqual(self.selected[crossover.CURSOR], self.selected[themes.FG])
        self.assertNotEqual(self.selected[crossover.CURSOR], self.selected[themes.PAPER])

    def test_lists_keep_a_visible_selection(self):
        self.assertNotEqual(self.normal[themes.PAPER], self.selected[themes.PAPER])

    def test_the_frame_is_the_same_in_both_palettes(self):
        for index in (themes.BORDER, themes.BORDER_DK, crossover.BORDER_LIGHT):
            self.assertEqual(self.normal[index], self.selected[index])

    def test_other_prompts_keep_their_band(self):
        self.assertEqual(self.theme["band"], themes.THEMES["heartgold"]["band"])

    def test_new_indices_are_free_upstream(self):
        for theme in themes.THEMES.values():
            for palette in theme["panel"]:
                self.assertNotIn(crossover.CURSOR, palette)
                self.assertNotIn(crossover.BORDER_LIGHT, palette)

    def test_colours_fit_a_palette(self):
        for palette in self.theme["panel"]:
            self.assertEqual(len(labels._palette(palette)), 32)
            self.assertLess(max(palette), 16)
            self.assertEqual(palette[0], 0)


class Tiles(unittest.TestCase):
    def tile(self, **shape):
        return crossover.frame_tile(labels, **shape)

    def test_every_shape_is_eight_by_eight(self):
        for shape in labels.FRAME_SHAPES:
            tile = self.tile(**shape)
            self.assertEqual((len(tile), len(tile[0])), (8, 8))

    def test_only_palette_indices_of_the_theme_are_used(self):
        allowed = {0, labels.BORDER, labels.BORDER_DK, crossover.BORDER_LIGHT, labels.PAPER}
        for shape in labels.FRAME_SHAPES:
            self.assertLessEqual({p for row in self.tile(**shape) for p in row}, allowed)

    def test_corners_are_rounded_and_show_the_world(self):
        self.assertEqual(self.tile(top=True, left=True)[0][0], 0)
        self.assertEqual(self.tile(top=True, right=True)[0][7], 0)
        self.assertEqual(self.tile(bottom=True, left=True)[7][0], 0)
        self.assertEqual(self.tile(bottom=True, right=True)[7][7], 0)

    def test_edges_are_three_shades_then_paper(self):
        column = [row[3] for row in self.tile(top=True)]
        self.assertEqual(column[:4], [labels.BORDER_DK, labels.BORDER, crossover.BORDER_LIGHT,
                                      labels.PAPER])

    def test_the_middle_is_paper(self):
        self.assertEqual({p for row in self.tile() for p in row}, {labels.PAPER})

    def test_the_tile_packs_like_an_upstream_one(self):
        self.assertEqual(len(labels._to_tiles(self.tile(top=True), 1, 1)), 32)

    def test_cursor_is_a_solid_triangle(self):
        canvas = strip([1])
        counts = [sum(p == crossover.CURSOR for p in row) for row in canvas]
        self.assertEqual(sum(counts), 25)
        self.assertEqual(max(counts), crossover.CURSOR_WIDTH)

    def test_cursor_stays_left_of_the_text(self):
        canvas = strip([1])
        for row in canvas:
            for x, pixel in enumerate(row):
                if pixel == crossover.CURSOR:
                    self.assertLess(x, crossover.TEXT_X)

    def test_text_starts_after_the_cursor(self):
        columns = [x for row in strip([1, 2]) for x, p in enumerate(row) if p == labels.FG]
        self.assertEqual(min(columns), crossover.TEXT_X)
        self.assertEqual(max(columns), crossover.TEXT_X + 6)

    def test_a_word_that_leaves_no_room_is_refused(self):
        with self.assertRaises(labels.LabelError):
            strip([1] * 10)

    def test_the_longest_word_fits_exactly(self):
        strip([1] * 9, width=63)

    def test_two_lines_are_refused(self):
        with self.assertRaises(labels.LabelError):
            strip([1, labels.NEWLINE, 2])

    def test_strip_size_matches_the_tile_grid(self):
        self.assertEqual(len(labels._to_tiles(strip([1]), 8, 2)), 16 * 32)


if __name__ == "__main__":
    unittest.main()
