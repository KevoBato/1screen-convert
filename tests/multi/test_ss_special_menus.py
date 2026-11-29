# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""SoulSilver FR experimental, OSC-SS-GAMEPLAY-QUALIFICATION-02 : menus de combat SPECIAUX (M5 combat double,
M6 Safari, Concours de capture, Parc des Amis, ATTAQUE seule) au niveau du CODE, sans aucune ROM.

On EXECUTE dans le micro-simulateur Thumb la fonction amont `OneScreen_BattleMenu` de la charge utile v36 LIVREE
(octets reels de hook.bin), avec et sans le correctif `battle-cursor-shown`, sur un bloc d'etiquettes SYNTHETIQUE
au format de labels.py (signature 1SLB, fiches de geometrie, images a bande) : aucune police ni texte du jeu.

Ce qui est demontre, pour chaque geometrie a bande (0 commande, 1 Oui/Non de combat - invariant de M1 -,
5 double / ANNULER, 6 Safari, 7 Concours, 8 Parc des Amis, 9 ATTAQUE seule) et chaque choix :
  - l'image neutre est copiee a l'identique quel que soit l'etat du curseur ;
  - curseur du jeu actif : la bande est demandee (BandRect) pour CETTE fiche et CE choix ;
  - curseur inactif : aucune bande, et seulement avec le correctif ;
  - hors combat, ou charge utile d'origine : la bande est toujours demandee (amont inchange) ;
  - effacement (derniere image) : remplissage, aucune bande, avec ou sans correctif ;
  - pile et registres preserves.
Ce qui n'est PAS demontre : le choix de la geometrie par le jeu (OneScreen_BattleImage lit l'etat reel du combat),
le rendu a l'ecran, le comportement du curseur du jeu dans ces modes. Un PASS ici n'est pas un PASS de jeu.
"""

import struct
import unittest

from osc.adapters import hgss_hook as H
from osc.adapters.hgss_1screen import _load
from tests.sim import thumbsim

C = H.PATCH_SETS[H.BATTLE_CURSOR]
PAYLOAD, META = _load()[1].load_payload()
PATCHED = H.patched_payload(PAYLOAD, C)
SYMS = {k: v if isinstance(v, int) else int(v, 16) for k, v in META["symbols"].items()}
from onescreen import labels as Lb  # noqa: E402  (chemin installe par _load)

BI = 0x02100000                         # BattleInput synthetique
VRAM = 0x02200000                       # lignes de destination simulees, en RAM principale
# geometrie -> nombre de choix ; 1 = Oui/Non de combat (invite « changer de Pokemon ? » de M1, et M3)
GEOS = {0: 4, 1: 2, 5: 4, 6: 4, 7: 4, 8: 2, 9: 1}
MODES = {5: "cancel", 6: "safari", 7: "bug", 8: "park", 9: "rival"}
ROW_BYTES = Lb.GRID_COLS * 32
IMAGE_BYTES = ROW_BYTES * Lb.GRID_ROWS


class MachineX(thumbsim.Machine):
    """LDRSB / LDRSH a decalage registre (format Thumb 8), absents de thumbsim : necessaires a l'amont."""

    def step(self):
        pc = self.r[15]
        if pc not in self.hle:
            ins = self._fetch(pc)
            if ins >> 9 in (0x2B, 0x2F):
                self.cur, self.steps = pc, self.steps + 1
                ro, rb, rd = (ins >> 6) & 7, (ins >> 3) & 7, ins & 7
                size = 1 if ins >> 9 == 0x2B else 2
                v = self.read((self.r[rb] + self.r[ro]) & 0xFFFFFFFF, size)
                self.r[rd] = (v - (1 << (8 * size)) if v >> (8 * size - 1) else v) & 0xFFFFFFFF
                self.r[15] = pc + 2
                return
        super().step()


def rows_for(geo):
    return tuple(VRAM + geo * 0x10000 + r * 0x1000 for r in range(Lb.GRID_ROWS))


def blob():
    """Bloc au format amont : en-tete, 5 fiches de tete, fiches supplementaires a EXTRA_GEO_OFF, images a bande."""
    records, data = {}, b""
    for geo, n in GEOS.items():
        plain = bytes([0x10 + geo]) * IMAGE_BYTES
        rects = b"".join(struct.pack("<BBBB", 8 * c, 4, 40, 12) for c in range(n))
        records[geo] = struct.pack("<IIHH", Lb.BLOB_HEADER + len(data), IMAGE_BYTES, ROW_BYTES,
                                   (n + 1) | Lb.BANDED) + struct.pack(f"<{Lb.GRID_ROWS}I", *rows_for(geo))
        data += plain + rects
    empty = struct.pack("<IIHH", 0, 0, ROW_BYTES, 0) + bytes(4 * Lb.GRID_ROWS)
    out = bytearray(struct.pack("<4sBBH", Lb.BLOB_MAGIC, Lb.GRID_ROWS, Lb.GEO_COUNT, 0))
    for g in range(Lb.GEO_HEAD_COUNT):
        out += records.get(g, empty)
    out += bytes(Lb.EXTRA_GEO_OFF - len(out))
    for g in range(Lb.GEO_HEAD_COUNT, Lb.GEO_COUNT):
        out += records.get(g, empty)
    assert len(out) == Lb.BLOB_HEADER
    return bytes(out) + data


