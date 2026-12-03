# Changelog

## 2.1.0-rc.5 (candidate, not published)

- Battle command menu drawn by 1Screen Convert (Platinum, Black / White, Black 2 / White 2) now speaks the ROM's
  language instead of always French: FIGHT / BAG / POKéMON / RUN (English, and any non-French, non-Spanish,
  non-German, non-Italian ROM, including romhacks built on a US ROM), LUCHAR / MOCHILA / POKéMON / HUIR,
  KAMPF / BEUTEL / POKéMON / FLUCHT, LOTTA / STRUMENTI / POKéMON / FUGA; French unchanged (ATTAQUE / SAC /
  POKéMON / FUITE). The language is the last letter of the game code. French outputs are byte-identical.

## 2.1.0-rc.4 (candidate, not published)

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
