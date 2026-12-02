# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""AN04-FIX : correctif `battle-cursor-shown` de la charge utile du hook (`hgss_hook`) et variante SoulSilver
EXPERIMENTALE `curseur-combat`. Aucune ROM de jeu : la routine est EXECUTEE octet par octet sur le micro-simulateur
Thumb (tests/sim/thumbsim.py) dans la charge utile v36 livree ; l'adaptateur est exerce sur un conteneur synthetique.

Groupes : A routine (simulateur) et mutants ; B octets et gardes ; C application le temps d'une conversion ;
D relecture de la sortie ; E adaptateur SoulSilver ; F registre, contrat et regles ; G HeartGold intact.
"""

import dataclasses
import hashlib
import struct
import unittest
from unittest import mock

from osc import compat, vendor
from osc.adapters import hgss_hook as H, hgss_spec, hgss_ss_1screen as ss, hgss_ss_spec as ssspec
from osc.adapters.hgss_1screen import Hgss1ScreenAdapter, _load
from osc.errors import EngineFailure, Refusal, RegistryError
from osc.identify import describe
from osc.registry import EXPERIMENTAL, Registry
from tests.multi.test_soulsilver_adapter import TRANSFORM, fake_ss
from tests.sim import thumbsim

C = H.PATCH_SETS[H.BATTLE_CURSOR]
PAYLOAD, META = _load()[1].load_payload()
SYMS = {k: v if isinstance(v, int) else int(v, 16) for k, v in META["symbols"].items()}
LOAD = META["load_addr"] if isinstance(META["load_addr"], int) else int(META["load_addr"], 16)
PATCHED = H.patched_payload(PAYLOAD, C)
BI = 0x02100000                                   # BattleInput synthetique, en RAM principale
SS_ID = "IPGF-ba78f6ff"
SS_OUT = "13faa035c9810b640b3cdce1b29d45b1d7eca6919c028d2f01a8bb319c036c5e"
VARIANT_OUT = "7f9a6ef47ca53fcf319c4ef6bfe67762bc4224f7c7135dcf1de70325f75c7206"


def run(payload, battle_input, enabled=None, args=(0x02101000, 2)):
    m = thumbsim.Machine()
    m.load(C.load_addr, payload)
    calls = []

    def hle_bi(mm):
        for k in (1, 2, 3):
            mm.r[k] = 0xDEAD0000 + k              # le vrai code detruit r1-r3
        mm.r[0] = battle_input
    m.hle[SYMS["OneScreen_BattleInput"]] = hle_bi
    m.hle[SYMS["OneScreen_BandRect"]] = lambda mm: calls.append((mm.r[0], mm.r[1]))
    if battle_input and enabled is not None:
        m.write(battle_input + 0x6DC, 1, enabled)
    m.r[4], m.r[5], m.r[6], m.r[7] = 0x44, 0x55, 0x66, 0x77
    sp0 = m.r[13]
    m.call(C.routine_addr | 1, *args)
    clean = m.r[13] == sp0 and (m.r[4], m.r[5], m.r[6], m.r[7]) == (0x44, 0x55, 0x66, 0x77)
    return calls, clean, m


def behaves(payload) -> bool:
    try:
        a, ca, _ = run(payload, 0)
        b, cb, _ = run(payload, BI, enabled=1)
        c, cc, _ = run(payload, BI, enabled=0)
        m = thumbsim.Machine()
        m.load(C.load_addr, payload)
        m.hle[SYMS["OneScreen_BattleInput"]] = lambda mm: mm.r.__setitem__(0, BI)
        seen = []
        m.hle[SYMS["OneScreen_BandRect"]] = lambda mm: seen.append(1)
        m.write(BI + 0x6DD, 1, 1)                    # octet voisin actif ; enabled reste 0
        m.call(C.routine_addr | 1, 0x02101000, 0)
    except (thumbsim.Fault, thumbsim.Unsupported):
        return False
    return a == [(0x02101000, 2)] and b == [(0x02101000, 2)] and c == [] and seen == [] and ca and cb and cc


def fake_nds(payload: bytes, arm9_off=0x4000) -> bytes:
    """Conteneur minimal : en-tete (decalage et taille de l'ARM9), puis un ARM9 qui porte la charge utile."""
    arm9 = b"\x11" * 0x800 + payload + b"\x22" * 0x40
    head = bytearray(arm9_off)
    struct.pack_into("<I", head, 0x20, arm9_off)
    struct.pack_into("<I", head, 0x2C, len(arm9))
    return bytes(head) + arm9


# A. Routine ----------------------------------------------------------------------------------------------------
class A_Routine(unittest.TestCase):
    def test_outside_battle_the_band_is_drawn_as_upstream(self):
        calls, clean, _ = run(PATCHED, 0)
        self.assertEqual((calls, clean), ([(0x02101000, 2)], True))

    def test_active_cursor_draws_the_band_for_every_choice(self):
        for choice in range(4):
            calls, clean, _ = run(PATCHED, BI, enabled=1, args=(0x02101000, choice))
            self.assertEqual((calls, clean), ([(0x02101000, choice)], True))

    def test_inactive_cursor_draws_no_band(self):
        calls, clean, _ = run(PATCHED, BI, enabled=0)
        self.assertEqual((calls, clean), ([], True))

    def test_the_enabled_byte_is_read_at_0x6dc(self):
        _calls, _clean, m = run(PATCHED, BI, enabled=1)
        self.assertIn(BI + 0x6DC, m.reads)

    def test_mutants_are_killed(self):
        r = C.routine_addr - C.load_addr
        self.assertTrue(behaves(PATCHED))

        def put(off, half=None, word=None):
            b = bytearray(PATCHED)
            if word is None:
                struct.pack_into("<H", b, r + off, half)
            else:
                struct.pack_into("<I", b, r + off, word)
            return bytes(b)
        mutants = {"beq1->bne": put(0x08, 0xD103), "beq2->bne": put(0x10, 0xD103), "beq1->nop": put(0x08, 0x46C0),
                   "beq2->nop": put(0x10, 0x46C0), "offset 0x6DD": put(0x20, word=0x6DD),
                   "add sp lost": put(0x1A, 0x46C0), "pop r0 r1 lost": put(0x12, 0x46C0)}
        self.assertEqual([n for n, p in mutants.items() if behaves(p)], [])


# B. Octets et gardes -------------------------------------------------------------------------------------------
class B_Bytes(unittest.TestCase):
    def test_the_set_matches_the_shipped_payload(self):
        self.assertEqual(hashlib.sha256(PAYLOAD).hexdigest(), C.payload_sha256)
        self.assertEqual(META["payload_version"], C.payload_version)
        self.assertEqual(LOAD, C.load_addr)
        self.assertEqual(SYMS["OneScreen_Labels"], C.labels_addr)
        self.assertEqual(SYMS["OneScreen_BandRect"], C.site_target)
        self.assertTrue(SYMS["OneScreen_BattleMenu"] < C.site < SYMS["OneScreen_GeoRecord"])

    def test_the_site_is_the_only_call_to_bandrect_and_now_targets_the_routine(self):
        sites = [a for a in range(C.load_addr, C.load_addr + len(PAYLOAD) - 4, 2)
                 if H.bl_target(PAYLOAD, a, C.load_addr) == C.site_target]
        self.assertEqual(sites, [C.site])
        self.assertEqual(H.bl_target(PATCHED, C.site, C.load_addr), C.routine_addr)

    def test_forty_bytes_at_most_and_only_there(self):
        diff = [i for i in range(len(PAYLOAD)) if PAYLOAD[i] != PATCHED[i]]
        allowed = set(range(C.site - C.load_addr, C.site - C.load_addr + 4)) | \
            set(range(C.routine_addr - C.load_addr, C.routine_addr - C.load_addr + len(C.routine)))
        self.assertEqual(len(PATCHED), len(PAYLOAD))
        self.assertTrue(set(diff) <= allowed and len(diff) <= 40)

    def test_the_routine_sits_at_the_end_of_the_label_space(self):
        self.assertEqual(C.routine_addr % 4, 0)
        self.assertEqual(C.routine_addr + len(C.routine), C.load_addr + len(PAYLOAD))
        self.assertGreater(C.routine_addr, C.labels_addr)

    def test_refusals(self):
        with self.assertRaises(H.HookPatchError) as ctx:
            H.patched_payload(PAYLOAD[:-1] + b"\x01", C)
        self.assertEqual(ctx.exception.code, H.HASH_MISMATCH)
        with self.assertRaises(H.HookPatchError):
            H.patched_payload(PATCHED, C)                     # deja applique
        bad = bytearray(PAYLOAD)
        bad[C.routine_addr - C.load_addr] = 1
        with self.assertRaises(H.HookPatchError) as ctx:
            H._apply(bad, C)
        self.assertEqual(ctx.exception.code, H.CONTENT_MISMATCH)

    def test_the_label_guard(self):
        H.check_label_room(20260, C)                          # etiquettes SoulSilver observees
        H.check_label_room(C.routine_addr - C.labels_addr, C)
        with self.assertRaises(H.HookPatchError) as ctx:
            H.check_label_room(C.routine_addr - C.labels_addr + 1, C)
        self.assertEqual(ctx.exception.code, H.LABELS_OVERLAP)

    def test_the_vendor_copy_is_untouched(self):
        vendor.verify()
        self.assertEqual(hashlib.sha256(_load()[1].load_payload()[0]).hexdigest(), C.payload_sha256)


# C. Application le temps d'une conversion ------------------------------------------------------------------------
class FakeRom:
    def __init__(self):
        self.inject = type("I", (), {})()
        self.filled = []
        self.load_payload = lambda: (PAYLOAD, dict(META))
        self.inject.fill_labels = lambda p, a, l, blob: (self.filled.append(len(blob)), p)[1]


class C_Applied(unittest.TestCase):
    def test_inside_patched_outside_restored(self):
        rom = FakeRom()
        lp, fl = rom.load_payload, rom.inject.fill_labels
        with H.applied(rom, C):
            self.assertEqual(rom.load_payload()[0], PATCHED)
            rom.inject.fill_labels(PATCHED, C.labels_addr, C.load_addr, b"x" * 100)
        self.assertIs(rom.load_payload, lp)
        self.assertIs(rom.inject.fill_labels, fl)
        self.assertEqual(rom.filled, [100])

    def test_restored_even_after_an_error_and_labels_never_overlap(self):
        rom = FakeRom()
        lp = rom.load_payload
        with self.assertRaises(H.HookPatchError):
            with H.applied(rom, C):
                rom.inject.fill_labels(PATCHED, C.labels_addr, C.load_addr, b"x" * (C.routine_addr - C.labels_addr + 1))
        self.assertIs(rom.load_payload, lp)
        self.assertEqual(rom.filled, [])
        rom3 = FakeRom()
        lp3, fl3 = rom3.load_payload, rom3.inject.fill_labels
        with self.assertRaises(RuntimeError), H.applied(rom3, C):
            raise RuntimeError("echec quelconque pendant la conversion")
        self.assertIs(rom3.load_payload, lp3)
        self.assertIs(rom3.inject.fill_labels, fl3)

    def test_a_foreign_label_area_or_version_is_refused(self):
        rom = FakeRom()
        with H.applied(rom, C), self.assertRaises(H.HookPatchError):
            rom.inject.fill_labels(PATCHED, C.labels_addr + 4, C.load_addr, b"")
        rom2 = FakeRom()
        rom2.load_payload = lambda: (PAYLOAD, {**META, "payload_version": 35})
        with H.applied(rom2, C), self.assertRaises(H.HookPatchError):
            rom2.load_payload()


# D. Relecture de la sortie ------------------------------------------------------------------------------------
class D_Verify(unittest.TestCase):
    def test_a_patched_output_passes(self):
        H.verify(fake_nds(PATCHED), C)

    def test_an_unpatched_or_half_patched_output_is_refused(self):
        for data in (fake_nds(PAYLOAD), b"\x00" * 16):
            with self.subTest(n=len(data)), self.assertRaises(H.HookPatchError):
                H.verify(data, C)
        half = bytearray(PATCHED)
        half[C.site - C.load_addr:C.site - C.load_addr + 4] = H.thumb_bl(C.site, C.site_target)
        with self.assertRaises(H.HookPatchError):
            H.verify(fake_nds(bytes(half)), C)


# E. Adaptateur SoulSilver -------------------------------------------------------------------------------------
def fake_upstream_with_payload(self, rom, labels, themes, data, log, transform):
    """Amont simule : injecte la charge utile que `rom.load_payload()` rend A CET INSTANT (corrigee ou non)."""
    log("  ROM      : simulation de test")
    return fake_nds(rom.load_payload()[0]) + bytes(data)


def fake_upstream_without_payload(self, rom, labels, themes, data, log, transform):
    return hashlib.sha256(bytes(data)).digest() + bytes(data)


class E_Adapter(unittest.TestCase):
    V = {**TRANSFORM, "hook_patch_set": H.BATTLE_CURSOR}

    def test_preflight_accepts_the_patch_and_refuses_an_unknown_one(self):
        a = ss.HgssSs1ScreenAdapter()
        self.assertEqual(a.preflight(self.V)["hook_patch_set"], H.BATTLE_CURSOR)
        with self.assertRaises(Refusal) as ctx:
            a.preflight({**TRANSFORM, "hook_patch_set": "x"})
        self.assertEqual((ctx.exception.code, ctx.exception.details.get("field")),
                         ("PROFILE_OPTION_INVALID", "hook_patch_set"))

    def test_convert_applies_verifies_and_restores_the_upstream(self):
        rom = _load()[1]
        before = rom.load_payload
        with mock.patch.object(Hgss1ScreenAdapter, "_patch", fake_upstream_with_payload):
            out = ss.HgssSs1ScreenAdapter().convert(fake_ss(), self.V)
        self.assertIs(rom.load_payload, before)
        H.verify(out.data, C)
        self.assertEqual([s.stage for s in out.stages], ["upstream_patch"])

    def test_an_output_without_the_patch_is_refused(self):
        with mock.patch.object(Hgss1ScreenAdapter, "_patch", fake_upstream_without_payload), \
                self.assertRaises(Refusal) as ctx:
            ss.HgssSs1ScreenAdapter().convert(fake_ss(), self.V)
        self.assertEqual(ctx.exception.code, H.NOT_APPLIED)

    def test_without_the_key_nothing_changes(self):
        with mock.patch.object(Hgss1ScreenAdapter, "_patch", fake_upstream_with_payload), \
                mock.patch.object(H, "applied", side_effect=AssertionError("correctif applique sans la cle")):
            out = ss.HgssSs1ScreenAdapter().convert(fake_ss(), TRANSFORM)
        self.assertIn(PAYLOAD, out.data)
        self.assertNotIn(C.routine, out.data)

    def test_an_unknown_value_never_reaches_the_upstream(self):
        # la conversion commune n'est meme pas appelee : la valeur inconnue est refusee avant
        with mock.patch.object(Hgss1ScreenAdapter, "convert", side_effect=AssertionError("amont atteint")), \
                self.assertRaises(EngineFailure) as ctx:
            ss.HgssSs1ScreenAdapter().convert(fake_ss(), {**TRANSFORM, "hook_patch_set": "x"})
        self.assertEqual(ctx.exception.code, "ADAPTER_FAILED")
        self.assertIn("charge utile inconnu", ctx.exception.message)


# F. Registre, contrat et regles -------------------------------------------------------------------------------
class F_Registry(unittest.TestCase):
    def setUp(self):
        self.reg = Registry.load()
        self.base = next(p for p in self.reg.profiles if p.id == SS_ID)
        self.variant = next(v for v in self.reg.variants if v.profile == SS_ID and v.id == "curseur-combat")
        self.identity = dataclasses.replace(describe(fake_ss()), sha256=self.base.sha256, sha1=self.base.sha1,
                                            size=self.base.size, game_code=self.base.game_code)

    def test_the_variant_is_experimental_pinned_and_changes_only_the_hook(self):
        v = self.variant
        self.assertEqual((v.id, v.status, v.input_sha256), ("curseur-combat", EXPERIMENTAL, self.base.sha256))
        self.assertEqual(v.transform, {"hook_patch_set": H.BATTLE_CURSOR})
        self.assertEqual((v.output_size, v.output_sha256), (127410376, VARIANT_OUT))

    def test_the_soulsilver_profile_and_its_default_output_are_unchanged(self):
        self.assertEqual(self.base.output_sha256, SS_OUT)
        self.assertNotIn("hook_patch_set", self.base.transform)
        self.assertIsNone(self.base.default_variant)

    def test_selection_needs_the_experimental_request_and_the_name(self):
        self.assertEqual(self.reg.decide(self.identity, False, "curseur-combat").code, "EXPERIMENTAL_NOT_ALLOWED")
        chosen = self.reg.decide(self.identity, True, "curseur-combat").profile
        self.assertEqual((chosen.transform["hook_patch_set"], chosen.output_sha256), (H.BATTLE_CURSOR, VARIANT_OUT))
        plain = self.reg.decide(self.identity, True).profile
        self.assertEqual(plain.output_sha256, SS_OUT)
        self.assertNotIn("hook_patch_set", plain.transform)

    def test_the_contract_is_clean(self):
        self.assertEqual(compat.validate(compat.from_registry(self.reg, SS_ID)), [])

    def test_the_rules_admit_this_variant_alone(self):
        def contract(*outputs):
            return dataclasses.make_dataclass("C", [("outputs", tuple)])(tuple(outputs))

        def out(transform, status=EXPERIMENTAL):
            return compat.Output("v", "variante", status, tuple(sorted(transform.items())), None, "0" * 64, 0)
        self.assertEqual(ssspec.rules(contract(out({"hook_patch_set": H.BATTLE_CURSOR}))), [])
        for bad in ({"ui_layer": "crossover-x7"}, {"hook_patch_set": H.BATTLE_CURSOR, "ui_layer": "x"},
                    {"code_patch_set": "battle-grid-2x2"}):
            with self.subTest(bad=bad):
                self.assertTrue(ssspec.rules(contract(out(bad))))
        self.assertTrue(ssspec.rules(contract(out({"hook_patch_set": H.BATTLE_CURSOR}, "PARTIALLY_SUPPORTED"))))

    def test_the_spec_lists_this_test_module(self):
        self.assertIn("tests.multi.test_ss_battle_cursor", ssspec.SPEC.mandatory_tests)


# G. HeartGold intact -------------------------------------------------------------------------------------------
class G_HeartGold(unittest.TestCase):
    def test_heartgold_cannot_use_the_hook_patch(self):
        self.assertNotIn("hook_patch_set", hgss_spec.SPEC.variant_keys)
        reg = Registry.load()
        hg = next(v for v in reg.variants if v.id == "crossover-x1")
        bad = dataclasses.replace(hg, id="essai-hook", transform={"hook_patch_set": H.BATTLE_CURSOR},
                                  output_sha256="5" * 64)
        with self.assertRaises(RegistryError):
            Registry(reg.profiles, reg.families, (*reg.variants, bad))

    def test_heartgold_variants_and_default_are_unchanged(self):
        reg = Registry.load()
        hg = [v.id for v in reg.variants if v.profile == "IPKF-f0901656"]
        self.assertEqual(hg, [f"crossover-x{i}" for i in range(1, 10)])
        self.assertEqual(reg.profiles[0].default_variant, "crossover-x7")


if __name__ == "__main__":
    unittest.main()
