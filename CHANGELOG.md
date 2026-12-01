# Changelog

## 2.1.0-rc.2 (candidate, not published)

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
