# Compatibility (candidate 2.1.0-rc.2)

What was actually **played and checked in an emulator** (melonDS 1.1, Windows), and what was not. "Converts" means
the engine produced a file that passed its 16 checks; it does not mean the game was played.

Legend: **Checked** = played in melonDS · **Converts / starts** = converted and reached the title or first screen
only · **earlier versions** = checked before this candidate, outputs unchanged byte for byte · **Not tested** = no save or no file to test with · **—** = not applicable.

## Official games

| Feature | HeartGold FR | SoulSilver FR | Platinum FR | Black FR | Black 2 FR |
|---|---|---|---|---|---|
| Conversion route | verified profile (x7) | verified profile (experimental) | `lr-swap` + auto | `lr-swap` + Gen 5 | `lr-swap` + Gen 5 |
| Exploration, menus on top | Checked (earlier versions) | Checked (earlier versions) | Checked (already on top) | Checked (X menu, save screen, bag, party) | Checked (X menu, bag, party); save screen: same rule, not captured |
| Single battles | Checked (2×2 menu, earlier versions) | Checked (earlier versions) | Checked (screens swap by themselves) | Checked (menu + move bar + Y details) | Checked (menu + move bar + Y details) |
| Double battles | Not tested | Not tested | Not tested | Not tested in game (same code as Black 2) | Checked (both Pokémon, target page, cancel, victory) |
| Triple battles | — | — | — | Not tested | Not tested |
| Rotation battles | — | — | — | Not tested | Not tested |
| Switching Pokémon in battle | Checked (earlier versions) | Checked (earlier versions) | Not tested | Not tested | Checked |
| Your Pokémon fainting, losing | Not tested | Not tested | Not tested | Not tested | Not tested |
| Name keyboards on top | Not re-checked | Not re-checked | Checked | Not tested | Not tested |

White and White 2 share the code of Black and Black 2 (same signatures) but were never run.
Other languages: no file was available. The engine finds its places by code signatures; the move details and type
colours turn on only if the game's battle data is confirmed in the code (otherwise the bar keeps the game's badge
colours). Blaze Black 2 Redux (an English Black 2 romhack) confirmed this lookup.

## Romhacks (files provided by the project owner)

| Romhack | Base | Route | Converts | Starts | Played |
|---|---|---|---|---|---|
| Blaze Black 2 Redux 1.4.1 | Black 2 (US) | `lr-swap` + Gen 5 | Yes | Yes (title, new game) | Not tested (no save) |
| Renegade Platinum | Platinum (US) | `lr-swap` + auto | Yes | Yes (title, intro) | Not tested (no save) |
| Sacred Gold | HeartGold (US) | `1screenhgss-generic` | Yes | Yes (title, intro) | Not tested (no save) |
| Storm Silver 1.05 | SoulSilver (US) | `1screenhgss-generic` | Yes | Yes (title, intro) | Not tested (no save) |

Not available on the test machine, so not tested: Blaze Black, Platinum Redux, Moon Black 2, Moemon Black 2,
Diamond / Pearl, HeartGold Generations.

## Report your game

A future community table may collect voluntary reports (game, version, route, what you played). Nothing is ever
sent automatically: the app has no network access and no telemetry.
