# Changelog

## 2.1.0-rc.6 (candidate, not published)

- Battle bars on the top screen are now drawn in the style of each game's own bottom screen (original shapes and
  measured colours, drawn by 1Screen Convert; no game graphics are shipped):
  - **Black / White and Black 2 / White 2**: dark background, hexagonal move plates ringed in the move's type
    colour, pink brackets and a lit plate on the choice; the move's type badge and PP sit in the "L Info" tab above
    the bar, and the four moves use the whole width.
  - **Platinum**: green background, raised keys with a cream label and a coloured lip, big red brackets on the
    choice; type badge and PP in the "L Info" tab.
  - **HeartGold / SoulSilver** (experimental outputs `crossover-x9` and `barre-attaques` only): cream background
    with green bands, two-tone command keys, move cards framed in the type colour (white for the name, beige
    band), a box with the game's type badge and PP, red brackets on the choice. These outputs now also draw the
    **command page** (FIGHT / BAG / POKéMON / RUN) over the x7 menu, with the game's message on the left; the D-pad
    is the x7 menu's own.
- Default outputs are unchanged byte for byte: HeartGold x7 `a558ec7e`, SoulSilver `13faa035`. New checksums for
  the experimental HeartGold `crossover-x9` (`1ccd9aed…`) and SoulSilver `barre-attaques` (`e184ab2a…`) outputs.
- Checked in melonDS 1.1, wild battles, on Black, Black 2, Platinum, HeartGold and SoulSilver (French dumps):
  command page, moves, **L** details, L+R, a used move and the next turn. Trainer and double
  battles were not replayed with the new look.

## 2.1.0-rc.5 (experimental pre-release)

- Battle command menu drawn by 1Screen Convert (Platinum, Black / White, Black 2 / White 2) now speaks the ROM's
  language instead of always French: FIGHT / BAG / POKéMON / RUN (English, and any non-French, non-Spanish,
  non-German, non-Italian ROM, including romhacks built on a US ROM), LUCHAR / MOCHILA / POKéMON / HUIR,
  KAMPF / BEUTEL / POKéMON / FLUCHT, LOTTA / STRUMENTI / POKéMON / FUGA; French unchanged (ATTAQUE / SAC /
  POKéMON / FUITE). The language is the last letter of the game code. French outputs are byte-identical.
- Conversion errors are no longer a bare "unexpected error": the failure screen, the log, the report and the
  **Report compatibility** text now carry the error code and a short technical detail (type, message, code line),
  with every file path removed.
- HeartGold / SoulSilver dumps without an exact profile (other languages, romhacks): if the one-screen conversion
  fails, the failure screen offers **Convert with L+R swap** in one click instead of a dead end.
- **Cancel** no longer leaves the window stuck on "Converting…" (generic route); an internal refusal of the
  1ScreenHGSS code (`SystemExit`) is now caught and explained.
- Moon Black 2 (v4.2.3) converts (its ARM9 ends with 12 zero bytes, now kept as is); converted, not played.
- Windows launchers: the window stays open on an error so the message can be read, and the diagnostic always waits
  for a key; Python 3.13 / 3.14 are accepted when 3.12 is missing; an `ndspy` installed with `pip --user` is found;
  a wrong `ndspy` version is reported at once; messages in English with the exact `pip` command to copy.
- Linux / Steam Deck launcher `1Screen-Convert.sh` (prepared, not tested on Linux); Unix launchers are executable
  in the zip.
- README: where the converted `.nds` plays (PC, Android, Miyoo, TrimUI, Anbernic, Odin, Steam Deck) with emulator
  settings, troubleshooting table, how the project was made (AI-assisted), positioning against emulator companion
  apps.
- Checked: 16 personal dumps (French official games, Diamond, English romhacks of HeartGold / SoulSilver,
  Platinum, Black, Black 2) go through the app's own route, 31 of 31 conversions succeed.

## 2.1.0-rc.4 (experimental pre-release)

