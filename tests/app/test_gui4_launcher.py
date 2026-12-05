# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""gui4 (style lanceur) : fonctions de dessin sans fenetre, polices de l'utilisateur jamais suivies par Git, et une
vraie fenetre (invisible) qui traverse les ecrans sans erreur, sans aucun reglage capable d'eviter un controle."""
import pathlib
import subprocess
import unittest

from osc.app import gui4
from osc.app.__main__ import build_parser

ROOT = pathlib.Path(__file__).resolve().parents[2]


class DrawingTest(unittest.TestCase):
    def test_title_is_a_giant_1_with_screen_spread_above_the_lowercase(self):
        glyphs = gui4.logo_layout(lambda ch, size: size * 0.5, 0, 100, 120, 60, 20, 0)
        text = "".join(g[2] for g in glyphs)
        self.assertEqual(text, "1ConvertSCREEN")
        big, rest, small = glyphs[0], glyphs[1:8], glyphs[8:]
        self.assertEqual(big[3], 120)
        self.assertTrue(all(g[1] == 100 and g[3] == 60 for g in rest))
        self.assertTrue(all(g[1] < 100 and g[3] == 20 for g in small))
        self.assertAlmostEqual(small[0][0], rest[1][0])                    # au-dessus du « o », pas du « C »
        self.assertAlmostEqual(small[-1][0] + 10, rest[-1][0] + 30)        # finit avec « Convert »

    def test_every_catalogue_output_has_a_plain_name(self):
        from osc import compat
        from osc.registry import Registry
        from osc.universal import route
        names = set(route.NAMES)
        for entry in compat.user_catalog(Registry.load(), include_experimental=True):
            names |= {o["sortie"] for o in entry["sorties"]}
        for name in names:
            self.assertNotEqual(gui4.output_label(name), name, name)
        self.assertEqual(gui4.output_label("lr-swap"), "L+R screen swap")
        self.assertEqual(gui4.output_label("unknown-output"), "unknown-output")

    def test_outline_offsets_fill_a_thick_ring(self):
        self.assertEqual(len(gui4.ring(9)), 48)
        self.assertEqual(len(gui4.ring(2)), 16)
        self.assertAlmostEqual(max(abs(x) for x, _ in gui4.ring(9)), 9)

    def test_scene_colors_follow_the_gradients(self):
        self.assertEqual(gui4.scene_color(0, 1000), gui4.SKY[0][1])
        self.assertEqual(gui4.scene_color(999.9, 1000)[:3], gui4.WATER[-1][1][:3])
        self.assertEqual(gui4.gradient(gui4.SKY, 2.0), gui4.SKY[-1][1])

    def test_scale_fits_the_work_area_and_never_exceeds_windows(self):
        self.assertEqual(gui4.fit_scale(1.5, 3840, 2120), 1.5)
        self.assertLessEqual(gui4.MIN_W * gui4.fit_scale(1.5, 1366, 728), 1366 - 16)
        self.assertEqual(gui4.fit_scale(1.0, 640, 480), 0.75)

    def test_labels_are_shortened_to_fit(self):
        class Font:
            def measure(self, text):
                return 10 * len(text)
        self.assertEqual(gui4.fit_label(Font(), "short", 100), "short")
        end = gui4.fit_label(Font(), "a-very-long-file-name.nds", 100)
        self.assertLessEqual(len(end) * 10, 100)
        self.assertTrue(end.endswith("…"))
        mid = gui4.fit_label(Font(), "C:/some/long/folder/name/out", 120, middle=True)
        self.assertLessEqual(len(mid) * 10, 120)
        self.assertIn("…", mid)
        self.assertTrue(mid.endswith("out"))


class FontTest(unittest.TestCase):
    def test_title_uses_only_fonts_shipped_with_windows(self):
        self.assertEqual(gui4.LOGO_FAMILIES[0], "Impact")
        src = (ROOT / "osc" / "app" / "gui4.py").read_text(encoding="utf-8")
        self.assertNotIn("AddFontResource", src)

    def test_font_files_are_never_tracked(self):
        for sample in ("donnees-locales/polices/x.ttf", "polices/x.otf"):
            done = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", sample])
            self.assertEqual(done.returncode, 0, sample)

    def test_the_launcher_is_the_default_window(self):
        self.assertEqual(build_parser().parse_args([]).interface, "lanceur")


class SafetyTest(unittest.TestCase):
    def test_no_engine_check_can_be_skipped_from_the_window(self):
        src = (ROOT / "osc" / "app" / "gui4.py").read_text(encoding="utf-8")
        for forbidden in ("import subprocess", "urllib", "socket", "webbrowser", "service.run(", "pipeline."):
            self.assertNotIn(forbidden, src)


class WindowTest(unittest.TestCase):
    def test_every_screen_draws(self):
        try:
            import tkinter
            from tkinter import filedialog
            probe = tkinter.Tk()
            probe.destroy()
        except Exception as exc:                        # pas d'affichage : rien a dessiner
            self.skipTest(f"no display: {exc}")
        import dataclasses
        from osc.app import romconvert_model
        from osc.app.controller import Controller
        home = romconvert_model.build(Controller())
        screens = [home] + [dataclasses.replace(home, screen=s, problem="Experimental output: tick the confirmation.",
                                                needs_confirm=True, folder="D:/a/rather/long/folder/name/for/output",
                                                filename="Pokemon---Version-Or-HeartGold.nds")
                            for s in ("ready", "converting", "failed", "refused")]
        current = [home]
        orig = gui4.build
        self.addCleanup(setattr, gui4, "build", orig)
        gui4.build = lambda _c: current[0]
        root = tkinter.Tk()
        try:
            root.attributes("-alpha", 0.0)
            view = gui4.LauncherView(root, tkinter, filedialog, Controller())
            root.update()
            view._redraw_all()
            for model in screens:
                current[0] = model
                view.refresh()
                root.update()
                self.assertTrue(view.cv.find_withtag("ui"), model.screen)
            self.assertTrue(view.cv.find_withtag("scene"))
            self.assertTrue(view.cv.find_withtag("logo"))
            view.close()
        except Exception:
            root.destroy()
            raise


if __name__ == "__main__":
    unittest.main()
