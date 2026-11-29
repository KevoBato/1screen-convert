@ PhoneSwap - POC EXPERIMENTAL PRIVE (POKEGEAR_AUTO_SWAP_POC). Ne fait partie d'aucune variante officielle.
@
@ Bascule automatique de l'affichage pendant les appels du telephone du Pokegear (HeartGold FR, sortie x7).
@ Charge en ITCM juste apres la charge utile officielle v36 (0x01FFF870), sans en modifier un octet.
@ La boucle principale appelle PhoneSwap_FrameEntry au lieu de OneScreen_Frame : l'enveloppe appelle
@ OneScreen_Frame intact, puis PhoneSwap_Frame.
@
@ Lecture (H2 puis H3), chaque maillon valide AVANT d'etre lu, aucune adresse dynamique figee :
@   vb   = gSystem.vBlankIntr  (adresse lue dans cfg_app_callback, rempli par le patcheur)  == 0x021E6615 (coque)
@   arg  = gSystem.vBlankIntrArg                     : RAM principale, en-tete de tas 'DU', taille 0xDC
@   m    = [arg+0x70]                                : non nul, RAM principale (0 pendant les transitions)
@   T1   = copie du gabarit [m+0..8] == init/exec/exit du telephone (adresses statiques de l'overlay 101)
@   [m+0x10] == 2 (en cours) et [m+0x14] == 6 (appel) : H1
@   data = [m+0x1C]                                  : RAM principale, en-tete 'DU', taille 0x520
@   f    = [data+0x88]                               : RAM principale jusqu'a +0xD68, en-tete 'DU', taille 0x8210
@   H3   = octet [f+0xD68] == 1
@ Tout echec avant l'identification de T1 ou dans data/f : UNKNOWN, aucune ecriture, etat conserve.
@ Seules les adresses de la RAM principale sont lues (OneScreen_MainRamRange du hook officiel).
@
@ Politique L+R D1 a D5 (validee par l'utilisateur) : la routine n'agit QUE sur les transitions d'etat.
@   D1 entree dans CALL_DIALOGUE        -> dialogue visible (SetSwap(1)), quel que soit l'affichage anterieur
@   D2 CALL_DIALOGUE -> CALL_CHOICE      -> choix visible (SetSwap(0)) ; un L+R entre-temps est respecte
@   D3 CALL_CHOICE -> CALL_DIALOGUE      -> dialogue visible (SetSwap(1)) ; un L+R entre-temps est respecte
@   D4 sortie d'appel (CALL_ENDING)      -> RESTORE : affichage habituel du Pokegear (SetSwap(0), bit 15 pose)
@   D5 l'evenement L+R est celui du hook (lr_state entre dans LR_CHORD) ; il est seulement journalise.
@      Aucune variation de POWCNT1 n'est interpretee comme une action du joueur.
@
@ Convention : Thumb (ARM946E-S, ARMv5TE), AAPCS ; r4-r7 sauvegardes ; aucune valeur de retour.

    .cpu    arm946e-s
    .syntax unified
    .thumb
    .section .text
    .align  2

    .include "symboles_officiels.inc"

POWCNT1      = 0x04000304
SHELL_VBLANK = 0x021E6615
T1_INIT      = 0x021EF869
T1_EXEC      = 0x021EF8B1
T1_EXIT      = 0x021EF961
HEAP_SIG     = 0x5544
SHELL_SIZE   = 0xDC
DATA_SIZE    = 0x520
F_SIZE       = 0x8210
OFF_CHILD    = 0x70
OFF_F        = 0x88
OFF_FLAG     = 0xD68
GS_FRAME     = 0x2C             @ compteur d'images de gSystem (diagnostic seulement)
LR_CHORD     = 2

ST_IDLE      = 0
ST_PHONE     = 1
ST_DIALOGUE  = 2
ST_CHOICE    = 3

ACT_SHOW_DIALOGUE = 1
ACT_SHOW_CHOICE   = 2
ACT_RESTORE       = 3
ACT_LR            = 4
ACT_STATE         = 5

CH_OK_CALL    = 0
CH_NO_SHELL   = 1
CH_SHELL_BAD  = 2
CH_CHILD_NULL = 3
CH_CHILD_BAD  = 4
CH_NOT_T1     = 5
CH_T1_IDLE    = 6
CH_DATA_BAD   = 7
CH_F_BAD      = 8

V_MAGIC     = 0x00
V_VERSION   = 0x04
V_STATE     = 0x08
V_WRITES    = 0x0C
V_LAST      = 0x10
V_RESTORES  = 0x14
V_UNKNOWN   = 0x18
V_CHAIN     = 0x1C
V_FLAG      = 0x20
V_PROC      = 0x24
V_POW       = 0x28
V_FRAMES    = 0x2C
V_LR_PREV   = 0x30
V_LR_EVENTS = 0x34
V_LOG_IDX   = 0x38
V_LOG       = 0x40
LOG_N       = 32

@ ---------------------------------------------------------------------------
@ void PhoneSwap_FrameEntry(void) : cible du BL de la boucle principale (0x02000DB0).
@ ---------------------------------------------------------------------------
    .global PhoneSwap_FrameEntry
    .thumb_func
PhoneSwap_FrameEntry:
    push    {lr}
    bl      OneScreen_Frame         @ le travail officiel, inchange
    bl      PhoneSwap_Frame
    pop     {pc}

@ ---------------------------------------------------------------------------
@ void PhoneSwap_Frame(void)
@ ---------------------------------------------------------------------------
    .global PhoneSwap_Frame
    .thumb_func
PhoneSwap_Frame:
    push    {r4, r5, r6, r7, lr}
    ldr     r7, =ps_vars
    ldr     r0, [r7, #V_FRAMES]
    adds    r0, #1
    str     r0, [r7, #V_FRAMES]

    @ D5 : l'evenement L+R du hook (entree dans LR_CHORD), journalise seulement.
    ldr     r0, =lr_state
    ldr     r0, [r0]
    ldr     r1, [r7, #V_LR_PREV]
    str     r0, [r7, #V_LR_PREV]
    cmp     r0, #LR_CHORD
    bne     10f
    cmp     r1, #LR_CHORD
    beq     10f
    ldr     r1, [r7, #V_LR_EVENTS]
    adds    r1, #1
    str     r1, [r7, #V_LR_EVENTS]
    movs    r0, #ACT_LR
    ldr     r1, [r7, #V_STATE]
    bl      ps_log

    @ 1. La coque du Pokegear est-elle l'application courante ?
10: ldr     r0, =cfg_app_callback
    ldr     r0, [r0]                @ &gSystem.vBlankIntr
    ldr     r1, [r0]
    ldr     r2, =SHELL_VBLANK
    cmp     r1, r2
    beq     11f
    movs    r0, #CH_NO_SHELL
    movs    r4, #ST_IDLE
    b       .Lleave
11: ldr     r4, [r0, #4]            @ gSystem.vBlankIntrArg : donnees de la coque
    movs    r0, r4
    movs    r1, #OFF_CHILD
    bl      OneScreen_MainRamRange
    cmp     r0, #0
    beq     .Lshell_bad
    movs    r0, r4
    movs    r1, #SHELL_SIZE
    bl      ps_heap_ok
    cmp     r0, #0
    beq     .Lshell_bad
    ldr     r5, [r4, #OFF_CHILD]    @ m : gestionnaire de l'onglet actif
    cmp     r5, #0
    beq     .Lchild_null
    movs    r0, r5
    movs    r1, #0x1C
    bl      OneScreen_MainRamRange
    cmp     r0, #0
    beq     .Lchild_bad

    @ 2. Identite du telephone T1 : copie du gabarit (init, exec, exit).
    ldr     r0, [r5, #0]
    ldr     r1, =T1_INIT
    cmp     r0, r1
    bne     .Lnot_t1
    ldr     r0, [r5, #4]
    ldr     r1, =T1_EXEC
    cmp     r0, r1
    bne     .Lnot_t1
    ldr     r0, [r5, #8]
    ldr     r1, =T1_EXIT
    cmp     r0, r1
    bne     .Lnot_t1
    ldr     r6, [r5, #0x14]         @ proc_state
    str     r6, [r7, #V_PROC]
    ldr     r0, [r5, #0x10]         @ exec_state
    cmp     r0, #2
    bne     .Lt1_idle
    cmp     r6, #6
    bne     .Lt1_idle

    @ 3. data, puis f = [data+0x88].
    ldr     r4, [r5, #0x1C]
    movs    r0, r4
    movs    r1, #OFF_F
    bl      OneScreen_MainRamRange
    cmp     r0, #0
    beq     .Ldata_bad
    movs    r0, r4
    ldr     r1, =DATA_SIZE
    bl      ps_heap_ok
    cmp     r0, #0
    beq     .Ldata_bad
    movs    r0, #OFF_F
    ldr     r4, [r4, r0]            @ f
    movs    r0, r4
    ldr     r1, =OFF_FLAG
    bl      OneScreen_MainRamRange
    cmp     r0, #0
    beq     .Lf_bad
    movs    r0, r4
    ldr     r1, =F_SIZE
    bl      ps_heap_ok
    cmp     r0, #0
    beq     .Lf_bad

    @ 4. Drapeau H3 et etat voulu ; action seulement sur transition.
    ldr     r0, =OFF_FLAG
    ldrb    r0, [r4, r0]
    str     r0, [r7, #V_FLAG]
    movs    r1, #CH_OK_CALL
    str     r1, [r7, #V_CHAIN]
    movs    r4, #ST_DIALOGUE
    cmp     r0, #1
    beq     12f
    movs    r4, #ST_CHOICE
12: ldr     r1, [r7, #V_STATE]
    cmp     r1, r4
    beq     .Ldone                  @ pas de transition : aucune ecriture (D2, D3)
    str     r4, [r7, #V_STATE]
    movs    r0, #ACT_SHOW_DIALOGUE  @ D1, D3
    cmp     r4, #ST_DIALOGUE
    beq     13f
    movs    r0, #ACT_SHOW_CHOICE    @ D2
13: bl      ps_apply
    b       .Ldone

.Lshell_bad:
    movs    r0, #CH_SHELL_BAD
    b       .Lunknown
.Lchild_null:
    movs    r0, #CH_CHILD_NULL
    b       .Lunknown
.Lchild_bad:
    movs    r0, #CH_CHILD_BAD
    b       .Lunknown
.Ldata_bad:
    movs    r0, #CH_DATA_BAD
    b       .Lunknown
.Lf_bad:
    movs    r0, #CH_F_BAD
.Lunknown:                          @ UNKNOWN : aucune ecriture, etat conserve
    str     r0, [r7, #V_CHAIN]
    ldr     r0, [r7, #V_UNKNOWN]
    adds    r0, #1
    str     r0, [r7, #V_UNKNOWN]
    b       .Ldone

.Lnot_t1:
    movs    r0, #CH_NOT_T1
    movs    r4, #ST_PHONE
    b       .Lleave
.Lt1_idle:
    movs    r0, #CH_T1_IDLE
    movs    r4, #ST_PHONE
.Lleave:                            @ hors appel : r0 = code de chaine, r4 = nouvel etat
    str     r0, [r7, #V_CHAIN]
    ldr     r1, [r7, #V_STATE]
    cmp     r1, r4
    beq     .Ldone
    str     r4, [r7, #V_STATE]
    cmp     r1, #ST_DIALOGUE
    beq     14f
    cmp     r1, #ST_CHOICE
    bne     15f
14: movs    r0, #ACT_RESTORE        @ CALL_ENDING -> RESTORE (D4)
    bl      ps_apply
    ldr     r0, [r7, #V_RESTORES]
    adds    r0, #1
    str     r0, [r7, #V_RESTORES]
    b       .Ldone
15: movs    r0, #ACT_STATE          @ IDLE <-> PHONE_OPEN : journal seulement
    movs    r1, r4
    bl      ps_log

.Ldone:
    ldr     r0, =POWCNT1            @ miroir de diagnostic, lecture seule
    ldrh    r0, [r0]
    str     r0, [r7, #V_POW]
    pop     {r4, r5, r6, r7, pc}
    .align  2
    .pool

@ ---------------------------------------------------------------------------
@ ps_apply(r0 = action) : une seule ecriture du routage, par OneScreen_SetSwap.
@   ACT_SHOW_DIALOGUE -> SetSwap(1) : bit 15 efface (vue du dialogue, 0x020F mesure au temoin L+R)
@   ACT_SHOW_CHOICE / ACT_RESTORE -> SetSwap(0) : bit 15 pose (affichage habituel, 0x820F mesure)
@ r7 = ps_vars (conserve par l'appelant).
@ ---------------------------------------------------------------------------
    .thumb_func
ps_apply:
    push    {r4, lr}
    movs    r4, r0
    movs    r0, #1
    cmp     r4, #ACT_SHOW_DIALOGUE
    beq     20f
    movs    r0, #0
20: str     r0, [r7, #V_LAST]
    ldr     r1, [r7, #V_WRITES]
    adds    r1, #1
    str     r1, [r7, #V_WRITES]
    bl      OneScreen_SetSwap       @ ne modifie que r1 a r3
    movs    r0, r4
    ldr     r1, [r7, #V_STATE]
    bl      ps_log
    pop     {r4, pc}

@ ---------------------------------------------------------------------------
@ ps_log(r0 = action, r1 = etat) : anneau de LOG_N entrees {image gSystem, proc<<24 | drapeau<<16 | etat<<8 | action}.
@ ---------------------------------------------------------------------------
    .thumb_func
ps_log:
    push    {r4, r5, lr}
    lsls    r1, r1, #8
    orrs    r1, r0
    ldr     r2, [r7, #V_FLAG]
    lsls    r2, r2, #24
    lsrs    r2, r2, #8              @ octet bas du drapeau, en << 16
    orrs    r1, r2
    ldr     r2, [r7, #V_PROC]
    lsls    r2, r2, #24
    orrs    r1, r2
    ldr     r4, [r7, #V_LOG_IDX]
    movs    r5, #(LOG_N - 1)
    ands    r5, r4
    adds    r4, #1
    str     r4, [r7, #V_LOG_IDX]
    lsls    r5, r5, #3
    adds    r5, r5, r7
    adds    r5, #V_LOG
    ldr     r0, =cfg_app_callback
    ldr     r0, [r0]
    ldr     r0, [r0, #GS_FRAME]
    str     r0, [r5, #0]
    str     r1, [r5, #4]
    pop     {r4, r5, pc}
    .align  2
    .pool

@ ---------------------------------------------------------------------------
@ int ps_heap_ok(void *bloc, u32 taille) : en-tete de tas a bloc-0x20 = ('DU', attribut, taille).
@ ---------------------------------------------------------------------------
    .thumb_func
ps_heap_ok:
    push    {r4, r5, lr}
    movs    r5, r1
    movs    r4, r0
    subs    r4, #0x20
    movs    r0, r4
    movs    r1, #4
    bl      OneScreen_MainRamRange
    cmp     r0, #0
    beq     21f
    ldrh    r0, [r4]
    ldr     r1, =HEAP_SIG
    cmp     r0, r1
    bne     22f
    ldr     r0, [r4, #4]
    cmp     r0, r5
    bne     22f
    movs    r0, #1
    pop     {r4, r5, pc}
22: movs    r0, #0
21: pop     {r4, r5, pc}
    .align  2
    .pool

@ ---------------------------------------------------------------------------
@ Variables (ITCM, initialisees par l'autochargement). "PSWP" sert aussi de reperage pour les tests.
@ ---------------------------------------------------------------------------
    .align  2
    .global ps_vars
ps_vars:
    .ascii  "PSWP"
    .word   1
    .space  V_LOG - 8
    .space  8 * LOG_N
    .global PhoneSwap_End
PhoneSwap_End:
