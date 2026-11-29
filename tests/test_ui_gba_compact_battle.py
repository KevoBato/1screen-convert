import unittest
from unittest import mock

from osc import ui
from osc.adapters import hgss_1screen as module
from osc.ui import gba_compact, gba_compact_160, gba_compact_battle as battle

from . import test_ui_gba_compact as base

_onescreen, _rom, labels, themes = module._load()

# Les six ensembles de la ROM : largeur de chaque mot en glyphes de 6 px, ordre des commandes.
SETS = {"normal": (7, 3, 7, 5), "cancel": (7, 3, 7, 7), "safari": (4, 5, 4, 5), "bug": (7, 4, 7, 5)}
SPARSE = {"park": (4, 5), "rival": (7,)}
INK_ROWS = range(3, 13)
PLAIN, TAILED = 1, 2                    # TAILED descend d'un rang, comme le Q d'ATTAQUE
BATTLE_INK = themes.bgr555(10, 10, 11)  # relue sur les captures reelles x5, A0 et D0


class Font(base.FakeFont):
    """Un glyphe plein, sur toute la hauteur d'encre de la vraie police."""

    def glyph(self, code):
        rows = [[labels.PAPER] * 16 for _ in range(16)]
        for y in INK_ROWS:
            rows[y][:5] = [labels.FG] * 5
            rows[y][5] = labels.SHADOW
        if code == TAILED:
            rows[13][:6] = [labels.FG] * 5 + [labels.SHADOW]
        return rows


def words(lengths):
    """Le mot du haut porte la queue : c'est le seul cas de la ROM."""
    return [[TAILED if i == 0 else PLAIN] * length for i, length in enumerate(lengths)]


def placed(name):
    """L'ensemble, tel que la couche le rend a l'amont."""
    with battle.applied(labels, themes):
        if name in SETS:
            return labels._layout(Font(), words(SETS[name]))
        return labels._layout_sparse(Font(), *words(SPARSE[name]))


def native(name):
    if name in SETS:
        return labels._layout(Font(), words(SETS[name]))
    return labels._layout_sparse(Font(), *words(SPARSE[name]))


def banded(items):
    return labels._banded_set(Font(), items, labels.CELL_W, labels.GRID_COLS)


class Seam(unittest.TestCase):
    def state(self):
        return (labels._layout, labels._layout_sparse, labels._layout_yesno, labels._layout_row,
                labels._startmenu, labels._frame_tile, labels._render_strip, labels._startmenu_cell_w)

    def test_the_layer_is_registered_by_name(self):
        self.assertIs(ui.get_layer(battle.NAME), battle)

    def test_x4_and_x5_stay_registered(self):
        self.assertIs(ui.get_layer(gba_compact.NAME), gba_compact)
        self.assertIs(ui.get_layer(gba_compact_160.NAME), gba_compact_160)

    def test_it_keeps_its_own_name_and_theme(self):
        self.assertNotIn(battle.NAME, (gba_compact.NAME, gba_compact_160.NAME))
        self.assertNotIn(battle.THEME_NAME, (gba_compact.THEME_NAME, gba_compact_160.THEME_NAME))

    def test_nothing_is_left_behind(self):
        before = self.state()
        with battle.applied(labels, themes) as name:
            self.assertEqual(name, battle.THEME_NAME)
            self.assertIn(name, themes.THEMES)
            self.assertIsNot(labels._layout, before[0])
            self.assertIsNot(labels._layout_sparse, before[1])
        self.assertEqual(self.state(), before)
        self.assertNotIn(battle.THEME_NAME, themes.THEMES)

    def test_nothing_is_left_behind_after_a_failure(self):
        before = self.state()
        with self.assertRaises(RuntimeError):
            with battle.applied(labels, themes):
                raise RuntimeError("echec")
        self.assertEqual(self.state(), before)
        self.assertNotIn(battle.THEME_NAME, themes.THEMES)

    def test_an_existing_theme_is_never_overwritten(self):
        themes.THEMES[battle.THEME_NAME] = {}
        self.addCleanup(themes.THEMES.pop, battle.THEME_NAME, None)
        before = labels._layout
        with self.assertRaises(ValueError):
            with battle.applied(labels, themes):
                pass
        self.assertEqual(themes.THEMES[battle.THEME_NAME], {})
        self.assertIs(labels._layout, before)

    def test_the_x_menu_is_the_x5_one(self):
        with mock.patch.object(gba_compact, "layer", wraps=gba_compact.layer) as rendered:
            with battle.applied(labels, themes):
                pass
        self.assertEqual(rendered.call_args.args[2:], (battle.THEME_NAME, 9))

    def test_the_panel_is_byte_for_byte_the_x5_one(self):
        self.assertEqual(base.build(battle), base.build(gba_compact_160))


