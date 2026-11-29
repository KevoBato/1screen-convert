import unittest
from unittest import mock

from osc import ui
from osc.adapters import hgss_1screen as module
from osc.ui import crossover, gba_compact, gba_compact_160, gba_compact_battle, gba_compact_grid as chosen

from . import test_ui_gba_compact as base

_onescreen, _rom, labels, themes = module._load()

# Les ensembles de la ROM, en glyphes de 6 px, dans l'ordre des commandes.
SETS = {"normal": (7, 3, 7, 5), "double": (7, 3, 7, 7), "safari": (4, 5, 4, 5), "concours": (7, 4, 7, 5)}
SPARSE = {"parc": (4, 5), "rival": (7,)}
PLAIN, TAILED, CEDILLA = 1, 2, 3        # Q d'ATTAQUE : rang 13 ; Ç de GARCON : rang 14
BATTLE_INK = themes.bgr555(10, 10, 11)


class Font(base.FakeFont):
    """Un glyphe plein, sur toute la hauteur d'encre de la vraie police."""

    def glyph(self, code):
        rows = [[labels.PAPER] * 16 for _ in range(16)]
        bottom = {PLAIN: 12, TAILED: 13, CEDILLA: 14}[code]
        for y in range(3, bottom + 1):
            rows[y][:5] = [labels.FG] * 5
            rows[y][5] = labels.SHADOW
        return rows


def words(lengths):
    return [[TAILED if i == 0 else PLAIN] * length for i, length in enumerate(lengths)]


def placed(name):
    with chosen.applied(labels, themes):
        if name in SETS:
            return labels._layout(Font(), words(SETS[name]))
        return labels._layout_sparse(Font(), *words(SPARSE[name]))


def image(name, selected=None):
    with chosen.applied(labels, themes):
        items = labels._layout(Font(), words(SETS[name])) if name in SETS \
            else labels._layout_sparse(Font(), *words(SPARSE[name]))
        return items, labels._render(Font(), items, selected)


def count(canvas, index):
    return sum(row.count(index) for row in canvas)


def stored(items):
    with chosen.applied(labels, themes):
        return labels._banded_set(Font(), items, labels.CELL_W, labels.GRID_COLS)


class Seam(unittest.TestCase):
    def state(self):
        return (labels._layout, labels._layout_sparse, labels._layout_yesno, labels._layout_row,
                labels._render, labels._startmenu, labels._frame_tile, labels._render_strip,
                labels._startmenu_cell_w)

    def test_the_layer_is_registered_by_name(self):
        self.assertIs(ui.get_layer(chosen.NAME), chosen)

    def test_the_other_layers_stay_registered(self):
        for layer in (crossover, gba_compact, gba_compact_160, gba_compact_battle):
            self.assertIs(ui.get_layer(layer.NAME), layer)

    def test_it_keeps_its_own_name_and_theme(self):
        for layer in (gba_compact, gba_compact_160, gba_compact_battle):
            self.assertNotEqual(chosen.NAME, layer.NAME)
            self.assertNotEqual(chosen.THEME_NAME, layer.THEME_NAME)

    def test_nothing_is_left_behind(self):
        before = self.state()
        with chosen.applied(labels, themes) as name:
            self.assertEqual(name, chosen.THEME_NAME)
            self.assertIn(name, themes.THEMES)
            for now, then in zip(self.state()[:5], before[:5]):
                self.assertIsNot(now, then)
        self.assertEqual(self.state(), before)
        self.assertNotIn(chosen.THEME_NAME, themes.THEMES)

    def test_nothing_is_left_behind_after_a_failure(self):
        before = self.state()
        with self.assertRaises(RuntimeError):
            with chosen.applied(labels, themes):
                raise RuntimeError("echec")
        self.assertEqual(self.state(), before)
        self.assertNotIn(chosen.THEME_NAME, themes.THEMES)

    def test_an_existing_theme_is_never_overwritten(self):
        themes.THEMES[chosen.THEME_NAME] = {}
        self.addCleanup(themes.THEMES.pop, chosen.THEME_NAME, None)
        before = self.state()
        with self.assertRaises(ValueError):
            with chosen.applied(labels, themes):
                pass
        self.assertEqual(themes.THEMES[chosen.THEME_NAME], {})
        self.assertEqual(self.state(), before)

    def test_the_x_menu_is_the_x5_one(self):
        with mock.patch.object(gba_compact, "layer", wraps=gba_compact.layer) as rendered:
            with chosen.applied(labels, themes):
                pass
        self.assertEqual(rendered.call_args.args[2:], (chosen.THEME_NAME, 9))

    def test_the_panel_is_byte_for_byte_the_x5_one(self):
        self.assertEqual(base.build(chosen), base.build(gba_compact_160))

    def test_it_owes_nothing_to_x6(self):
        self.assertFalse(hasattr(chosen, "gba_compact_battle"))