- Move details now open with **L held** (instead of Y) on every move bar (Platinum, Black / Black 2,
  HeartGold / SoulSilver), shown by an **"L Info"** tab on the bar. While the bar is shown, L is kept from the game
  (safe with the "L=A" button option); Y goes back to the game; L+R still swaps screens.
- HeartGold FR / SoulSilver FR (experimental, opt-in): move bar on the top screen, as on Platinum (names redrawn,
  type colours, PP, hold **L** for details, L+R shows the game's page). Outputs `crossover-x9` (HeartGold) and
  `barre-attaques` (SoulSilver); checked in wild battles. Default outputs unchanged (x7 `a558ec7e`, SoulSilver
  `13faa035`).
- App on small screens: the interface scale fits the screen (1366 × 768 at 125 / 150 % now usable), the card zone
  scrolls when a card does not fit, nothing is dropped in compact mode, the experimental confirmation box scales
  with the interface (whole label clickable), long file names are shortened in the middle (full name in a tooltip).
- App texts for the L+R route now describe the Platinum battle bar and the Gen 5 X menu, and say which battle
  kinds are untested.
- Tests: Gen 5 triple and rotation battles (current actor, colours, details, pointer safety), code-tested only.
- Compatibility database v2: `compat/compatibility-database.json` and `compat/compatibility-schema.json`
  (renamed), reports also record exploration and save / reload; contribution guide (`compat/CONTRIBUTING.md`),
  moderation rules (`compat/MODERATION.md`), public table with `python -B -m osc.community`.

## 2.1.0-rc.3 (experimental pre-release)

First published 2.1 build: it also contains the 2.1.0-rc.1 and 2.1.0-rc.2 changes below, which were never
published on their own.

- Platinum (experimental): battle bar on the top screen in the HGSS style, without transparency. Command menu with
  the game's own prompt and a 2×2 D-pad; move bar with the names redrawn in the ATTAQUE / FUITE lettering
  (recognised from their pixels with your ROM's own font and texts), type colours, PP, empty slots and CANCEL;
  hold **Y** for move details (power, accuracy, category, description in the game's font). Bag, party and target
  pages keep the full-screen swap. `OSC_GEN4_BAR=0` turns it off. Renegade Platinum and Platinum Redux get it too.
- Compatibility reports: `compat/COMPATIBILITY-DB.json` (internal results, community list), an issue form, and
  **Report compatibility** in the app (prepares a text to copy; nothing is sent).
- App: Platinum support points; captions no longer overlap at 150 %; the report window fits 1366 × 768 at 125 / 150 %.
- Unchanged byte for byte: HeartGold, SoulSilver, Black, Black 2, Blaze Black 2 Redux outputs.
- Limits: Platinum bar checked in wild battles only (trainer, double, switching, fainting not tested); Black /
  Black 2 triple and rotation battles not validated (code-tested only); romhacks checked to start only; any game
  or language whose battle data is not confirmed falls back to the plain L+R swap.

## 2.1.0-rc.2 (candidate, not published separately)

- Black / White, Black 2 / White 2: battle command menu redrawn on the top screen over the scene; move bar over the
  scene (names and PP from the game's own drawing, pills coloured by move type); hold **Y** for move details in the
  game's font and language, built from your ROM when converting.
- Type colours: OSC palette for 18 types + Stellar, chosen so that every pair stays distinct (checked side by side).
- Double battles: the bar and details follow the Pokémon that is choosing; target page and animations keep the
  game's screens.
- X menu and save screen of Black / Black 2 come to the top by themselves.
- Other languages and romhacks: battle data found from code signatures and confirmed before use; otherwise those
  extras are off and the rest still works.
- Romhacks whose ARM9 carries the SDK footer (Blaze Black 2 Redux) are accepted.
- App: honest support points for Black / Black 2 (triple and rotation battles not tested).
- Unchanged: HeartGold / SoulSilver and Platinum outputs (checked byte for byte).

## 2.1.0-rc.1

- Generic route for any DS ROM: HeartGold / SoulSilver in any language, L+R swap for every SDK game, battle
  auto-swap for Platinum, Black / White, Black 2 / White 2.