class Theme(unittest.TestCase):
    def setUp(self):
        with battle.applied(labels, themes) as name:
            self.theme = dict(themes.THEMES[name])
        self.panel = gba_compact.build_theme(themes)["panel"]

    def test_the_band_is_the_chosen_blue(self):
        self.assertEqual(self.theme["band"], themes.from_hex("#a0b8e8"))
        self.assertEqual(self.theme["band"], 0x72D3)

    def test_panels_keep_the_x5_colours(self):
        self.assertEqual(self.theme["panel"], self.panel)

    def test_the_other_layers_keep_the_orange_band(self):
        self.assertEqual(gba_compact.build_theme(themes)["band"], themes.from_hex("#fbd392"))

    def test_upstream_themes_stay_untouched(self):
        self.assertEqual({name: theme["band"] for name, theme in themes.THEMES.items()},
                         {"classic": themes.bgr555(23, 23, 24), "heartgold": themes.from_hex("#fbd392"),
                          "soulsilver": themes.from_hex("#9abafb")})

    def test_battle_ink_stays_readable_on_the_band(self):
        self.assertGreater(base.contrast(BATTLE_INK, self.theme["band"]), 3.7)

    def test_the_band_stands_out_from_white_paper(self):
        self.assertGreater(base.contrast(self.theme["band"], themes.WHITE), 2)


class Rectangles(unittest.TestCase):
    def test_all_six_sets_are_covered(self):
        self.assertEqual(len(SETS) + len(SPARSE), 6)

    def test_every_word_gets_a_line_of_its_own_width(self):
        for name in (*SETS, *SPARSE):
            for x, y, codes, rect in placed(name):
                if codes:
                    self.assertEqual(rect, (x, 15 if y == 0 else 30, len(codes) * 6, 2), name)

    def test_the_line_is_two_pixels_tall(self):
        self.assertEqual(battle.UNDERLINE_H, 2)

    def test_the_lower_line_ends_on_the_last_row_of_the_box(self):
        self.assertEqual(battle.UNDERLINE_TOP[labels.ROW_H] + battle.UNDERLINE_H, labels.CELL_H)

    def test_an_empty_slot_stays_empty(self):
        for name in SPARSE:
            for item, plain in zip(placed(name), native(name)):
                if not item[2]:
                    self.assertEqual(item, plain, name)

    def test_park_and_rival_keep_their_empty_slots(self):
        self.assertEqual(sum(1 for item in placed("park") if not item[2]), 2)
        self.assertEqual(sum(1 for item in placed("rival") if not item[2]), 3)

    def test_no_word_moves(self):
        for name in (*SETS, *SPARSE):
            moved = [(x, y, codes) for x, y, codes, _rect in placed(name)]
            self.assertEqual(moved, [(x, y, codes) for x, y, codes, _rect in native(name)], name)

    def test_command_order_is_kept(self):
        lengths = [len(item[2]) for item in placed("safari")]
        self.assertEqual(tuple(lengths), SETS["safari"])

    def test_every_line_stays_inside_the_box(self):
        for name in (*SETS, *SPARSE):
            for _x, _y, codes, (x, y, w, h) in placed(name):
                if codes:
                    self.assertGreaterEqual(x, 0)
                    self.assertLessEqual(x + w, labels.CELL_W, name)
                    self.assertLessEqual(y + h, labels.CELL_H, name)

    def test_lines_never_meet(self):
        for name in (*SETS, *SPARSE):
            rects = [item[3] for item in placed(name) if item[2]]
            for a in rects:
                for b in rects:
                    if a is not b and a[1] == b[1]:
                        self.assertTrue(a[0] + a[2] < b[0] or b[0] + b[2] < a[0], name)

    def test_a_clear_row_separates_every_line_from_any_ink(self):
        for name in (*SETS, *SPARSE):
            items = placed(name)
            plain = labels._render(Font(), items, None)
            for _x, _y, codes, (x, y, w, h) in items:
                if codes:
                    pixels = {plain[row][col] for row in range(y - 1, y + h) for col in range(x, x + w)}
                    self.assertEqual(pixels, {labels.PAPER}, name)

    def test_the_upper_line_clears_the_words_below(self):
        for name in (*SETS, *SPARSE):
            items = placed(name)
            plain = labels._render(Font(), items, None)
            below = {row for row in range(labels.ROW_H, labels.CELL_H)
                     if any(p != labels.PAPER for p in plain[row])}
            if below:
                self.assertGreater(min(below), battle.UNDERLINE_TOP[0] + battle.UNDERLINE_H, name)


