# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Disposition de gui3 sur petits ecrans (1366x768 a 125 / 150 %) : echelle adaptee, zone des cartes defilante,
contenu complet en compact, case de confirmation dessinee a l'echelle, nom de fichier sur une ligne."""
import pathlib
import unittest

from osc.app import gui3

ROOT = pathlib.Path(__file__).resolve().parents[2]


class FitScaleTest(unittest.TestCase):
    def test_small_screen_at_125_or_150_percent_gets_a_middle_scale(self):
        # 1366x768, barre des taches 40 px : la largeur (1180 logiques) limite a ~1,14, la hauteur (620 logiques,
        # la zone des cartes defile) a ~1,11 ; plus de repli a 100 %
        for dpi in (1.25, 1.5):
            s = gui3.fit_scale(dpi, 1366, 728)
            self.assertTrue(1.1 <= s <= 1.12, s)
            self.assertLessEqual(gui3.MIN_W * s, 1366 - 16)
            self.assertLessEqual(gui3.MIN_H_SCROLL * s, 728 - 40)

    def test_never_below_100_percent_and_never_above_windows_scale(self):
        self.assertEqual(gui3.fit_scale(1.0, 1024, 600), 1.0)
        self.assertEqual(gui3.fit_scale(1.25, 1920, 1040), 1.25)
        self.assertEqual(gui3.fit_scale(1.0, 3840, 2120), 1.0)
        self.assertEqual(gui3.fit_scale(1.0, 1366, 728), 1.0)

    def test_large_screen_keeps_the_windows_scale(self):
        self.assertEqual(gui3.fit_scale(1.5, 1920, 1040), 1.5)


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


class CompactContentTest(unittest.TestCase):
    def test_compact_mode_keeps_every_rom_row_and_the_blue_note(self):
        src = (ROOT / "osc" / "app" / "gui3.py").read_text(encoding="utf-8")
        self.assertNotIn("m.rom_rows[:1]", src)
        self.assertNotIn("self.safe.grid_remove()", src)

    def test_confirmation_is_a_scaled_drawn_box_not_the_native_checkbutton(self):
        src = (ROOT / "osc" / "app" / "gui3.py").read_text(encoding="utf-8")
        self.assertNotIn("tk.Checkbutton(", src)
        self.assertIn('self.confirm = self._checkbox(body, "Experimental output: I keep a copy of my saves")', src)


class FitTextTest(unittest.TestCase):
    class _Font:
        def measure(self, text):
            return 10 * len(text)

    class _Label:
        _font_key = "body_b"

        def configure(self, text):
            self.text = text

    def test_long_name_is_shortened_in_the_middle_and_kept_in_full(self):
        view = object.__new__(gui3.RomConvertView)
        view.f = {"body_b": self._Font()}
        lab = self._Label()
        name = "Pokemon---Version-Or-HeartGold-France-crossover-x7.nds"
        shown = view._fit_text(lab, name, 200)
        self.assertLessEqual(len(shown) * 10, 200)
        self.assertIn("…", shown)
        self.assertTrue(shown.endswith(".nds"))
        self.assertEqual(lab._full, name)
        self.assertEqual(view._fit_text(lab, "short.nds", 200), "short.nds")
        self.assertIsNone(lab._full)


if __name__ == "__main__":
    unittest.main()
