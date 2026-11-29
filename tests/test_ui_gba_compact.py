import struct
import unittest
from unittest import mock

from osc import ui
from osc.adapters import hgss_1screen as module
from osc.ui import crossover, crossover_x2, gba_compact

_onescreen, _rom, labels, themes = module._load()

# Les largeurs reelles de la ROM : chaque glyphe fait 6 px.
WORDS = {0: 7, 1: 7, 2: 3, 3: 8, 4: 6, 5: 7, 6: 7, 8: 6, 11: 9}
OPTIONAL = {"chat": 5, "log": 3}
NAMES = {0: "POKEDEX", 1: "POKEMON", 2: "SAC", 3: "DRESSEUR", 4: "SAUVER", 5: "OPTIONS",
         6: "QUITTER", 8: "PARTIR", 11: "POKEMATOS", "chat": "TCHAT", "log": "LOG"}
EXIT_ACTION = 6


class FakeFont:
    def glyph(self, _code):
        rows = [[labels.PAPER] * 16 for _ in range(16)]
        rows[4][0], rows[5][1] = labels.FG, labels.SHADOW
        return rows

    def width(self, _code):
        return 6


def codes(key, base):
    return [base + i for i in range(WORDS.get(key, OPTIONAL.get(key)))]


def entries():
    return [(key, codes(key, 100 + key * 20)) for key in (0, 1, 2, 3, 4, 5, 6, 8, 11)]


def optional():
    return [("chat", codes("chat", 400)), ("log", codes("log", 420))]


def strip(word, width=64, height=16):
    return crossover.menu_strip(labels, FakeFont(), word, width, height)


def build(chosen=gba_compact):
    """Le vrai `_startmenu` de l'amont, sous la couche, avec les largeurs de la ROM."""
    with chosen.applied(labels, themes), \
            mock.patch.object(labels, "_startmenu_labels", return_value=entries()), \
            mock.patch.object(labels, "_optional_labels", return_value=optional()):
        return labels._startmenu(FakeFont(), [], 0)


def luminance(colour):
    out = []
    for shift in (0, 5, 10):
        value = ((colour >> shift) & 31) / 31
        out.append(value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
    return .2126 * out[0] + .7152 * out[1] + .0722 * out[2]


def contrast(a, b):
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + .05) / (low + .05)


class Seam(unittest.TestCase):
    def test_nothing_is_left_behind_after_a_success(self):
        before = labels._startmenu, labels._frame_tile, labels._render_strip, labels._startmenu_cell_w
        with gba_compact.applied(labels, themes) as name:
            self.assertEqual(name, gba_compact.THEME_NAME)
            self.assertIn(name, themes.THEMES)
            self.assertIsNot(labels._startmenu, before[0])
        self.assertEqual((labels._startmenu, labels._frame_tile, labels._render_strip,
                          labels._startmenu_cell_w), before)
        self.assertNotIn(gba_compact.THEME_NAME, themes.THEMES)

    def test_nothing_is_left_behind_after_a_failure(self):
        before = labels._startmenu, labels._frame_tile, labels._startmenu_cell_w
        with self.assertRaises(RuntimeError):
            with gba_compact.applied(labels, themes):
                raise RuntimeError("echec")
        self.assertEqual((labels._startmenu, labels._frame_tile, labels._startmenu_cell_w), before)
        self.assertNotIn(gba_compact.THEME_NAME, themes.THEMES)

    def test_lists_keep_their_strips_after_the_menu(self):
        original = labels._render_strip
        with gba_compact.applied(labels, themes):
            self.assertIs(labels._render_strip, original)
        build()
        self.assertIs(labels._render_strip, original)

    def test_strip_is_restored_after_a_refused_menu(self):
        original = labels._render_strip
        long_word = [(0, [1] * 10)]
        with gba_compact.applied(labels, themes), \
                mock.patch.object(labels, "_startmenu_labels", return_value=long_word), \
                mock.patch.object(labels, "_optional_labels", return_value=[]):
            with self.assertRaises(labels.LabelError) as caught:
                labels._startmenu(FakeFont(), [], 0)
            self.assertIs(labels._render_strip, original)
        self.assertIn("depasse 8 tuiles", str(caught.exception))

    def test_every_menu_strip_is_the_x1_one(self):
        with mock.patch.object(crossover, "menu_strip", wraps=crossover.menu_strip) as drawn:
            build()
        self.assertEqual(drawn.call_count, 11)

    def test_the_frame_is_the_x1_one(self):
        with gba_compact.applied(labels, themes):
            self.assertEqual(labels._frame_tile(top=True), crossover.frame_tile(labels, top=True))

    def test_an_existing_theme_is_never_overwritten(self):
        themes.THEMES[gba_compact.THEME_NAME] = {}
        self.addCleanup(themes.THEMES.pop, gba_compact.THEME_NAME, None)
        with self.assertRaises(ValueError):
            with gba_compact.applied(labels, themes):
                pass
        self.assertEqual(themes.THEMES[gba_compact.THEME_NAME], {})

    def test_the_layer_is_registered_by_name(self):
        self.assertIs(ui.get_layer(gba_compact.NAME), gba_compact)

    def test_other_layers_stay_registered(self):
        self.assertIs(ui.get_layer(crossover.NAME), crossover)
        self.assertIs(ui.get_layer(crossover_x2.NAME), crossover_x2)

    def test_the_layer_owes_nothing_to_the_x2_style(self):
        self.assertFalse(hasattr(gba_compact, "crossover_x2"))


