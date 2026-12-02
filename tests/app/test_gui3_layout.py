# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Disposition de gui3 sur petits ecrans (1366x768 a 125 / 150 %) : echelle adaptee, zone des cartes defilante."""
import pathlib
import unittest

from osc.app import gui3

ROOT = pathlib.Path(__file__).resolve().parents[2]


class FitScaleTest(unittest.TestCase):
    def test_small_screen_at_150_percent_falls_back_to_the_100_percent_layout(self):
        # 1366x768, barre des taches 40 px : la maquette (1180 x 700 logiques) ne tient pas a 150 %
        self.assertEqual(gui3.fit_scale(1.5, 1366, 728), 1.0)
        self.assertEqual(gui3.fit_scale(1.25, 1366, 728), 1.0)

    def test_never_below_100_percent_and_never_above_windows_scale(self):
        self.assertEqual(gui3.fit_scale(1.0, 1024, 600), 1.0)
        self.assertEqual(gui3.fit_scale(1.25, 1920, 1040), 1.25)
        self.assertEqual(gui3.fit_scale(1.0, 3840, 2120), 1.0)

    def test_large_screen_keeps_most_of_the_scale(self):
        s = gui3.fit_scale(1.5, 1920, 1040)
        self.assertTrue(1.4 < s < 1.5, s)               # 1920x1080 a 150 % : la hauteur limite a ~1,43
        self.assertLessEqual(gui3.MIN_H * s, 1040 - 40)
        self.assertLessEqual(gui3.MIN_W * s, 1920 - 16)


class EarlyConfigureTest(unittest.TestCase):
    def test_draw_callbacks_before_first_refresh_do_nothing(self):
        # la zone defilante peut emettre <Configure> pendant la construction, avant que le modele existe
        view = object.__new__(gui3.RomConvertView)
        view.verdict = view.stage = view.pills = object()
        self.assertIsNone(view._draw_verdict(force=True))
        self.assertIsNone(view._draw_stage(force=True))
        self.assertIsNone(view._draw_pills(force=True))


class SourceTest(unittest.TestCase):
    def test_cards_are_in_a_scroll_zone_and_text_windows_fit_the_screen(self):
        src = (ROOT / "osc" / "app" / "gui3.py").read_text(encoding="utf-8")
        self.assertIn("grid = self._scroll_zone(main)", src)
        self.assertIn("self.scale = fit_scale(", src)
        self.assertEqual(src.count("work_w - px(20))}x{min(px(560), work_h - px(70))}"), 2)   # aide/notes + signalement


if __name__ == "__main__":
    unittest.main()
