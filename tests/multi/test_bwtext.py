# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Textes de 5e generation : chiffrement, reecriture sur place, retour a la ligne avant le nom du Pokemon."""
import struct
import unittest

from osc.universal import bwtext


def make_file(strings, key=0x1234):
    """Fichier d'une section ; chaque chaine terminee par 0xFFFF, chiffree avec la cle `key`."""
    nent = len(strings)
    table, data = bytearray(), bytearray()
    for s in strings:
        plain = list(s) + [bwtext.END]
        table += struct.pack("<IHH", 4 + 8 * nent + len(data), len(plain), 0)
        data += struct.pack(f"<{len(plain)}H", *bwtext._crypt(plain, key))
    body = table + data
    section = struct.pack("<I", 4 + len(body)) + body
    return struct.pack("<HHII", 1, nent, len(section), 0) + struct.pack("<I", 16) + section


PROMPT = [ord(c) for c in "Que doit faire "] + [bwtext.VAR, 0x10C, 1, 0] + [ord("?")]


class Codec(unittest.TestCase):
    def test_decode_recovers_the_text(self):
        f = make_file([PROMPT, [ord("A")]])
        secs = bwtext.decode(f)
        self.assertEqual(secs[0][0][0], PROMPT + [bwtext.END])
        self.assertEqual(secs[0][1][0], [ord("A"), bwtext.END])

    def test_line_break_replaces_the_space_before_the_name(self):
        new = bwtext.break_before_name(PROMPT + [bwtext.END])
        self.assertEqual(new[14], bwtext.NEWLINE)
        self.assertEqual(new[:14], PROMPT[:14])
        self.assertIsNone(bwtext.break_before_name(new))                       # deja coupe
        self.assertIsNone(bwtext.break_before_name([0x30C4, bwtext.VAR, 0x100, 1, 0, bwtext.END]))   # sans espace

    def test_patch_entry_changes_only_that_string(self):
        f = make_file([PROMPT, [ord("A"), ord("B")]])
        secs = bwtext.decode(f)
        g = bwtext.patch_entry(f, 0, 0, bwtext.break_before_name(secs[0][0][0]))
        self.assertEqual(sum(a != b for a, b in zip(f, g)), 2)
        self.assertEqual(len(f), len(g))
        again = bwtext.decode(g)
        self.assertEqual(again[0][0][0][14], bwtext.NEWLINE)
        self.assertEqual(again[0][1][0], secs[0][1][0])
        with self.assertRaises(ValueError):
            bwtext.patch_entry(f, 0, 0, [1, 2])


if __name__ == "__main__":
    unittest.main()