class Theme(unittest.TestCase):
    def setUp(self):
        self.theme = gba_compact.build_theme(themes)
        self.normal, self.selected = self.theme["panel"]

    def test_the_cursor_only_shows_on_the_selected_entry(self):
        self.assertEqual(self.normal[crossover.CURSOR], self.normal[themes.PAPER])
        self.assertEqual(self.selected[crossover.CURSOR], self.selected[themes.FG])

    def test_the_frame_is_the_same_in_both_palettes(self):
        for index in (themes.BORDER, themes.BORDER_DK, crossover.BORDER_LIGHT):
            self.assertEqual(self.normal[index], self.selected[index])

    def test_other_prompts_keep_their_band(self):
        self.assertEqual(self.theme["band"], themes.THEMES["heartgold"]["band"])

    def test_no_icon_colour_is_left(self):
        for palette in self.theme["panel"]:
            self.assertFalse(set(palette) & crossover_x2.ICON_INDICES)

    def test_colours_fit_a_palette(self):
        for palette in self.theme["panel"]:
            self.assertEqual(len(labels._palette(palette)), 32)
            self.assertLess(max(palette), 16)
            self.assertEqual(palette[0], 0)

    def test_text_stays_readable_in_both_states(self):
        for palette in self.theme["panel"]:
            self.assertGreater(contrast(palette[themes.FG], palette[themes.PAPER]), 7)

    def test_lists_keep_a_selection_visible_by_paper_alone(self):
        self.assertGreater(contrast(self.normal[themes.PAPER], self.selected[themes.PAPER]), 1.3)

    def test_the_frame_stands_out_from_the_paper(self):
        self.assertGreater(contrast(self.normal[themes.BORDER_DK], self.normal[themes.PAPER]), 7)


class Strips(unittest.TestCase):
    def test_every_word_of_every_layout_fits_with_the_cursor(self):
        for key, length in {**WORDS, **OPTIONAL}.items():
            canvas = strip([1] * length)
            text = [x for row in canvas for x, p in enumerate(row) if p == labels.FG]
            cursor = [x for row in canvas for x, p in enumerate(row) if p == crossover.CURSOR]
            self.assertLess(max(cursor), min(text), NAMES[key])
            self.assertLess(max(text), 64, NAMES[key])

    def test_the_longest_word_keeps_a_pixel_of_margin(self):
        self.assertEqual(crossover.TEXT_X + WORDS[11] * 6, 63)

    def test_a_word_of_one_more_glyph_is_refused_not_clipped(self):
        with self.assertRaises(labels.LabelError):
            strip([1] * 10)

    def test_a_strip_holds_only_text_cursor_and_paper(self):
        used = {p for row in strip([1] * 9) for p in row}
        self.assertEqual(used, {labels.PAPER, labels.FG, labels.SHADOW, crossover.CURSOR})

    def test_the_cursor_is_a_triangle_of_the_x1_size(self):
        self.assertEqual(sum(p == crossover.CURSOR for row in strip([1]) for p in row), 25)


