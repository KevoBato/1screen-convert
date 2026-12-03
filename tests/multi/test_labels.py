# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Libelles du menu de commandes dans la langue de la ROM (labels.py) : langue tiree du code du jeu, table des
libelles, chaque libelle tient dans sa pastille, francais identique a l'art fige, programmes Gen 4 et Gen 5."""
import json
import unittest
from unittest import mock

from osc.universal import gen4_bar as g, gen4_wide as gw, labels as L, oscfont, wide_d


def frozen():
    return json.loads(L.DATA.read_text(encoding="utf-8"))


class Language(unittest.TestCase):
    def test_game_code_letter(self):
        for code, lang in (("CPUF", "fr"), ("IRBF", "fr"), ("IREF", "fr"), ("CPUE", "en"), ("CPUP", "en"),
                           ("IREO", "en"), ("IRBO", "en"), ("CPUS", "es"), ("IRBS", "es"), ("CPUD", "de"),
                           ("IRAD", "de"), ("CPUI", "it"), ("IRDI", "it"), ("CPUJ", "en"), ("IRBK", "en"),
                           ("CPUX", "en"), ("CPU", "en"), ("", "en"), (None, "en"), ("cpuf", "fr")):
            self.assertEqual(L.lang_of(code), lang, code)

    def test_bytes_and_header(self):
        self.assertEqual(L.lang_of(b"IRBF"), "fr")
        self.assertEqual(L.lang_of(b"POKEMON PL\0\0CPUD01"), "de")      # en-tete : code en 0x0C-0x0F
        self.assertEqual(L.lang_of(b"\xff\xff\xff\xff"), "en")

    def test_unknown_language_is_english(self):
        self.assertEqual(L.commands("xx"), L.COMMANDS["en"])
        self.assertEqual(L.bar("xx"), L.bar("en"))


class Table(unittest.TestCase):
    def test_official_labels(self):
        self.assertEqual(L.COMMANDS["fr"], ("ATTAQUE", "SAC", "POKéMON", "FUITE"))
        self.assertEqual(L.COMMANDS["en"], ("FIGHT", "BAG", "POKéMON", "RUN"))
        self.assertEqual(L.COMMANDS["es"], ("LUCHAR", "MOCHILA", "POKéMON", "HUIR"))
        self.assertEqual(L.COMMANDS["de"], ("KAMPF", "BEUTEL", "POKéMON", "FLUCHT"))
        self.assertEqual(L.COMMANDS["it"], ("LOTTA", "STRUMENTI", "POKéMON", "FUGA"))
        self.assertEqual(set(L.COMMANDS), set(L.LANGS))

    def test_every_label_is_in_the_font(self):
        for lang in L.LANGS:
            for text in L.commands(lang):
                self.assertIsNotNone(oscfont.layout(text), text)


