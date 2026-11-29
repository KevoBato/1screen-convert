"""Comportement du bloc resident x8, execute instruction par instruction (micro-simulateur Thumb).

Les octets executes sont les VRAIS : `phone_swap.bin` (x8) et `hook.bin` (SetSwap et MainRamRange amont).
Seul `OneScreen_Frame` est remplace par son effet sur POWCNT1.
PASS = la routine se comporte comme specifie sur une memoire synthetique ; ce n'est PAS un essai en jeu.

Repris de tests/lab/test_lab_resident_sim.py (MACRO-01) pour l'integration V2 (OPTION A) : les classes
Simulator, X8Policy, X8Guards et X8ExitDuringCall sont inchangees ; LabMonitor, LabGuard et leur generateur de
scenarios (modules LAB-M01) sont retires.
"""

import unittest

from . import thumbsim, world as w
from .world import State


def bit15(value):
    return bool(value & w.BIT15)


def x8_writes(sim):
    """Ecritures de POWCNT1 qui ne viennent pas de l'amont simule (donc de SetSwap appele par un bloc)."""
    return [x for x in sim.powcnt_writes if x.pc != w.FRAME]


class Simulator(unittest.TestCase):
    """Le simulateur lui-meme, recoupe par la routine amont MainRamRange (semantique lue dans hook.s)."""

    def test_main_ram_range_matches_the_upstream_source(self):
        sim = w.machine()
        cases = [((0x02000000, 0), 1), ((0x023FFFFC, 0), 1), ((0x023FFFFC, 4), 0), ((0x01FFFFFC, 0), 0),
                 ((0x02000002, 0), 0), ((0x02400000, 0), 0), ((0x02100000, 0x2FFFFC), 1),
                 ((0x02100000, 0x300000), 0), ((0x02000000, 0xFFFFFFFC), 0)]
        for (ptr, last), expected in cases:
            with self.subTest(ptr=hex(ptr), last=hex(last)):
                self.assertEqual(sim.call(w.RAMRANGE, ptr, last), expected)

    def test_set_swap_matches_the_upstream_source(self):
        sim = w.machine()
        sim.powcnt1 = 0x820F
        sim.call(w.SETSWAP, 1)
        self.assertEqual(sim.powcnt1, 0x020F)
        sim.call(w.SETSWAP, 0)
        self.assertEqual(sim.powcnt1, 0x820F)

    def test_flags_are_exact_at_the_boundaries(self):
        sim = w.machine()
        cases = [("sub", 0, 1, dict(c=False, z=False, n=True, v=False)),
                 ("sub", 1, 1, dict(c=True, z=True, n=False, v=False)),
                 ("sub", 0x80000000, 1, dict(c=True, z=False, n=False, v=True)),
                 ("add", 0xFFFFFFFF, 1, dict(c=True, z=True, n=False, v=False)),
                 ("add", 0xFFFFFFFE, 1, dict(c=False, z=False, n=True, v=False)),
                 ("add", 0x7FFFFFFF, 1, dict(c=False, z=False, n=True, v=True))]
        for op, a, b, flags in cases:
            with self.subTest(op=op, a=hex(a), b=b):
                (sim._sub if op == "sub" else sim._add)(a, b)
                self.assertEqual(dict(c=sim.c, z=sim.z, n=sim.n, v=sim.v), flags)

    def test_an_unmapped_read_faults(self):
        sim = w.machine()
        with self.assertRaises(thumbsim.Fault):
            sim.read(0x04100000, 4)

    def test_an_unknown_instruction_is_refused(self):
        sim = w.machine()
        sim.load(0x02100000, bytes.fromhex("00de"))      # udf : hors du sous-ensemble
        with self.assertRaises(thumbsim.Unsupported):
            sim.call(0x02100001)