class Panel(unittest.TestCase):
    def setUp(self):
        self.record, self.payload, self.plans = build()

    def field(self, offset, fmt):
        return struct.unpack_from(fmt, self.record, offset)[0]

    def test_cells_are_eight_tiles_by_two(self):
        self.assertEqual(self.record[0x17], 8)
        self.assertEqual(self.record[0x18], 2)
        self.assertEqual(self.field(0x16, "<B"), 16)

    def test_the_grid_stays_two_by_four(self):
        self.assertEqual(self.record[0x19], 8)
        self.assertEqual((labels.SM_COLS, labels.SM_ROWS), (2, 4))

    def test_the_panel_is_144_by_80_in_the_top_right_corner(self):
        rows, cols = self.record[0x78], self.record[0x79]
        self.assertEqual((cols * 8, rows * 8), (144, 80))
        self.assertEqual(self.field(0x74, "<I"), labels.SM_SCREEN_BASE + (32 - cols) * 2)

    def test_the_columns_stay_where_the_dpad_walks(self):
        rows = struct.unpack_from("<16I", self.record, 0x30)
        left, top = 15, 1
        for cell in range(8):
            col, row = cell // 4, cell % 4
            self.assertEqual(rows[cell * 2], labels.SM_SCREEN_BASE
                             + ((top + row * 2) * 32 + left + col * 8) * 2)

    def test_every_strip_fits_the_tile_budget(self):
        strips = self.record[0x1C] + 1
        last = labels.SM_BASE_TILE + strips * 16 + len(labels.FRAME_SHAPES)
        self.assertEqual(self.record[0x1C], 11)
        self.assertLessEqual(last, 0x197)

    def test_palettes_are_the_layer_s_and_adjacent(self):
        self.addCleanup(labels._use_theme, themes.DEFAULT_THEME)
        with gba_compact.applied(labels, themes) as name, \
                mock.patch.object(labels, "_startmenu_labels", return_value=entries()), \
                mock.patch.object(labels, "_optional_labels", return_value=optional()):
            labels._use_theme(name)                     # labels.build le fait pour un vrai build
            record, payload, _plans = labels._startmenu(FakeFont(), [], 0)
        normal, selected = gba_compact.build_theme(themes)["panel"]
        at = struct.unpack_from("<I", record, 12)[0]
        self.assertEqual(payload[at:at + 64], labels._palette(normal) + labels._palette(selected))

    def test_the_fallback_grid_is_the_game_s(self):
        cells = self.record[0x20:0x28]
        expected = [0, 1, 2, 8, 3, 4, 5, 0xFF]
        self.assertEqual(list(cells), expected)


class Layouts(unittest.TestCase):
    """Chaque disposition du jeu, case par case. 0xFF laisse une case vide."""

    def setUp(self):
        self.plans = build()[2]
        self.names = [NAMES[key] for key in (0, 1, 2, 3, 4, 5, 6, 8, 11, "chat", "log")]

    def layout(self, index):
        row = self.plans[index * 8:index * 8 + 8]
        return [self.names[strip_id] if strip_id != 0xFF else None for strip_id in row]

    def test_normal(self):
        self.assertEqual(self.layout(0), ["POKEDEX", "POKEMON", "SAC", "POKEMATOS",
                                          "DRESSEUR", "SAUVER", "OPTIONS", None])

    def test_safari(self):
        self.assertEqual(self.layout(1), ["PARTIR", "POKEDEX", "POKEMON", "SAC",
                                          "POKEMATOS", "DRESSEUR", "OPTIONS", None])

    def test_bug_contest_and_pal_park(self):
        expected = ["PARTIR", "POKEDEX", "POKEMON", "POKEMATOS", "DRESSEUR", "OPTIONS", None, None]
        self.assertEqual(self.layout(2), expected)
        self.assertEqual(self.layout(3), expected)

    def test_union_room(self):
        self.assertEqual(self.layout(4), ["TCHAT", "POKEDEX", "POKEMON", "SAC",
                                          "LOG", "DRESSEUR", "OPTIONS", None])

    def test_colosseum_leaves_the_right_column_empty(self):
        self.assertEqual(self.layout(5), ["POKEMON", "SAC", "DRESSEUR", "OPTIONS",
                                          None, None, None, None])

    def test_tower_room(self):
        self.assertEqual(self.layout(6), ["POKEMON", "DRESSEUR", "OPTIONS", None,
                                          None, None, None, None])

    def test_all_seven_layouts_stay_drawable(self):
        self.assertEqual(len(self.plans), 8 * labels.SM_N_LAYOUTS)
        self.assertNotIn(labels.SM_PLAN_UNDRAWABLE, self.plans[::8])

    def test_quitter_is_never_shown(self):
        self.assertNotIn("QUITTER", [name for i in range(7) for name in self.layout(i)])

    def test_the_cell_that_never_exists_stays_empty(self):
        for index in range(7):
            self.assertIsNone(self.layout(index)[7])

    def test_pokematos_never_faces_a_word_on_its_row(self):
        for index in range(7):
            cells = self.layout(index)
            if "POKEMATOS" in cells[:4]:
                self.assertIsNone(cells[cells.index("POKEMATOS") + 4])


class Files(unittest.TestCase):
    def test_the_upstream_grid_this_layer_relies_on(self):
        self.assertEqual(labels.SM_CELL_H, 2)
        self.assertLessEqual(gba_compact.CELL_WIDTH, labels.SM_CELL_W_MAX)


if __name__ == "__main__":
    unittest.main()
