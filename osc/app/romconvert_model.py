# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Modele d'ecran « 1Screen Convert » (labo ROMCONVERT, interface en anglais), calcule SANS module graphique.

Il lit le `Controller` existant (memes verifications, meme fil de travail, meme annulation) et ne lui ajoute
aucune regle de conversion. Il traduit pour l'affichage :
- l'etat du parcours en cinq ecrans (home, ready, converting, done, failed, refused) ;
- les 16 controles reels du pipeline (`service.STEPS`), en anglais, groupes 4 / 3 / 6 / 3 ;
- les codes du moteur (`service.EXPLANATIONS`) en phrases anglaises, code par code ;
- la prise en charge : niveau REEL du catalogue (statut de la sortie choisie) et quelques points resumes, ecrits a
  la main pour les sorties connues ; les notes completes du catalogue restent consultables telles quelles.
Une seule sortie est montree : celle par defaut du catalogue (aucune variante experimentale proposee a l'ecran).
Toute cle inconnue retombe sur un texte neutre : rien n'est invente, rien n'est masque.
"""

from __future__ import annotations

import dataclasses

from .. import service

APP_TITLE = "1Screen Convert"

# ------------------------------------------------------------------------------------------------ controles
STEPS_EN = {
    "output_path": "Destination checked",
    "profile": "Game identified: exact profile",
    "adapter_game": "Adapter matches this game",
    "preflight": "Engine versions checked",
    "transform": "ROM transformation",
    "stage_trace": "Transformation steps verified",
    "no_degradation": "No degradation",
    "output_differs_from_input": "Output differs from input",
    "output_header": "Output header valid",
    "output_game_code": "Game code kept",
    "output_size": "Reference size",
    "output_sha256": "Reference fingerprint",
    "output_staged": "Temporary file re-read",
    "input_unchanged_before_publication": "Original ROM unchanged",
    "output_on_disk": "Output published and re-read",
    "input_unchanged": "Original ROM still unchanged",
}
GROUPS = (("Preparation", 0, 4), ("Transformation", 4, 7), ("Verification", 7, 13), ("Publication", 13, 16))

# ------------------------------------------------------------------------------------------------ codes
EXPLAIN_EN = {
    "GENERIC_MATCH": "No exact profile for this file: experimental generic outputs are offered.",
    "GENERIC_HGSS_FAILED": "The 1ScreenHGSS conversion could not be applied to this file: convert it with the "
                           "simple L+R swap instead (button below).",
    "GAME_UNKNOWN": "This game is not recognised. 1Screen Convert only converts games it knows exactly.",
    "GAME_UNSUPPORTED": "This game is identified, but it is not supported.",
    "ROM_UNKNOWN": "The game is recognised, but this exact file has no verified profile (another version, or a "
                   "modified file). Only an exact original dump can be converted.",
    "ROM_INVALID": "The file looks like a DS ROM, but its header or content is invalid.",
    "ROM_ALREADY_PATCHED": "This ROM has already been converted. Choose the original dump.",
    "PROFILE_MISMATCH": "The file does not exactly match the expected profile.",
    "NOT_A_ROM": "This file is not a Nintendo DS ROM.",
    "INPUT_NOT_FOUND": "The selected file cannot be found.",
    "INPUT_NOT_A_FILE": "The selected path is not a file.",
    "INPUT_UNREADABLE": "The file cannot be read (it may be open or locked by another program).",
    "EXPERIMENTAL_NOT_ALLOWED": "This output is experimental: it must be confirmed explicitly.",
    "EXPERIMENTAL_NOT_CONFIRMED": "This output is experimental: tick the confirmation to request it.",
    "VARIANT_UNKNOWN": "This output does not exist for this game.",
    "OUTPUT_NOT_OFFERED": "This output is not offered for this game.",
    "VARIANT_MISMATCH": "This output does not match this file.",
    "DEST_MISSING": "The destination folder does not exist.",
    "DEST_NOT_A_DIRECTORY": "The destination is not a folder.",
    "NAME_INVALID": "This file name is not accepted (forbidden characters, reserved name, or a path).",
    "NAME_EXTENSION": "The output name must end with .nds.",
    "OUTPUT_IS_INPUT": "The output cannot replace the original ROM.",
    "OUTPUT_EXISTS": "A file already has this name: it will never be overwritten. Choose another name.",
    "OUTPUT_OUTSIDE_ROOT": "The output must stay inside the chosen folder.",
    "OUTPUT_BAD_NAME": "The output must have the .nds extension.",
    "OUTPUT_BAD_PATH": "The output path is invalid.",
    "ADAPTER_UNKNOWN": "The engine has no adapter for this game.",
    "ADAPTER_GAME_MISMATCH": "The adapter does not serve this game: nothing was done.",
    "ADAPTER_NATURE_MISMATCH": "Profile and adapter are incompatible: nothing was done.",
    "ENGINE_VERSION_MISMATCH": "An engine version does not match the profile: check the installation.",
    "PROFILE_OPTION_INVALID": "The profile contains an unknown option: check the installation.",
    "DEPENDENCY_MISSING": "An engine dependency is missing (see the diagnostic).",
    "BUILD_DEGRADED": "The conversion would have been incomplete: it is refused.",
    "STAGE_TRACE_INVALID": "The transformation steps are inconsistent: nothing was published.",
    "OUTPUT_UNCHANGED": "The output would be identical to the input: nothing was published.",
    "OUTPUT_INVALID": "The produced output is invalid: nothing was published.",
    "OUTPUT_MISMATCH": "The output does not match the expected reference: nothing was published.",
    "OUTPUT_WRITE_MISMATCH": "The written file differs from what was verified: it was removed.",
    "INPUT_CHANGED": "The original ROM changed during the conversion: nothing is kept.",
    "IO_ERROR": "Read or write error (disk full, permissions, locked file).",
    "INTERRUPTED": "Conversion cancelled: nothing was published.",
    "UNEXPECTED_ERROR": "Unexpected error: nothing was published. The report has the details.",
    "REPORT_FAILED": "The report could not be written: the conversion is cancelled.",
    "VERIFY_FAILED": "The final verification of the output failed.",
    "ADAPTER_FAILED": "The game transformation failed: nothing was published. The report has the details.",
    "ADAPTER_CRASHED": "Unexpected error during the game transformation: nothing was published.",
    "VENDOR_ALTERED": "The 1ScreenHGSS component files are altered or incomplete: copy the application again.",
    "REGISTRY_INVALID": "The game catalogue (profiles folder) is unreadable or altered: copy the application again.",
    "SYNTHETIC_FIXTURE_INVALID": "Invalid test fixture (internal test use).",
    "DEST_NOT_WRITABLE": "The destination folder is not writable (permissions, protected or read-only folder). "
                         "Choose a personal folder.",
    "REPORTS_UNWRITABLE": "The application's reports folder is not writable: copy the application to a personal "
                          "folder (not Program Files, not read-only media).",
    "INPUT_CHANGED_SINCE_INSPECTION": "The ROM changed since it was analysed: choose it again. Nothing was done.",
    "OUTPUT_CHANGED_SINCE_INSPECTION": "The catalogue changed since the analysis: choose the ROM again. Nothing "
                                       "was done.",
}
GENERIC_EN = "The engine refused or failed: see the report."

# Phrases fixes du controleur (sans accents, telles qu'il les rend), traduites a l'identique de sens.
READINESS_EN = {
    "Choisissez une ROM prise en charge.": "Choose a supported ROM.",
    "Choisissez une sortie.": "No output available.",
    "Sortie experimentale : cochez la confirmation.": "Experimental output: tick the confirmation.",
    "Choisissez le dossier de destination.": "Choose the destination folder.",
    "Pret a convertir.": "Ready to convert.",
}

# ------------------------------------------------------------------------------------------------ jeux
GAMES_EN = {
    "Pokemon Version Or HeartGold (France)": ("Pokémon HeartGold", "Nintendo DS · French version"),
    "Pokemon Version Argent SoulSilver (France)": ("Pokémon SoulSilver", "Nintendo DS · French version"),
}
LEVELS = {
    "SUPPORTED": ("ok", "Supported"),
    "PARTIALLY_SUPPORTED": ("warn", "Partial"),
    "EXPERIMENTAL": ("warn", "Experimental"),
}
LEVEL_SENTENCE = {
    "SUPPORTED": "Supported",
    "PARTIALLY_SUPPORTED": "Partial support",
    "EXPERIMENTAL": "Experimental, not validated",
}
# Points resumes, ecrits a la main, seulement pour des sorties dont le catalogue etablit ces points.
FEATURES_EN = {
    "crossover-x7": (("ok", "The whole game on the top screen"),
                     ("ok", "Battle menu redrawn as a 2 × 2 grid"),
                     ("warn", "Pokégear calls: press L+R to read them")),
}
# Voie generique : ce que la sortie fait vraiment (osc.universal.route).
FEATURES_GENERIC = {
    "1screenhgss-generic": (("ok", "Menus and battles on the top screen (1ScreenHGSS)"),
                            ("warn", "Experimental: this exact file was never tested"),
                            ("warn", "Keep a copy of your saves before playing")),
    "lr-swap": (("ok", "Plays on one screen: L+R shows the other screen"),
                ("warn", "Menus are not redrawn: press L+R when the game needs the bottom screen"),
                ("warn", "Experimental: keep a copy of your saves before playing")),
}
# lr-swap avec bascule automatique en combat (familles de osc.universal.swap.AUTO_FAMILIES : Platine, Noire/Blanche,
# Noire 2/Blanche 2) ; si la signature manque (romhack), le moteur retombe sur L+R seul, d'ou « when recognised ».
FEATURES_LR_AUTO = (("ok", "Plays on one screen: L+R shows the other screen"),
                    ("ok", "Battle menus come to the top by themselves; in Black / Black 2, the bag and party "
                           "too (when the game is recognised)"),
                    ("warn", "Outside battle, press L+R when the game needs the bottom screen"),
                    ("warn", "Experimental: keep a copy of your saves before playing"))


# Noire / Blanche, Noire 2 / Blanche 2 (IRB, IRA, IRE, IRD) : ce qui est verifie en jeu (melonDS, versions
# francaises, FINAL-01) et ce qui ne l'est pas ; « when recognised » : signatures du jeu (romhacks, autres
# versions : repli sur la bascule simple, jamais une modification incertaine).
FEATURES_GEN5 = (("ok", "Battles on top: menus redrawn, move colours, L for details"),
                 ("ok", "Menu X, save, bag and party come to the top"),
                 ("warn", "Triple and rotation battles not tested yet"))
# (la copie des sauvegardes est deja demandee par la case obligatoire de la carte « Output » : 3 points tiennent
# dans la carte « Support », capture final01/gui/generique-pret.png)
GEN5_CODES = ("IRB", "IRA", "IRE", "IRD")
# Platine (CPU) : barre de combat Gen 4 (osc.universal.gen4_wide, experimentale) verifiee en jeu sur des combats
# sauvages simples (CLOSURE-02) ; 3 points pour tenir dans la carte « Support » a 1366 x 768 (capture
# closure02/gui/principale-1366x768.png : 4 points debordaient).
FEATURES_PLATINUM = (("ok", "Battles on top, moves redrawn, L for details"),
                     ("ok", "Bag and party on top in battle; L+R elsewhere"),
                     ("warn", "Trainer and double battles untested"))
PLATINUM_CODES = ("CPU",)
# Diamant / Perle : bascule automatique en combat (osc.universal.swap, famille Diamond/Pearl), verifiee en jeu sur le
# premier combat de Diamant US (DP-EXP-1, melonDS 1.1) : menu et attaques en haut, scene en haut pendant les animations.
FEATURES_DP = (("ok", "Battle menu and moves come to the top by themselves"),
               ("ok", "Name keyboard on top; L+R shows the other screen"),
               ("warn", "Checked in the first battle only; bag untested"))
DP_CODES = ("ADA", "APA")


def generic_features(name: str, game_code: str | None) -> tuple:
    """Points resumes d'une sortie de la voie generique."""
    from ..universal import swap
    if name == "lr-swap" and (game_code or "")[:3] in GEN5_CODES:
        return FEATURES_GEN5
    if name == "lr-swap" and (game_code or "")[:3] in PLATINUM_CODES and swap.GEN4_BAR:
        return FEATURES_PLATINUM
    if name == "lr-swap" and (game_code or "")[:3] in DP_CODES:
        return FEATURES_DP
    if name == "lr-swap" and (game_code or "")[:3] in swap.AUTO_FAMILIES:
        return FEATURES_LR_AUTO
    return FEATURES_GENERIC[name]
AFTER_CAPTION = "Everything on one screen, menus included. The bottom screen is still one L+R away."
AFTER_CAPTION_SWAP = "One screen at a time: press L+R to show the other one. Nothing else changes."
AFTER_CAPTION_GEN5 = "One screen: battles, menus and the save screen come to the top by themselves. L+R shows the other one."
STEPS_GENERIC_EN = {"profile": "Game identified: generic route", "adapter_game": "Layer applicable to this game",
                    "output_size": "Fits on a DS cartridge", "output_sha256": "Second conversion identical"}
FEATURES_EXPERIMENTAL = (("warn", "Experimental: not validated for this game"),
                         ("warn", "Keep a copy of your saves before playing"))
FEATURES_FALLBACK = (("warn", "See the full test notes for what is shown to work"),)


def explain(code: str | None) -> str:
    return EXPLAIN_EN.get(code or "", GENERIC_EN)


def _code_of(text: str) -> str | None:
    """Code du moteur dont `service.explain` rend exactement ce texte (la preparation ne rend que le texte)."""
    for code in EXPLAIN_EN:
        try:
            if service.explain(code) == text:
                return code
        except Exception:                      # pragma: no cover - explain ne leve pas
            continue
    return None


def readiness_en(text: str) -> str:
    if text in READINESS_EN:
        return READINESS_EN[text]
    code = _code_of(text)
    return explain(code) if code else GENERIC_EN


def size_text(size: int) -> str:
    if size >= 1024 * 1024:
        mib = size / (1024 * 1024)
        return f"{mib:.0f} MiB" if mib >= 10 else f"{mib:.1f} MiB"
    return f"{size:,} bytes"


# Voie generique (sans profil) : nom lisible d'apres les 3 premieres lettres du code de jeu.
GAME_CODES_EN = {"IPK": "Pokémon HeartGold", "IPG": "Pokémon SoulSilver", "CPU": "Pokémon Platinum",
                 "ADA": "Pokémon Diamond", "APA": "Pokémon Pearl", "IRB": "Pokémon Black", "IRA": "Pokémon White",
                 "IRE": "Pokémon Black 2", "IRD": "Pokémon White 2"}


def game_names(game: str | None, code: str | None = None) -> tuple[str, str]:
    if game in GAMES_EN:
        return GAMES_EN[game]
    if code and code[:3] in GAME_CODES_EN:
        return GAME_CODES_EN[code[:3]], f"Nintendo DS · {code}"
    return (game or "Unknown game"), "Nintendo DS"


# ------------------------------------------------------------------------------------------------ modele
@dataclasses.dataclass(frozen=True)
class Check:
    index: int
    name: str
    label: str
    state: str                       # attente | en_cours | ok | echec


@dataclasses.dataclass(frozen=True)
class Model:
    screen: str                      # home | ready | converting | done | failed | refused
    title: str
    subtitle: str
    verdict: tuple                   # (kind, headline, sub)
    compat_badge: tuple              # (kind, text)
    game: tuple                      # (name, sub, kind)  kind: ok | idle | err
    rom_rows: tuple
    support: tuple | None            # (kind, text) ou None
    features: tuple
    notes_available: bool
    folder: str | None
    filename: str | None
    output_editable: bool
    output_created: bool
    needs_confirm: bool
    confirmed: bool
    problem: str | None
    safe_note: str
    checks: tuple
    done: int
    check_line: str
    check_badge: tuple
    arrow_label: str
    arrow_progress: float
    primary: tuple                   # (label, action, enabled, icon)
    secondary: tuple | None          # (label, action, enabled) ou None
    drop_title: str
    drop_text: str
    status_bold: str
    status_rest: str
    report_available: bool
    after_caption: str = AFTER_CAPTION


def _screen(c) -> str:
    if c.state == "EN_COURS":
        return "converting"
    if c.state == "TERMINEE":
        return "done" if c.result is not None and c.result.ok else "failed"
    if c.state == "ECHEC":
        return "failed"
    if c.state == "REFUSEE":
        return "refused"
    if c.state == "ROM_OK":
        return "ready"
    return "home"


def _checks(c, screen: str) -> tuple:
    rows = []
    generic = c.inspection is not None and c.inspection.supported and c.inspection.profile_id is None
    for index, (name, _label) in enumerate(service.STEPS):
        state = "attente" if screen in ("home", "ready", "refused") else c.steps.get(name, "attente")
        label = STEPS_GENERIC_EN.get(name) if generic and name in STEPS_GENERIC_EN else STEPS_EN.get(name, name)
        rows.append(Check(index, name, label, state))
    if screen == "converting" and not any(r.state == "en_cours" for r in rows):
        nxt = next((r for r in rows if r.state != "ok"), None)
        if nxt is not None:
            rows[nxt.index] = dataclasses.replace(nxt, state="en_cours")
    return tuple(rows)


def build(c) -> Model:
    screen = _screen(c)
    i, ch, r = c.inspection, c.choice, c.result
    supported = i is not None and i.supported

    # ---- compatibilite (gauche)
    if supported:
        name, sub = game_names(i.game, i.game_code if i.profile_id is None else None)
        status = ch.status if ch is not None else "EXPERIMENTAL"
        verdict = ("ok", "Compatible", LEVEL_SENTENCE.get(status, status))
        compat_badge = ("ok", "Recognised")
        game = (name, sub, "ok")
        rom_rows = (("Fingerprint", f"Matches profile {i.profile_id}" if i.profile_id else "No exact profile"),
                    ("Size", size_text(i.size)),
                    ("Original", "Read only, never modified"))
        support = LEVELS.get(status, ("warn", status))
        if ch is not None and ch.name in FEATURES_GENERIC and i.profile_id is None:
            features = generic_features(ch.name, i.game_code)
        elif ch is not None and ch.experimental:
            features = FEATURES_EXPERIMENTAL
        else:
            features = FEATURES_EN.get(ch.name if ch else "", FEATURES_FALLBACK)
        notes = bool(ch is not None and (ch.demonstrated or ch.limitations))
    elif screen == "refused":
        code = c.refusal[0] if c.refusal else None
        verdict = ("err", "Not compatible", "Game not recognised" if code in (None, "GAME_UNKNOWN", "ROM_UNKNOWN")
                   else "Refused")
        compat_badge = ("err", "Not recognised")
        if i is not None:
            game = (service.display_text(i.path.name, 60), "Selected file", "err")
            rom_rows = (("Game code", f"{i.game_code} · {i.region}"), ("Size", size_text(i.size)),
                        ("Original", "Read only, not modified"))
        else:
            game = ("Selected file", "Not a usable ROM", "err")
            rom_rows = (("Original", "Read only, not modified"),)
        support, features, notes = None, (("err", explain(code)),), False
    else:
        verdict = ("idle", "Waiting", "No ROM analysed yet")
        compat_badge = ("idle", "No ROM")
        game = ("No ROM", "Choose a .nds file", "idle")
        rom_rows = (("Fingerprint", "—"), ("Size", "—"), ("Original", "—"))
        support, features, notes = None, (), False

    # ---- sortie (droite)
    folder = str(c.directory) if c.directory is not None else None
    filename = c.filename if supported else None
    created = screen == "done"
    if created and r is not None and r.output_path is not None:
        folder, filename = str(r.output_path.parent), r.output_path.name
    editable = screen == "ready"
    problem = None
    if screen == "ready":
        ok, text = c.readiness()
        problem = None if ok else readiness_en(text)
    elif screen == "failed" and getattr(r, "detail", ""):      # rc.5 : detail technique sans chemin, a recopier
        problem = "Details (copied into Report compatibility): " + service.display_text(r.detail, 240)
    safe = {
        "done": "File created and re-read. Your original ROM is unchanged.",
        "failed": "No file published. Your original ROM is unchanged.",
        "refused": "No file created; your ROM is untouched.",
        "converting": "Nothing is written until check 16. Your original ROM is not touched.",
    }.get(screen, "A new file will be created. Your original ROM is never modified and no existing file is "
                  "overwritten.")

    # ---- controles (bas)
    checks = _checks(c, screen)
    done = sum(1 for k in checks if k.state == "ok")
    current = next((k for k in checks if k.state == "en_cours"), None)
    failed = next((k for k in checks if k.state == "echec"), None)
    cancelled = screen == "failed" and r is not None and r.code == "INTERRUPTED"
    if screen == "converting":
        check_line = f"Check {current.index + 1} · {current.label}" if current else "Finishing…"
        if c.cancel.is_set():
            check_line = "Cancelling at the next check… nothing will be published."
        check_badge = ("run", "Running")
    elif screen == "done":
        check_line, check_badge = "File published, re-read, fingerprint matches.", ("ok", "Done")
    elif screen == "failed":
        where = f"Stopped at check {failed.index + 1}: " if failed else ""
        check_line = where + (explain(r.code) if r is not None else explain("UNEXPECTED_ERROR"))
        check_badge = ("idle", "Cancelled") if cancelled else ("err", "Error")
    elif screen == "refused":
        check_line, check_badge = "The file was refused before any check. Nothing was written.", ("err", "Refused")
    else:
        check_line, check_badge = "Nothing is written until check 16.", ("idle", "Waiting")

    progress = 1.0 if screen == "done" else (done / 16 if screen in ("converting", "failed") else 0.0)
    arrow = {"done": "Done!", "converting": f"{done} / 16"}.get(screen, "Conversion")

    # ---- actions
    if screen == "converting":
        primary = ("Convert", "start", False, "play")
        secondary = ("Cancel", "cancel", not c.cancel.is_set())
    elif screen == "done":
        primary = ("Open folder", "open_folder", True, "folder")
        secondary = ("New conversion", "new", True)
    elif screen == "failed" and r is not None and r.code == "GENERIC_HGSS_FAILED" and i is not None             and i.output("lr-swap") is not None:          # rc.5 : repli en un clic, au lieu d'une impasse
        primary = ("Convert with L+R swap", "fallback_swap", True, "play")
        secondary = ("Change ROM", "choose", True)
    elif screen == "failed":
        primary = ("Try again", "again", True, "play")
        secondary = ("Change ROM", "choose", True)
    elif screen == "ready":
        primary = ("Convert", "start", c.can_start, "play")
        secondary = ("Change ROM", "choose", True)
    else:                                  # home | refused : le choix se fait dans la zone de depot
        primary = ("Convert", "start", False, "play")
        secondary = None

    if supported:
        title_sub = f"{game[0]} · {'French ROM' if 'French' in game[1] else 'ROM'}"
    else:
        title_sub = {"refused": "The file was not modified."}.get(screen, "Choose a Nintendo DS ROM to get started.")
    title = {"home": "New conversion", "ready": "Ready to convert", "converting": "Converting…",
             "done": "Conversion complete!", "failed": "Conversion cancelled" if cancelled else "Conversion failed",
             "refused": "ROM not recognised"}[screen]
    status_bold, status_rest = {
        "home": ("Ready", "No file selected"),
        "ready": ("Ready", title_sub),
        "converting": ("Converting", "keep the app open"),
        "done": ("Done", filename or ""),
        "failed": ("Cancelled" if cancelled else "Error", "nothing was published"),
        "refused": ("Error", "file not recognised"),
    }[screen]
    drop_title = "Choose another file" if screen == "refused" else "Drop your ROM here"
    drop_text = ("Any Nintendo DS game made with Nintendo's SDK is accepted." if screen == "refused"
                 else "A .nds file from your own cartridge. The original is never modified.")

    return Model(screen, title, title_sub, verdict, compat_badge, game, rom_rows, support, tuple(features), notes,
                 folder, filename, editable, created, bool(supported and c.needs_confirmation), bool(c.confirmed),
                 problem, safe, checks, done, check_line, check_badge, arrow, progress, primary, secondary,
                 drop_title, drop_text, status_bold, status_rest,
                 bool(r is not None and getattr(r, "report_path", None) is not None),
                 after_caption(ch, i))


def after_caption(ch, i) -> str:
    """Legende de « After conversion » : la sortie lr-swap ne change rien d'autre, sauf en Noire / Noire 2 ou
    les combats, menus et sauvegarde viennent en haut d'eux-memes."""
    if ch is None or ch.name != "lr-swap":
        return AFTER_CAPTION
    code = getattr(i, "game_code", None) or ""
    return AFTER_CAPTION_GEN5 if code[:3] in GEN5_CODES else AFTER_CAPTION_SWAP
