# Compatibility (2.1.0-rc.6, experimental pre-release)

## Summary of real levels

| Level | Meaning | Games / cases |
|---|---|---|
| **Checked** | played in melonDS 1.1 | HeartGold FR, SoulSilver FR (one screen); Platinum FR battle bar in **wild battles**; Black FR and Black 2 FR battle menu, move bar and details (single battles; double battles on Black 2) |
| **Code-tested only** | covered by automated tests, never played | Black / Black 2 **triple and rotation battles** (not validated) |
| **Not tested** | no save to reach it | Platinum trainer and double battles, switching, fainting, losing; fainting and losing in every game |
| **Starts only** | converted, reached the title, intro or first screen | Renegade Platinum, Platinum Redux, Blaze Black 2 Redux, Sacred Gold, Storm Silver |
| **Converts only** | file produced, not started | Blaze Black, Moemon Black 2, Moon Black 2 (since rc.5), HeartGold Generations, Diamond FR |
| **Fallback L+R** | any other DS game built with Nintendo's SDK, or a supported game whose battle data is not confirmed (other languages, modified hacks) | plain screen swap with L+R, nothing redrawn |
| **Refused** | identified, not supported, nothing written | none among the dumps tried |

What was actually **played and checked in an emulator** (melonDS 1.1, Windows), and what was not. "Converts" means
the engine produced a file that passed its 16 checks; it does not mean the game was played.

Legend: **Checked** = played in melonDS · **Converts / starts** = converted and reached the title or first screen
only · **earlier versions** = checked before this candidate, outputs unchanged byte for byte · **Not tested** = no save
or no file to test with · **—** = not applicable.

The same results are kept in machine-readable form in `compat/compatibility-database.json` (schema
`compat/compatibility-schema.json`); print them as a table with `python -B -m osc.community`. Internal results
(tested by the project) are kept apart from community reports, which are never marked `VERIFIED` automatically.

## Official games

| Feature | HeartGold FR | SoulSilver FR | Platinum FR | Black FR | Black 2 FR |
|---|---|---|---|---|---|
| Conversion route | verified profile (x7) | verified profile (experimental) | `lr-swap` + Gen 4 battle bar (experimental) | `lr-swap` + Gen 5 | `lr-swap` + Gen 5 |
| Exploration, menus on top | Checked (earlier versions) | Checked (earlier versions) | Checked (already on top) | Checked (X menu, save screen, bag, party) | Checked (X menu, bag, party) |
| Single battles | Checked (2×2 menu, earlier versions) | Checked (earlier versions) | Checked: command bar, 2×2 D-pad, move bar (names redrawn, type colours, PP), empty slot / CANCEL, **L** details, bag and party full screen, flee, victory | Checked (menu + move bar + L details) | Checked (menu + move bar + L details) |
| Trainer battles | Checked (earlier versions) | Checked (earlier versions) | Not tested (not reached with the saves at hand) | Checked | Checked |
| Double battles | Not tested | Not tested | Not tested | Not tested in game (same code as Black 2) | Checked (both Pokémon, target page, cancel, victory) |
| Triple battles | — | — | — | Code-tested only | Code-tested only |
| Rotation battles | — | — | — | Code-tested only | Code-tested only |
| Switching Pokémon in battle | Checked (earlier versions) | Checked (earlier versions) | Not tested (one Pokémon in the save) | Not tested | Checked |
| Your Pokémon fainting, losing | Not tested | Not tested | Not tested | Not tested | Not tested |
| Name keyboards on top | Not re-checked | Not re-checked | Checked | Not tested | Not tested |

Platinum battle bar: the bottom screen draws move names as sprites; the bar recognises each name from its pixels
(with your ROM's own font and texts, read when converting) and redraws it in the same lettering as ATTAQUE / FUITE.
An unrecognised name keeps the game's own pixels. Set `OSC_GEN4_BAR=0` before converting to keep the plain screen
swap. HeartGold FR / SoulSilver FR get the same kind of battle bar as **separate experimental outputs** (`crossover-x9`,
`barre-attaques`), drawn in their own bottom-screen style since rc.6, command page included: checked in melonDS in
wild battles (command page, moves, type colours, PP, empty slot, L details, cancel, a used move and the next turn,
L+R to the game's own page, flee); trainer and double battles not tested. The default outputs (x7, SoulSilver)
are unchanged byte for byte.

White and White 2 share the code of Black and Black 2 (same signatures) but were never run. Other languages: the
engine finds its places by code signatures; extras turn on only when the game's data is confirmed, otherwise the
plain swap stays.

## Romhacks (files provided by the project owner)

| Romhack | Base | Route | Converts | Starts | Played |
|---|---|---|---|---|---|
| Renegade Platinum | Platinum (US) | `lr-swap` + Gen 4 bar | Yes | Yes (field demo) | Not tested (no save) |
| Platinum Redux 2.9.7 | Platinum (US) | `lr-swap` + Gen 4 bar | Yes | Yes (intro) | Not tested (no save) |
| Blaze Black 2 Redux 1.4.1 | Black 2 (US) | `lr-swap` + Gen 5 | Yes | Yes (title, new game) | Not tested (no save) |
| Blaze Black | Black (US) | `lr-swap` + Gen 5 | Yes | Not tested | Not tested |
| Moemon Black 2 | Black 2 (US) | `lr-swap` + Gen 5 | Yes | Not tested | Not tested |
| Moon Black 2 4.2.3 | Black 2 (US) | `lr-swap` | **Converts** (since rc.5; not started) | — | — |
| Sacred Gold | HeartGold (US) | `1screenhgss-generic` | Yes | Yes (title, intro) | Not tested (no save) |
| Storm Silver 1.05 | SoulSilver (US) | `1screenhgss-generic` | Yes | Yes (title, intro) | Not tested (no save) |
| HeartGold Generations 2.0 | HeartGold (US) | `1screenhgss-generic` | Yes | Not tested | Not tested |
| Diamond FR (official) | Diamond | `lr-swap` (L+R only) | Yes | Not tested | Not tested |

## Report your game

Use **Report compatibility** in the app's left menu: it prepares a short report from public facts only (game
family, 4-character title id, converter version, operating system). Copy it into the public form
(*Compatibility report* issue template). Nothing is sent by the app, which has no network access and no telemetry.
Never attach a ROM, a save or a file path. Reports stay **UNVERIFIED** until a maintainer reproduces them.