class Theme(unittest.TestCase):
    def setUp(self):
        with chosen.applied(labels, themes) as name:
            self.theme = dict(themes.THEMES[name])

    def test_the_band_is_the_ink_of_x5(self):
        self.assertEqual(self.theme["band"], themes.from_hex("#303038"))
        self.assertEqual(self.theme["band"], 0x1CC6)

    def test_the_band_is_never_zero(self):
        self.assertNotEqual(self.theme["band"], 0)      # 0 laisserait la couleur du jeu

    def test_panels_keep_the_x5_colours(self):
        self.assertEqual(self.theme["panel"], gba_compact.build_theme(themes)["panel"])

    def test_upstream_themes_stay_untouched(self):
        self.assertEqual({name: theme["band"] for name, theme in themes.THEMES.items()},
                         {"classic": themes.bgr555(23, 23, 24), "heartgold": themes.from_hex("#fbd392"),
                          "soulsilver": themes.from_hex("#9abafb")})

    def test_cursor_and_lines_stand_out_from_white_paper(self):
        self.assertGreater(base.contrast(self.theme["band"], themes.WHITE), 12)

    def test_a_full_band_would_be_unreadable(self):
        self.assertLess(base.contrast(BATTLE_INK, self.theme["band"]), 2)


class Layout(unittest.TestCase):
    def test_the_commands_keep_their_order_and_cell(self):
        items = placed("normal")
        self.assertEqual([(x, y) for x, y, _c, _r in items], [(9, 0), (66, 0), (9, 16), (66, 16)])
        self.assertEqual([len(item[2]) for item in items], list(SETS["normal"]))

    def test_every_four_word_set_uses_the_same_grid(self):
        for name in SETS:
            self.assertEqual([item[3] for item in placed(name)],
                             [(2, 3, 5, 9), (59, 3, 5, 9), (2, 19, 5, 9), (59, 19, 5, 9)], name)

    def test_the_park_keeps_one_column_and_image_three(self):
        items = placed("parc")
        self.assertEqual(items[0][3], (2, 3, 5, 9))
        self.assertEqual(items[3][3], (2, 19, 5, 9))
        self.assertEqual((items[3][0], items[3][1]), (9, 16))
        self.assertEqual([item[2] for item in items[1:3]], [[], []])
        self.assertEqual([item[3] for item in items[1:3]], [(0, 16, 0, 0)] * 2)

    def test_the_rival_shows_one_word(self):
        items = placed("rival")
        self.assertEqual(items[0][3], (2, 3, 5, 9))
        self.assertEqual([item[2] for item in items[1:]], [[], [], []])

    def test_every_word_stays_inside_its_column(self):
        for name in (*SETS, *SPARSE):
            for x, _y, codes, _rect in placed(name):
                if codes:
                    limit = chosen.SEPARATOR_X if x == chosen.TEXT_X[0] else labels.CELL_W
                    self.assertLessEqual(x + len(codes) * 6, limit, name)

    def test_the_widest_real_word_fits_on_both_sides(self):
        with chosen.applied(labels, themes):
            items = labels._layout(Font(), words((7, 7, 7, 7)))
        self.assertEqual(len(items), 4)

    def test_a_word_too_wide_for_the_left_column_is_refused(self):
        with chosen.applied(labels, themes):
            with self.assertRaises(labels.LabelError):
                labels._layout(Font(), words((8, 3, 7, 5)))

    def test_a_word_too_wide_for_the_right_column_is_refused(self):
        with chosen.applied(labels, themes):
            with self.assertRaises(labels.LabelError):
                labels._layout(Font(), words((7, 8, 7, 5)))

    def test_a_too_wide_park_word_is_refused(self):
        with chosen.applied(labels, themes):
            with self.assertRaises(labels.LabelError):
                labels._layout_sparse(Font(), [1] * 8, [1] * 5)
            with self.assertRaises(labels.LabelError):
                labels._layout_sparse(Font(), [1] * 5, [1] * 8)

    def test_the_limits_are_the_contract_s(self):
        self.assertEqual(chosen.TEXT_LIMIT, (45, 46))