BLOB = blob()


def record_addr(geo):
    base = SYMS["OneScreen_Labels"]
    return base + 8 + geo * Lb.GEO_RECORD if geo < Lb.GEO_HEAD_COUNT else \
        base + Lb.EXTRA_GEO_OFF + (geo - Lb.GEO_HEAD_COUNT) * Lb.GEO_RECORD


def menu(payload, geo, image, enabled=None, in_battle=True):
    """Appelle OneScreen_BattleMenu((geo << 4) | image) ; rend (appels BandRect, lignes ecrites, pile/registres)."""
    m = MachineX()
    m.load(C.load_addr, payload)
    m.load(SYMS["OneScreen_Labels"], BLOB)
    calls = []
    m.hle[SYMS["OneScreen_BattleInput"]] = lambda mm: mm.r.__setitem__(0, BI if in_battle else 0)
    m.hle[SYMS["OneScreen_BandRect"]] = lambda mm: calls.append((mm.r[0], mm.r[1]))
    if enabled is not None:
        m.write(BI + 0x6DC, 1, enabled)
    m.r[4], m.r[5], m.r[6], m.r[7] = 0x44, 0x55, 0x66, 0x77
    sp = m.r[13]
    m.call(SYMS["OneScreen_BattleMenu"] | 1, (geo << 4) | image)
    ram = m.mem[thumbsim.MAIN_RAM[0]]
    rows = b"".join(bytes(ram[a - thumbsim.MAIN_RAM[0]:a - thumbsim.MAIN_RAM[0] + ROW_BYTES]) for a in rows_for(geo))
    clean = m.r[13] == sp and (m.r[4], m.r[5], m.r[6], m.r[7]) == (0x44, 0x55, 0x66, 0x77)
    return calls, rows, clean


class S0_Layout(unittest.TestCase):
    def test_the_special_menus_are_geometries_five_to_nine_in_this_order(self):
        self.assertEqual(Lb.GEO_HEAD_COUNT, 5)
        self.assertEqual({Lb.GEO_HEAD_COUNT + i: n for i, n in enumerate(Lb.EXTRA_GEOS)}, MODES)
        self.assertEqual(Lb.GEO_COUNT, 10)


class S1_ActiveCursor(unittest.TestCase):
    def test_the_band_is_requested_for_this_record_and_this_choice(self):
        for geo, n in GEOS.items():
            for choice in range(n):
                with self.subTest(geo=geo, mode=MODES.get(geo, "commande"), choice=choice):
                    calls, rows, clean = menu(PATCHED, geo, choice, enabled=1)
                    self.assertEqual(calls, [(record_addr(geo), choice)])
                    self.assertEqual(rows, bytes([0x10 + geo]) * IMAGE_BYTES)
                    self.assertTrue(clean)


class S2_InactiveCursor(unittest.TestCase):
    def test_no_band_but_the_same_plain_image(self):
        for geo, n in GEOS.items():
            for choice in range(n):
                with self.subTest(geo=geo, choice=choice):
                    calls, rows, clean = menu(PATCHED, geo, choice, enabled=0)
                    self.assertEqual(calls, [])
                    self.assertEqual(rows, menu(PATCHED, geo, choice, enabled=1)[1])
                    self.assertTrue(clean)


class S3_Upstream(unittest.TestCase):
    def test_outside_battle_the_band_is_requested_as_upstream(self):
        for geo, n in GEOS.items():
            with self.subTest(geo=geo):
                self.assertEqual(menu(PATCHED, geo, n - 1, in_battle=False)[0], [(record_addr(geo), n - 1)])

    def test_the_original_payload_always_bands_and_draws_the_same_rows(self):
        for geo, n in GEOS.items():
            for enabled in (0, 1):
                with self.subTest(geo=geo, enabled=enabled):
                    calls, rows, clean = menu(PAYLOAD, geo, 0, enabled=enabled)
                    self.assertEqual(calls, [(record_addr(geo), 0)])
                    self.assertEqual(rows, menu(PATCHED, geo, 0, enabled=enabled)[1])
                    self.assertTrue(clean)


class S4_Wipe(unittest.TestCase):
    def test_the_last_image_fills_paper_and_never_bands(self):
        for geo, n in GEOS.items():
            for payload in (PAYLOAD, PATCHED):
                for enabled in (0, 1):
                    with self.subTest(geo=geo, patched=payload is PATCHED, enabled=enabled):
                        calls, rows, clean = menu(payload, geo, n, enabled=enabled)
                        self.assertEqual(calls, [])
                        self.assertEqual(set(rows), {0xFF})
                        self.assertTrue(clean)


if __name__ == "__main__":
    unittest.main()