class Art(unittest.TestCase):
    def test_french_is_the_frozen_art_byte_for_byte(self):
        d, fr = frozen(), L.bar("fr")
        self.assertEqual(fr["tiles"], d["tiles"])
        self.assertEqual(fr["map"], d["map"])
        self.assertEqual(fr, d)
        self.assertEqual(wide_d.data("fr"), wide_d.data())
        self.assertEqual(g.render_commands_art("fr"), g.render_commands_art())

    def test_frozen_art_has_no_flipped_tile(self):
        self.assertFalse(any(e & 0xC00 for e in frozen()["map"] if e is not None))

    def test_labels_stay_inside_their_pill(self):
        px = L.decode(frozen())
        for lang in L.LANGS:
            for k, text in enumerate(L.commands(lang)):
                x0, y0, x1, y1 = L.pill_box(px, k)
                pts = L.label_pixels(text, (x0, y0, x1, y1))
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                self.assertGreaterEqual(min(xs), x0 + 3, (lang, text))  # 2 px de fond au moins avant le contour
                self.assertLessEqual(max(xs), x1 - 3, (lang, text))
                self.assertGreater(min(ys), y0 + 1, (lang, text))
                self.assertLess(max(ys), y1 - 1, (lang, text))
                left, right = min(xs) - x0, x1 - max(xs)
                self.assertLessEqual(abs(left - right), 1, (lang, text))   # centre

    def test_only_the_label_band_changes(self):
        base = L.decode(frozen())
        boxes = [L.pill_box(base, k) for k in range(4)]
        for lang in L.LANGS:
            px = L.decode(L.bar(lang))
            self.assertEqual(set(px), set(base))
            for p, v in px.items():
                if v == base[p]:
                    continue
                inside = any(x0 < p[0] < x1 and y0 + L.TEXT_DY <= p[1] < y0 + L.TEXT_DY + L.TEXT_ROWS
                             for x0, y0, x1, _ in boxes)
                self.assertTrue(inside, (lang, p))

    def test_drawn_labels_are_the_osc_font(self):
        base = L.decode(frozen())
        for lang in L.LANGS:
            px = L.decode(L.bar(lang))
            for k, text in enumerate(L.commands(lang)):
                pal, _, white = L.PILLS[k]
                box = L.pill_box(base, k)
                want = {p for p, v in L.label_pixels(text, box).items() if v == oscfont.BODY}
                x0, y0, x1, _ = box
                got = {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y0 + 22)
                       if px.get((x, y)) == (pal, white) and y >= y0 + L.TEXT_DY}
                self.assertEqual(got, want, (lang, text))

    def test_languages_differ_and_tiles_fit_before_the_move_bar(self):
        seen = set()
        for lang in L.LANGS:
            tiles, cells, palettes, select = wide_d.data(lang)
            self.assertLessEqual(len(tiles) // 32, wide_d.AB_TILE0, lang)  # tuile 0 + tuiles du menu < 128
            self.assertTrue(all(1 <= (e & 0x3FF) < len(tiles) // 32 for _, _, e in cells), lang)
            self.assertEqual((palettes, select), wide_d.data("fr")[2:], lang)
            seen.add(tiles)
        self.assertEqual(len(seen), len(L.LANGS))

    def test_gen4_model_uses_the_localised_art(self):
        for lang in L.LANGS:
            buf, slots, _ = g.render_commands_art(lang)
            d = L.bar(lang)
            px = L.decode(d)
            row_off = d["row0"] - g.ab.REGION_ROW0
            for (x, y), (_, v) in px.items():
                self.assertEqual(g.ab.nib(buf, x, y + row_off * 8), v, (lang, x, y))
        self.assertNotEqual(g.render_commands_art("en")[0], g.render_commands_art("fr")[0])


class Programs(unittest.TestCase):
    def test_gen5_program_carries_the_language_tiles(self):
        from tests.multi import test_wide_d as tw
        for lang in L.LANGS:
            spec = wide_d.WideD(0x100, tw.BGPTR, lang=lang)
            blob, _ = wide_d.build(tw.IRQ, tw.AUTO, spec, 0x01FF8000)
            tiles = wide_d.data(lang)[0]
            self.assertEqual(blob[-len(tiles):], tiles, lang)

    def test_gen5_command_page_shows_the_language_on_bg2(self):
        import dataclasses
        from tests.multi import test_wide_d as tw
        for lang in ("en", "it"):
            spec = dataclasses.replace(tw.SPEC, lang=lang)
            auto = dataclasses.replace(tw.AUTO, wide_d=spec)
            with mock.patch.object(tw, "SPEC", spec), mock.patch.object(tw, "AUTO", auto):
                m = tw.Machine()
                m.irq()
            tiles, cells, _, _ = wide_d.data(lang)
            self.assertEqual(bytes(m.vram[0x18000:0x18000 + len(tiles)]), tiles, lang)
            for r, c, e in cells:
                self.assertEqual(m.r16(tw.BG2_MAP + (r * 32 + c) * 2), e, (lang, r, c))

    def test_gen4_data_block_carries_the_language_tiles(self):
        for lang in ("fr", "en", "es"):
            blob, lay = gw.build_data({}, 0x02100000, lang)
            cbuf, cslots, _ = g.render_commands_art(lang)
            cuniq, _, _ = gw._art_tables(cbuf, cslots)
            at = lay.cuniq - 0x02100000
            self.assertEqual(blob[at:at + 32 * len(cuniq)], b"".join(cuniq), lang)


if __name__ == "__main__":
    unittest.main()
