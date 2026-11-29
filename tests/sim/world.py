"""Monde synthetique pour le micro-simulateur : le Pokegear tel que x8 le lit, sans aucune donnee du jeu.

Les adresses de RAM ci-dessous sont ARBITRAIRES (choisies dans la RAM principale du simulateur) : x8 ne fige
aucune adresse dynamique, il suit la chaine depuis gSystem. Seules les constantes que x8 compare (gabarit du
telephone, valeur de vBlankIntr de la coque, tailles de tas, decalages) viennent de phone_swap.s.

Repris de tests/lab/world.py (MACRO-01) pour l'integration V2 (OPTION A) : les modules de laboratoire LAB-M01
(adresses, variables, chargement) sont retires ; x8 et le hook amont sont charges comme avant.
"""

from __future__ import annotations

import dataclasses
import pathlib

from . import thumbsim

ENGINE = pathlib.Path(__file__).resolve().parents[2]
HOOK_BIN = ENGINE / "third_party" / "1screenhgss" / "onescreen" / "payload" / "hook.bin"
X8_BIN = ENGINE / "osc" / "resident" / "pokegear_phone_swap" / "phone_swap.bin"

PAYLOAD_ADDR, X8_ADDR = 0x01FF8620, 0x01FFF870
FRAME, SETSWAP, RAMRANGE = 0x01FFA6C8, 0x01FF8818, 0x01FFA268
CFG_APP_CALLBACK, LR_STATE = 0x01FF862C, 0x01FF8718
X8_ENTRY, PS_VARS = 0x01FFF870, 0x01FFFA70

# constantes de x8 (phone_swap.s)
SHELL_VBLANK, T1 = 0x021E6615, (0x021EF869, 0x021EF8B1, 0x021EF961)
HEAP_SIG, SHELL_SIZE, DATA_SIZE, F_SIZE = 0x5544, 0xDC, 0x520, 0x8210
V_STATE, V_WRITES, V_RESTORES, V_UNKNOWN, V_CHAIN, V_LR_EVENTS, V_FRAMES = 0x08, 0x0C, 0x14, 0x18, 0x1C, 0x34, 0x2C
ST_IDLE, ST_PHONE, ST_DIALOGUE, ST_CHOICE = 0, 1, 2, 3

# adresses synthetiques
GS = 0x021D112C                 # &gSystem.vBlankIntr (valeur ecrite dans cfg_app_callback)
ARG, M, DATA, F = 0x02200020, 0x02201000, 0x02202020, 0x02204020
OTHER_TAB = (0x021EA001, 0x021EA041, 0x021EA081)    # gabarit d'un autre onglet (synthetique)
BIT15 = 0x8000


@dataclasses.dataclass
class State:
    shell: bool = False
    child: str | None = "t1"          # "t1", "other", None (transition)
    exec_state: int = 2
    proc: int = 0
    flag: int = 0
    route: int | None = None          # ce que le jeu/l'amont ecrit pendant OneScreen_Frame : 0/1 = bit 15
    lr: bool = False                  # accord L+R detecte par l'amont cette image (bascule du bit 15)
    shell_hdr: int = HEAP_SIG
    shell_arg: int = ARG
    child_ptr: int | None = None      # remplace l'adresse de m
    data_hdr: int = HEAP_SIG
    data_ptr: int = DATA
    f_ptr: int = F
    f_hdr: int = HEAP_SIG


def machine() -> thumbsim.Machine:
    sim = thumbsim.Machine()
    sim.load(PAYLOAD_ADDR, HOOK_BIN.read_bytes())
    sim.load(X8_ADDR, X8_BIN.read_bytes())
    sim.w32(CFG_APP_CALLBACK, GS)
    sim.hle[FRAME] = _frame
    sim.world = State()
    return sim


def _frame(sim):
    """OneScreen_Frame de l'amont, reduit a ses effets sur POWCNT1 et lr_state (HLE)."""
    s = sim.world
    if s.route is not None:
        sim.powcnt1 = (sim.powcnt1 | BIT15) if s.route else (sim.powcnt1 & ~BIT15)
        sim.powcnt_writes.append(thumbsim.Write(FRAME, sim.powcnt1))
    if s.lr:
        sim.powcnt1 ^= BIT15
        sim.powcnt_writes.append(thumbsim.Write(FRAME, sim.powcnt1))
    sim.w32(LR_STATE, 2 if s.lr else 0)


def _block(sim, addr, size, hdr):
    sim.write(addr - 0x20, 2, hdr)
    sim.w32(addr - 0x20 + 4, size)


def install(sim, s: State):
    sim.world = s
    sim.w32(GS, SHELL_VBLANK if s.shell else 0x02012345)
    sim.w32(GS + 4, s.shell_arg)
    sim.w32(GS + 0x2C, sim.steps & 0xFFFFFF)
    if thumbsim.MAIN_RAM[0] <= s.shell_arg < thumbsim.MAIN_RAM[0] + thumbsim.MAIN_RAM[1] - 0x100:
        if s.shell_arg >= 0x02000020 and not s.shell_arg & 3:
            _block(sim, s.shell_arg, SHELL_SIZE, s.shell_hdr)
            child = {"t1": M, "other": M, None: 0}[s.child] if s.child_ptr is None else s.child_ptr
            sim.w32(s.shell_arg + 0x70, child)
    template = T1 if s.child == "t1" else OTHER_TAB
    for i, word in enumerate(template):
        sim.w32(M + 4 * i, word)
    sim.w32(M + 0x10, s.exec_state)
    sim.w32(M + 0x14, s.proc)
    sim.w32(M + 0x1C, s.data_ptr)
    _block(sim, DATA, DATA_SIZE, s.data_hdr)
    sim.w32(DATA + 0x88, s.f_ptr)
    _block(sim, F, F_SIZE, s.f_hdr)
    sim.write(F + 0xD68, 1, s.flag)


def run(sim, states, entry) -> list[int]:
    """Une image par etat ; rend POWCNT1 apres chaque image."""
    trace = []
    for s in states:
        install(sim, s)
        sim.call(entry)
        trace.append(sim.powcnt1)
    return trace


def x8var(sim, off):
    return sim.r32(PS_VARS + off)


# --- scenarios ---------------------------------------------------------------------------------
def field(n=3, **kw):
    return [State(shell=False, **kw) for _ in range(n)]


def contacts(n=3, **kw):
    return [State(shell=True, child="t1", proc=0, **kw) for _ in range(n)]


def dialogue(n=3, **kw):
    return [State(shell=True, child="t1", proc=6, flag=1, **kw) for _ in range(n)]


def choice(n=3, **kw):
    return [State(shell=True, child="t1", proc=6, flag=0, **kw) for _ in range(n)]