class X8Policy(unittest.TestCase):
    """x8 tel que livre : politique D1 a D5 (phone_swap.s), sur ses vrais octets."""

    def setUp(self):
        self.sim = w.machine()

    def run_states(self, states):
        return w.run(self.sim, states, w.X8_ENTRY)

    def test_outside_the_pokegear_nothing_is_written(self):
        self.run_states(w.field(20))
        self.assertEqual(x8_writes(self.sim), [])
        self.assertEqual(w.x8var(self.sim, w.V_STATE), w.ST_IDLE)

    def test_the_contact_list_writes_nothing(self):
        self.run_states(w.field(2) + w.contacts(10))
        self.assertEqual(x8_writes(self.sim), [])
        self.assertEqual(w.x8var(self.sim, w.V_STATE), w.ST_PHONE)

    def test_d1_entering_a_call_shows_the_dialogue_once(self):
        trace = self.run_states(w.contacts(3) + w.dialogue(10))
        self.assertEqual(len(x8_writes(self.sim)), 1)
        self.assertFalse(bit15(trace[-1]))
        self.assertEqual(w.x8var(self.sim, w.V_STATE), w.ST_DIALOGUE)

    def test_d1_holds_whatever_the_display_was_before(self):
        for before in (0x820F, 0x020F):
            sim = w.machine()
            sim.powcnt1 = before
            trace = w.run(sim, w.contacts(2) + w.dialogue(2), w.X8_ENTRY)
            self.assertFalse(bit15(trace[-1]), hex(before))

    def test_d2_d3_each_transition_writes_once(self):
        trace = self.run_states(w.contacts(2) + w.dialogue(3) + w.choice(4) + w.dialogue(3))
        writes = x8_writes(self.sim)
        self.assertEqual([bit15(x.value) for x in writes], [False, True, False])
        self.assertFalse(bit15(trace[-1]))

    def test_d4_the_end_of_a_call_restores_the_pokegear_view(self):
        trace = self.run_states(w.contacts(2) + w.dialogue(3) + w.contacts(4))
        self.assertTrue(bit15(trace[-1]))
        self.assertEqual(w.x8var(self.sim, w.V_RESTORES), 1)
        self.assertEqual(w.x8var(self.sim, w.V_STATE), w.ST_PHONE)

    def test_d2_a_manual_swap_during_the_dialogue_is_respected(self):
        trace = self.run_states(w.contacts(2) + w.dialogue(2) + [State(shell=True, proc=6, flag=1, lr=True)]
                                + w.dialogue(5))
        self.assertTrue(bit15(trace[-1]))                 # la vue choisie par le joueur reste
        self.assertEqual(len(x8_writes(self.sim)), 1)     # seulement l'entree dans l'appel
        self.assertEqual(w.x8var(self.sim, w.V_LR_EVENTS), 1)

    def test_d5_the_manual_swap_is_only_logged(self):
        self.run_states(w.contacts(2) + [State(shell=True, proc=0, lr=True)] + w.contacts(3))
        self.assertEqual(x8_writes(self.sim), [])
        self.assertEqual(w.x8var(self.sim, w.V_LR_EVENTS), 1)

    def test_another_tab_is_not_the_phone(self):
        self.run_states([State(shell=True, child="other", proc=6, flag=1) for _ in range(5)])
        self.assertEqual(x8_writes(self.sim), [])
        self.assertEqual(w.x8var(self.sim, w.V_STATE), w.ST_PHONE)

    def test_a_call_that_starts_from_another_tab_is_shown(self):
        # Chantier E : l'onglet actif n'est pas le telephone, puis T1 apparait directement en appel.
        trace = self.run_states([State(shell=True, child="other", proc=0) for _ in range(3)]
                                + [State(shell=True, child=None)] + w.dialogue(4))
        self.assertEqual(len(x8_writes(self.sim)), 1)
        self.assertFalse(bit15(trace[-1]))

    def test_an_interrupted_chain_resumes_without_a_second_write(self):
        # Chantier E : une interruption (maillon invalide) au milieu du dialogue, puis reprise.
        self.run_states(w.contacts(2) + w.dialogue(2) + [State(shell=True, child=None)] * 3
                        + [State(shell=True, proc=6, flag=1, f_hdr=0)] * 2 + w.dialogue(3))
        self.assertEqual(len(x8_writes(self.sim)), 1)
        self.assertEqual(w.x8var(self.sim, w.V_STATE), w.ST_DIALOGUE)

    def test_a_template_copy_that_is_not_running_is_idle(self):
        self.run_states([State(shell=True, proc=6, flag=1, exec_state=1) for _ in range(5)])
        self.assertEqual(x8_writes(self.sim), [])


class X8Guards(unittest.TestCase):
    """Chaque maillon invalide : aucune ecriture, etat conserve, aucune lecture hors zone (sinon Fault)."""

    CORRUPT = {
        "en-tete de la coque": dict(shell_hdr=0x1234),
        "coque hors RAM": dict(shell_arg=0x01FF0000),
        "coque non alignee": dict(shell_arg=0x02200022),
        "onglet nul (transition)": dict(child=None),
        "onglet vers les E/S": dict(child_ptr=0x04100000),
        "onglet non aligne": dict(child_ptr=0x02201002),
        "onglet en fin de RAM": dict(child_ptr=0x023FFFF0),
        "donnees vers les E/S": dict(data_ptr=0x04100000),
        "en-tete des donnees": dict(data_hdr=0x0000),
        "f vers les E/S": dict(f_ptr=0x04000000),
        "f en fin de RAM": dict(f_ptr=0x023FF000),
        "en-tete de f": dict(f_hdr=0x5545),
    }

    def test_every_broken_link_writes_nothing_and_keeps_the_state(self):
        for start, expected in ((w.contacts(2), w.ST_PHONE), (w.contacts(2) + w.dialogue(2), w.ST_DIALOGUE)):
            for name, change in self.CORRUPT.items():
                with self.subTest(depart=expected, maillon=name):
                    sim = w.machine()
                    w.run(sim, start, w.X8_ENTRY)
                    before = len(x8_writes(sim))
                    w.run(sim, [State(shell=True, proc=6, flag=0, **change) for _ in range(4)], w.X8_ENTRY)
                    self.assertEqual(len(x8_writes(sim)), before)
                    self.assertEqual(w.x8var(sim, w.V_STATE), expected)
                    self.assertGreaterEqual(w.x8var(sim, w.V_UNKNOWN), 4)

    def test_a_broken_link_never_reads_io(self):
        for name, change in self.CORRUPT.items():
            with self.subTest(maillon=name):
                sim = w.machine()
                w.run(sim, w.contacts(1) + [State(shell=True, proc=6, flag=1, **change)], w.X8_ENTRY)
                io = [a for a in sim.reads if a >= 0x04000000 and a != thumbsim.POWCNT1]
                self.assertEqual(io, [])


class X8ExitDuringCall(unittest.TestCase):
    """Constat sur x8 livre : s'il perd la coque pendant un appel, il restaure APRES le changement d'application."""

    def test_x8_restores_after_the_shell_is_gone(self):
        sim = w.machine()
        states = w.contacts(2) + w.dialogue(3) + [State(shell=True, child=None, proc=6, flag=1)] \
            + [State(shell=False, route=0)] + w.field(3)
        trace = w.run(sim, states, w.X8_ENTRY)
        self.assertEqual(w.x8var(sim, w.V_RESTORES), 1)
        self.assertEqual(w.x8var(sim, w.V_STATE), w.ST_IDLE)
        self.assertTrue(bit15(trace[-1]))                 # la valeur voulue par la nouvelle application (0) est ecrasee


if __name__ == "__main__":
    unittest.main()
