# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Combats triples et rotatifs (Gen 5), tests cibles : l'acteur courant change, la barre, les PP, les couleurs et le
panneau Y suivent le bon Pokemon, tout est rendu au jeu entre deux acteurs, et un pointeur d'acteur hors de la RAM
ne fait rien lire. Ces tests ne remplacent pas un essai en jeu (CODE_TESTED_LIMITED)."""
import unittest

from osc.universal import attack_bar, wide_d
from tests.multi.test_wide_d import (BPP, BPP2, BPP3, Z, bar_palettes, bar_tiles, details_machine, free_index,
                                     model_panel, panel, panel_map)

TEAM = {BPP: (206, 57, 14, 127), BPP2: (58, 249, 206, 19), BPP3: (94, 85, 7, 8)}


def bitmap_of(m):
    return bytes(m.mem.read(0x06218000 + 0x280 * 32 + i, 1) for i in range(384 * 32))


def choose(m, actor, cursor_row=31):
    """Le jeu passe la main a `actor` : attaques de ce Pokemon, pointeur d'acteur, page redessinee (curseur)."""
    for k, i in enumerate(TEAM[actor]):
        m.mem.write(actor + 0x104 + 14 * k, i, 2)
    m.mem.write(Z + 8, actor, 4)
    m.mem.write(0x07000420, cursor_row, 2)


class TripleRotation(unittest.TestCase):
    def check_actor(self, m, blob, badges, actor, sel=1):
        ids = TEAM[actor]
        m.key(wide_d.KEY_DETAILS)
        m.irq()
        self.assertEqual(panel(m), model_panel(blob, ids[sel], sel, badges, free_index(badges[sel])), hex(actor))
        bitmap = bitmap_of(m)
        self.assertEqual(bar_tiles(m), attack_bar.render(bitmap, badges, sel)[0], hex(actor))   # noms, PP : jeu
        got, want = bar_palettes(m), attack_bar.render(bitmap, badges, sel, [i % 17 for i in ids])[1]
        for i in (attack_bar.I_ICON, attack_bar.I_ICON_DK, attack_bar.I_ACCENT):              # couleurs du panneau
            got[1][i] = want[1][i]
        self.assertEqual(got, want, hex(actor))
        m.key(0)
        m.irq()
        self.assertEqual(set(panel_map(m)), {0}, hex(actor))                                   # Y relachee

    def test_triple_turn_three_actors_in_order(self):
        m, blob, badges = details_machine(sel=1)
        for actor in (BPP, BPP2, BPP3):
            choose(m, actor)
            self.check_actor(m, blob, badges, actor)

    def test_rotation_back_and_forth_refreshes_every_time(self):
        m, blob, badges = details_machine(sel=1)
        for actor in (BPP, BPP2, BPP3, BPP2, BPP):
            choose(m, actor)
            self.check_actor(m, blob, badges, actor)

    def test_actor_outside_ram_or_misaligned_reads_nothing(self):
        for bad in (0, 0x01FF8000, 0x02400000, 0x0225B001, 0x0E000000):
            m, blob, badges = details_machine(sel=1)
            m.mem.write(Z + 8, bad, 4)
            m.key(wide_d.KEY_DETAILS)
            m.irq()
            self.assertEqual(set(panel_map(m)), {0}, hex(bad))                                  # pas de panneau
            self.assertEqual(bar_palettes(m), attack_bar.render(bitmap_of(m), badges, 1)[1], hex(bad))


if __name__ == "__main__":
    unittest.main()