class Cursor(unittest.TestCase):
    def test_it_is_the_triangle_of_x5(self):
        shape = chosen.triangle((2, 3, 5, 9))
        self.assertEqual(len(shape), 25)
        self.assertEqual(sorted(x for x, y in shape if y == 7), [2, 3, 4, 5, 6])
        self.assertEqual(sorted(y for x, y in shape if x == 2), list(range(3, 12)))
        self.assertEqual(sorted(y for x, y in shape if x == 6), [7])

    def test_it_matches_the_size_of_x5(self):
        self.assertEqual((crossover.CURSOR_WIDTH, crossover.CURSOR_HEIGHT), (5, 9))

    def test_nothing_shows_until_a_choice_is_selected(self):
        for name in (*SETS, *SPARSE):
            self.assertEqual(count(image(name)[1], labels.HILITE), 0, name)

    def test_a_selected_cursor_is_exactly_twenty_five_pixels(self):
        for name, slots in {**{n: range(4) for n in SETS}, "parc": (0, 3), "rival": (0,)}.items():
            for slot in slots:
                items, canvas = image(name, slot)
                lit = {(x, y) for y, row in enumerate(canvas) for x, p in enumerate(row) if p == labels.HILITE}
                self.assertEqual(lit, chosen.triangle(items[slot][3]), (name, slot))

    def test_the_corners_use_the_second_white(self):
        for name, cursors in {"normal": 4, "parc": 2, "rival": 1}.items():
            self.assertEqual(count(image(name)[1], chosen.SPARE_WHITE), 20 * cursors, name)

    def test_the_second_white_is_the_contract_s(self):
        self.assertEqual(chosen.SPARE_WHITE, 11)

    def test_only_the_expected_indices_are_used(self):
        used = {p for row in image("normal", 0)[1] for p in row}
        self.assertEqual(used, {labels.PAPER, labels.FG, labels.SHADOW, chosen.SPARE_WHITE, labels.HILITE})

    def test_a_word_over_the_cursor_is_refused(self):
        canvas = [[labels.PAPER] * labels.CELL_W for _ in range(labels.CELL_H)]
        canvas[3][2] = labels.FG
        with self.assertRaises(labels.LabelError):
            chosen.carve(labels, canvas, (2, 3, 5, 9))

    def test_the_cursor_never_touches_its_word(self):
        for column in (0, 1):
            self.assertGreater(chosen.TEXT_X[column], chosen.CURSOR_X[column] + crossover.CURSOR_WIDTH)


class Separator(unittest.TestCase):
    def column(self, canvas):
        return [y for y in range(labels.CELL_H) if canvas[y][chosen.SEPARATOR_X] == labels.SHADOW]

    def test_it_sits_at_the_contract_position(self):
        canvas = image("normal")[1]
        self.assertEqual([canvas[10][x] for x in (54, 55, 56)],
                         [labels.PAPER, labels.SHADOW, labels.PAPER])

    def test_it_runs_between_the_two_columns(self):
        for name in SETS:
            self.assertEqual(self.column(image(name)[1]), list(range(2, 30)), name)

    def test_it_is_absent_without_a_right_column(self):
        for name in SPARSE:
            self.assertEqual(self.column(image(name)[1]), [], name)

    def test_it_never_changes_with_the_selection(self):
        self.assertEqual(self.column(image("normal", 1)[1]), list(range(2, 30)))


class Images(unittest.TestCase):
    """Le hook ne connait que l'image simple et ses rectangles : l'identite doit tenir."""

    def test_every_set_stays_banded_and_keeps_its_size(self):
        for name in (*SETS, *SPARSE):
            tiles, rects = stored(placed(name))
            self.assertEqual(len(tiles) + len(rects), 1792 + 16, name)

    def test_the_hook_rebuilds_every_selected_image(self):
        for name in SETS:
            items = placed(name)
            with chosen.applied(labels, themes):
                plain = labels._render(Font(), items, None)
                for slot, item in enumerate(items):
                    self.assertEqual(labels._band(plain, item[3]), labels._render(Font(), items, slot))

    def test_other_widths_go_to_the_upstream_renderer(self):
        items = labels._layout_yesno(Font(), words((3, 3)))
        expected = labels._render(Font(), items, 0, labels.YN_CELL_W)
        with chosen.applied(labels, themes):
            self.assertEqual(labels._render(Font(), items, 0, labels.YN_CELL_W), expected)