class Images(unittest.TestCase):
    """Le hook ne connait que l'image simple et ses rectangles : l'identite doit tenir."""

    def test_every_set_stays_banded_with_the_same_plain_image(self):
        for name in (*SETS, *SPARSE):
            image, rects = banded(placed(name))
            self.assertEqual(image, banded(native(name))[0], name)
            self.assertEqual(len(image) + len(rects), 1792 + 16, name)

    def test_selecting_changes_only_the_line(self):
        items = placed("normal")
        plain = labels._render(Font(), items, None)
        for selected, (_x, _y, _codes, (x, y, w, h)) in enumerate(items):
            image = labels._render(Font(), items, selected)
            changed = {(col, row) for row in range(labels.CELL_H) for col in range(labels.CELL_W)
                       if image[row][col] != plain[row][col]}
            self.assertEqual(changed, {(col, row) for row in range(y, y + h)
                                       for col in range(x, x + w)})

    def test_a_selected_line_is_band_coloured(self):
        items = placed("normal")
        image = labels._render(Font(), items, 0)
        x, y, w, h = items[0][3]
        self.assertEqual({image[row][col] for row in range(y, y + h) for col in range(x, x + w)},
                         {labels.HILITE})


class OtherPrompts(unittest.TestCase):
    def test_yes_no_keep_their_full_band(self):
        with battle.applied(labels, themes):
            items = labels._layout_yesno(Font(), words((3, 3)))
        self.assertEqual(items, labels._layout_yesno(Font(), words((3, 3))))
        self.assertEqual([item[3] for item in items], [(0, 0, 24, 16), (0, 16, 24, 16)])

    def test_the_gender_row_keeps_its_full_band(self):
        with battle.applied(labels, themes):
            items = labels._layout_row(Font(), words((6, 5)), labels.GENDER_CELL_W)
        self.assertEqual(items, labels._layout_row(Font(), words((6, 5)), labels.GENDER_CELL_W))


class Files(unittest.TestCase):
    def test_the_upstream_layout_this_layer_relies_on(self):
        self.assertEqual((labels.ROW_H, labels.CELL_H, labels.HILITE), (16, 32, 12))

    def test_command_sets_are_still_stored_banded(self):
        self.assertEqual(labels.BANDED, 0x8000)


if __name__ == "__main__":
    unittest.main()
