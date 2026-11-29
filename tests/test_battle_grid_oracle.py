"""Oracle de navigation du menu de combat x7, pour TOUS les jeux de commandes que le hook dessine.

Le tableau du curseur (overlay 12) est commun aux menus principaux : standard, second Pokemon d'un combat
double (RETOUR), Safari, Concours ; Parc et premier rival utilisent la disposition clairsemee. Pour chaque
position atteignable du curseur, la commande que le jeu execute, l'image que le hook choisit et la case ou
la couche x7 dessine le mot doivent coincider. Statique : AUCUN essai en jeu n'est implique.
"""

import struct
import unittest

from osc.adapters import hgss_code
from osc.ui import crossover, gba_compact_grid as grid_layer

CHOSEN = hgss_code.PATCH_SETS[hgss_code.BATTLE_GRID]
COLS, ROWS = 3, 2
UNREACHABLE = 0xFF


class FakeLabels:
    ROW_H = 16
    PAPER = 15

    class LabelError(Exception):
        pass

    @staticmethod
    def _text_width(font, codes):
        return 6 * len(codes)


def cursor_table(after: bool) -> list[int]:
    words = CHOSEN.edits[:3]                    # le tableau du curseur : trois demi-mots consecutifs
    assert [e.offset for e in words] == [words[0].offset + 2 * i for i in range(3)]
    raw = b"".join(struct.pack("<H", e.after if after else e.before) for e in words)
    return list(raw)


def cell_of(rect):
    x, y, _w, _h = rect
    return grid_layer.CURSOR_X.index(x), y // FakeLabels.ROW_H


def oracle(table, hook_map, placed):
    """Rend la liste des incoherences (vide si la navigation est coherente)."""
    bad = []
    for pos in range(COLS * ROWS):
        command = table[pos]
        if command == UNREACHABLE:
            continue
        image = hook_map[pos]
        if image != command:
            bad.append(f"position {pos} : commande {command}, image {image}")
            continue
        _x, _y, codes, rect = placed[image]
        if not codes:
            bad.append(f"position {pos} : mot absent")
        elif cell_of(rect) != (pos % COLS, pos // COLS):
            bad.append(f"position {pos} : mot dessine en {cell_of(rect)}")
    return bad


class GridOracle(unittest.TestCase):
    def setUp(self):
        self.placed = grid_layer.grid(FakeLabels, None, [[1] * 5, [2] * 3, [3] * 6, [4] * 5])

    def test_the_patched_tables_are_the_pinned_ones(self):
        self.assertEqual(cursor_table(True), [0, 1, 0xFF, 2, 3, 0xFF])
        self.assertEqual(list(CHOSEN.hook_after), [0, 1, 0, 2, 3, 0])

    def test_every_four_word_set_is_coherent(self):
        # standard, RETOUR (double), Safari et Concours passent tous par grid() : meme geometrie
        self.assertEqual(oracle(cursor_table(True), CHOSEN.hook_after, self.placed), [])

    def test_each_command_is_reachable_exactly_once(self):
        reachable = [c for c in cursor_table(True) if c != UNREACHABLE]
        self.assertEqual(sorted(reachable), [0, 1, 2, 3])

    def test_unreachable_positions_cannot_be_drawn(self):
        table = cursor_table(True)
        self.assertEqual([p for p in range(6) if table[p] == UNREACHABLE], [2, 5])

    def test_the_native_table_does_not_fit_the_grid(self):
        # Garde-fou de l'oracle : le tableau natif (ATTAQUE sur toute la ligne) est refuse avec la grille x7.
        self.assertNotEqual(oracle(cursor_table(False), CHOSEN.hook_before, self.placed), [])

    def test_any_swapped_pair_is_detected(self):
        base = cursor_table(True)
        for a in range(6):
            for b in range(a + 1, 6):
                if base[a] == base[b]:
                    continue
                table = list(base)
                table[a], table[b] = table[b], table[a]
                with self.subTest(a=a, b=b):
                    self.assertNotEqual(oracle(table, CHOSEN.hook_after, self.placed), [])


class SparseOracle(unittest.TestCase):
    """Parc (BALL au-dessus de FUITE, curseur 1 x 2 par menuY) et premier rival (ATTAQUE seule)."""

    def test_pal_park_is_vertical_and_keeps_image_three_for_run(self):
        placed = grid_layer.sparse(FakeLabels, None, [1] * 4, [2] * 5)
        self.assertEqual(cell_of(placed[0][3]), (0, 0))
        self.assertEqual(cell_of(placed[3][3]), (0, 1))     # Bas depuis BALL mene a FUITE
        self.assertEqual([bool(p[2]) for p in placed], [True, False, False, True])

    def test_the_first_rival_has_one_word(self):
        placed = grid_layer.sparse(FakeLabels, None, [1] * 7)
        self.assertEqual([bool(p[2]) for p in placed], [True, False, False, False])

    def test_too_wide_a_word_is_refused_not_cut(self):
        with self.assertRaises(FakeLabels.LabelError):
            grid_layer.place(FakeLabels, None, [1] * 9, 0, 0)        # 54 px > 45 px


if __name__ == "__main__":
    unittest.main()