class Prompts(unittest.TestCase):
    """Oui/Non de combat, de terrain et d'evolution, Pr Chen : meme mise en page, soulignee."""

    def yes_no(self, lengths):
        with chosen.applied(labels, themes):
            return labels._layout_yesno(Font(), [[PLAIN] * n for n in lengths])

    def test_battle_field_and_evolution_yes_no(self):
        items = self.yes_no((3, 3))
        self.assertEqual([item[3] for item in items], [(3, 15, 18, 2), (3, 30, 18, 2)])

    def test_the_words_do_not_move(self):
        moved = [(x, y, c) for x, y, c, _r in self.yes_no((3, 3))]
        native = labels._layout_yesno(Font(), [[PLAIN] * 3] * 2)
        self.assertEqual(moved, [(x, y, c) for x, y, c, _r in native])

    def test_a_clear_row_separates_each_line_from_its_word(self):
        for tall in (PLAIN, TAILED):
            with chosen.applied(labels, themes):
                items = labels._layout_yesno(Font(), [[tall] * 3] * 2)
                canvas = labels._render(Font(), items, None, labels.YN_CELL_W)
            for _x, _y, codes, (x, y, w, h) in items[:1 if tall == TAILED else 2]:
                pixels = {canvas[r][c] for r in range(y - 1, y + h) for c in range(x, x + w)}
                self.assertEqual(pixels, {labels.PAPER})

    def test_selecting_changes_only_the_line(self):
        with chosen.applied(labels, themes):
            items = labels._layout_yesno(Font(), [[PLAIN] * 3] * 2)
            canvas = labels._render(Font(), items, 1, labels.YN_CELL_W)
        self.assertEqual(count(canvas, labels.HILITE), 18 * 2)

    def test_the_prompts_stay_banded(self):
        with chosen.applied(labels, themes):
            items = labels._layout_yesno(Font(), [[PLAIN] * 3] * 2)
            tiles, rects = labels._banded_set(Font(), items, labels.YN_CELL_W, labels.YN_COLS)
        self.assertEqual(len(tiles) + len(rects), 384 + 8)

    def test_the_gender_line_clears_the_cedilla(self):
        with chosen.applied(labels, themes):
            items = labels._layout_row(Font(), [[CEDILLA] * 6, [PLAIN] * 5], labels.GENDER_CELL_W)
            canvas = labels._render(Font(), items, None, labels.GENDER_CELL_W)
        self.assertEqual([item[3] for item in items], [(3, 16, 36, 2), (47, 16, 30, 2)])
        for _x, _y, _codes, (x, y, w, h) in items:
            self.assertEqual({canvas[r][c] for r in range(y - 1, y + h) for c in range(x, x + w)},
                             {labels.PAPER})

    def test_the_gender_words_do_not_move(self):
        with chosen.applied(labels, themes):
            items = labels._layout_row(Font(), [[PLAIN] * 6, [PLAIN] * 5], labels.GENDER_CELL_W)
        native = labels._layout_row(Font(), [[PLAIN] * 6, [PLAIN] * 5], labels.GENDER_CELL_W)
        self.assertEqual([i[:3] for i in items], [i[:3] for i in native])

    def test_the_gender_set_stays_banded(self):
        with chosen.applied(labels, themes):
            items = labels._layout_row(Font(), [[CEDILLA] * 6, [PLAIN] * 5], labels.GENDER_CELL_W)
            tiles, rects = labels._banded_set(Font(), items, labels.GENDER_CELL_W, labels.GENDER_COLS)
        self.assertEqual(len(tiles) + len(rects), 1280 + 8)


class Files(unittest.TestCase):
    def test_the_upstream_layout_this_layer_relies_on(self):
        self.assertEqual((labels.ROW_H, labels.CELL_W, labels.CELL_H, labels.HILITE, labels.PAPER),
                         (16, 112, 32, 12, 15))

    def test_the_command_box_is_the_only_one_of_its_width(self):
        self.assertNotIn(labels.CELL_W, (labels.YN_CELL_W, labels.GENDER_CELL_W))


if __name__ == "__main__":
    unittest.main()
