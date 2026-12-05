# 1Screen Convert: play Pokémon DS games on one screen, on any emulator and any handheld

**Single-screen patcher for Nintendo DS Pokémon games and romhacks.** Play Pokémon **HeartGold, SoulSilver,
Platinum, Black, White, Black 2 and White 2**, and romhacks such as Renegade Platinum, Platinum Redux, Sacred Gold,
Storm Silver, HeartGold Generations, Blaze Black or Black 2 Redux, **on one screen with buttons only**: battle menu, moves and
menus come to the top screen by themselves, and L+R swaps screens when you need the other one.

The result is a **normal `.nds` file**, not an app: it plays in **any DS emulator** (DraStic, RetroArch with melonDS
or DeSmuME, melonDS) on **any device**: Windows, macOS, Linux, Android phones, and single-screen retro handhelds,
**including non-Android ones** (Miyoo, TrimUI, Anbernic Linux, Steam Deck…).

1Screen Convert takes **your own** DS dump and writes a **new** `.nds` file. Your original file is never modified.
It comes as a desktop app (Windows, macOS, Linux) and a command-line tool (the engine's Python package is `osc`).

**Why a converted ROM?** Companion apps such as [PokeDaisy](https://github.com/lidor30/pokedaisy) run the game
inside their own Android emulator and add an overlay. 1Screen Convert instead changes the game itself, once, on your
PC: you keep your favourite emulator, your device and your save, and it also works on romhacks and on handhelds
that do not run Android.

> **Status: experimental pre-release `2.1.0-rc.6`.** Played in emulators, not yet tested by many players. Keep a
> copy of your saves. What is checked, game by game: [COMPATIBILITY.md](COMPATIBILITY.md).

**At a glance** (details and exact scope in [COMPATIBILITY.md](COMPATIBILITY.md)):

| | Status in 2.1.0-rc.6 |
|---|---|
| HeartGold FR, SoulSilver FR | One screen; played in melonDS (SoulSilver experimental). New, experimental and opt-in: a **battle bar** (command page and moves, in the game's own bottom-screen style) on the top screen (HeartGold output `crossover-x9`, SoulSilver output `barre-attaques`), checked in wild battles only |
| Platinum FR | Battle bar on top: **wild battles checked**; trainer, double battles, switching, fainting **not tested** |
| Black FR, Black 2 FR | Battle menu, move bar, details: single battles checked (doubles checked on Black 2); **triple and rotation battles not validated** (code-tested only) |
| Romhacks | Converted; **only checked to start** (title, intro or first screen); battles not played |
| Any other DS game, or when a game's data is not recognised | **Fallback: plain L+R screen swap**, nothing redrawn |

It builds on [1ScreenHGSS](#credits) by yabi4 (MIT), and adds verified profiles, a GBA-style menu layout, a 2×2
battle menu, a generic route for any DS ROM, and a GUI.

## What it supports

Three levels, chosen automatically from the file you open:

| Level | Which ROMs | What you get | Status |
|---|---|---|---|
| **1. Verified conversion** | HeartGold **French** (exact dump `ee540ea4…`); SoulSilver French (exact dump `bd224ab1…`, experimental) | Everything on the top screen, GBA-style X menu, 2×2 battle menu with a cursor, underlined Yes/No. Output checked byte for byte against a known result | HeartGold FR: partially supported (played on melonDS 1.1 and DeSmuME 0.9.13) |
| **2. One-screen conversion (`1screenhgss-generic`)** | Any **HeartGold / SoulSilver** in any language (US, EU, JP…), and **romhacks built on them** that keep the original menu and battle code | The 1ScreenHGSS transformation: menus, battles and prompts on the top screen, L+R swaps | Experimental: works on the dumps we have; other languages and hacks need your reports |
| **3. L+R screen swap (`lr-swap`)** | **Any DS game** built with Nintendo's SDK: Platinum, Diamond/Pearl, Black, White, Black 2, White 2, their romhacks, and non-Pokémon games | Press **L+R** together to show the other screen on top, press again to come back. **Platinum**: in battle, an experimental bar on the top screen shows the commands and moves over the scene (names redrawn, type colours, PP, hold **L** for details, 2×2 D-pad); bag and party come to the top by themselves; name keyboards on top. **Black/White, Black 2/White 2**: battles stay on the top screen with a redrawn command menu and a move bar over the scene (type colours, hold **L** for move details), single and double battles; bag, party, X menu and save screen come to the top by themselves. L+R still swaps. Other games are otherwise unchanged | Experimental: checked in melonDS on French Platinum (wild battles), Black and Black 2; Blaze Black 2 Redux, Renegade Platinum and Platinum Redux start only; White and White 2 share the code but were not tried; triple and rotation battles not tested |

Levels 2 and 3 have no reference result for your exact file. Instead, the engine converts it twice and checks
both results are identical, then re-reads the output (header, game code, layer really present). DSi-enhanced
games (Black, Black 2…) are produced for **DS mode**.

How the battle auto-swap works: a small program hooked to the game's interrupt handler reads which code modules
(overlays) the game has loaded. While a battle is running and its bottom screen shows a menu, the bottom screen is
shown on top; during attack animations and messages, the battle scene comes back. L+R toggles on top of that.
Outside battle, Platinum already shows its party, summary and bag on the top screen. Black/White and Black 2/White 2
put their bag and party lists on the bottom screen: like 1ScreenHGSS, the converter rewrites, inside those two code
modules, the instruction that picks the bottom screen, so the game shows them on top itself (the summary pages are
already on top). Their X menu and save screen are drawn on the bottom screen: while they are open (the field is
loaded without the C-Gear), the bottom screen is shown on top.

Black/White and Black 2/White 2 battles: the command menu is redrawn on the top screen over the scene, slightly
transparent; the move page becomes a bar over the scene (names and PP copied from what the game draws, pills
coloured by move type), and holding **L** shows the move's details (power, accuracy, category, description) in the
game's own font and language, read from your ROM when converting. Nothing from the game is shipped with this tool.
In double battles, the bar follows the Pokémon that is choosing; the target page keeps the game's screen.

Each game's battle bars follow the look of that game's own bottom screen, redrawn by 1Screen Convert with simple
shapes and measured colours (nothing from the game is copied into this tool): dark hexagonal plates for Black /
White and Black 2 / White 2, raised cream-labelled keys on green for Platinum, two-tone keys and white-and-beige
move cards on cream for the experimental HeartGold / SoulSilver outputs. The chosen key or move is marked with
brackets, as in the games.

What the verified HeartGold FR output (`crossover-x7`) changes:

- X menu in two text columns, GBA style;
- battle menu as a 2×2 grid (ATTAQUE, SAC, POKéMON, FUITE in the French game) with a triangle cursor;
- underlined Yes/No prompts;
- the bottom screen is still reachable: press **L+R together** to swap screens (Pokégear calls, touch-only screens).

## Where does it work?

1Screen Convert is a **PC tool** (Windows, macOS, Linux). It runs once on your computer and writes a normal `.nds`
file. That file then plays **anywhere a DS emulator runs**: PC, Android phones, Anbernic, Retroid, Miyoo, TrimUI,
AYN Odin, Steam Deck… There is no APK and no PortMaster port: you convert on a PC, then copy the new `.nds` (and
your `.sav`, renamed to match) to your device.

On the device, choose a layout that shows **only the top screen**, and map **L** and **R** (pressing both swaps
screens when the game needs the bottom one):

| Emulator | Setting |
|---|---|
| melonDS 1.1 (PC) | View → Screen sizing → **Top only**; keep the normal screen order |
| DeSmuME 0.9.13 (PC) | single-screen layout, top screen first |
| RetroArch, melonDS DS / melonDS / DeSmuME cores | Core options → Screen layout → **Top only** |
| DraStic (Android, handhelds) | Screen options → a **single-screen** layout showing the top screen |
| melonDS Android | Screen layout → **top screen only** |

Tested so far on melonDS 1.1 and DeSmuME 0.9.13 on PC only. The other emulators above are expected to work (the
output is an ordinary DS ROM) but were not tried yet: please [report your game](#report-your-game).

## Quick start (Windows)

**This fork:** the portable folder has a `1Screen-Convert.exe`. Double-click it: no Python to install. It opens the
launcher-style window (Team Rocket theme, `--interface lanceur`); the older windows stay available with
`--interface romconvert`, `moderne` or `classique`. To build that folder yourself (Windows, Python 3.12 with
`ndspy==4.2.0` and `pyinstaller`):

```powershell
py -3.12 -B portable\construire_exe.py dist
```

**Easiest, nothing to install:** download `1Screen-Convert-<version>-windows.exe` from the
[releases page](https://github.com/rob-nrv/1screen-convert/releases) (when it is offered for that version) and
double-click it. It carries its own Python and `ndspy`, and never goes online.

**Or with your own Python:** you need **Python 3.12 or later** (python.org, with Tk) and **`ndspy` 4.2.0**.
Nothing else is installed, and the app never goes online.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -B -m osc.app
```

Then in 1Screen Convert: **Choose your ROM** (or drag and drop it), check what was recognised, pick the destination,
and press **Convert**. The 16 engine checks are shown one by one; the file is published only after the last one.

Or use a release package: unzip it in a personal folder, run `Diagnostic-1Screen-Convert.cmd`, then `1Screen-Convert.cmd`
(details in the package's `README.md`). If a window shows an error, it now stays open so you can read it.

**Troubleshooting**

| Message | What to do |
|---|---|
| `Python 3.12 or later was not found` | Install Python from python.org (3.12, 3.13…), or use the standalone `.exe` |
| `Missing dependency: ndspy 4.2.0` | Copy the command shown under the message (`"…python.exe" -m pip install ndspy==4.2.0`), run it in a terminal, then start again |
| `Conversion failed` with *Details* | Click **Report compatibility**: the details (error code, no file path) are already in the text to paste |
| HeartGold / SoulSilver not in French fails | Press **Convert with L+R swap** on the failure screen |

### Linux and Steam Deck (prepared, not yet tested)

Install Python 3.12+ with Tk (`python3-tk` on Debian/Ubuntu, `tk` on Arch / SteamOS desktop mode) and
`python3 -m pip install --user ndspy==4.2.0`. In the release package run `chmod +x 1Screen-Convert.sh` once, then
`./1Screen-Convert.sh` (or `./1Screen-Convert.sh --diagnostic`). From source: `python3 -B -m osc.app`.

### macOS (prepared, not yet tested on a real Mac)

Install Python 3.12+ from python.org (it includes Tk), then `python3 -m pip install ndspy==4.2.0`. In the release
package, run `chmod +x 1Screen-Convert.command` once, then double-click it (right-click → Open if macOS blocks it).
From source: `python3 -B -m osc.app`. Drag and drop is Windows-only; use the **Choose** button.

### Command line

```powershell
.venv\Scripts\python.exe -B -m osc check <your-rom.nds>
.venv\Scripts\python.exe -B -m osc convert <your-rom.nds> -o out\heartgold-x7.nds
```

Exit codes: `0` success, `2` refused, `3` engine failure. Outputs go to `out\`, reports (JSON + text, no absolute
paths) to `reports\`. An existing file is never overwritten.

## Playing

- Emulator settings: see [Where does it work?](#where-does-it-work).
- Map L and R: pressing both swaps screens when the game needs the bottom one.
- The battle buttons follow your game's language (FIGHT / BAG / POKéMON / RUN in English; Spanish, German,
  Italian and French too; Japanese and Korean games get English labels).
- Save files keep the game's format. To keep your progress, copy your `.sav` next to the new ROM with the same
  name. **Back up your saves first.**

## Known limits

- Level 3 (`lr-swap`) does not redraw anything: outside the battle auto-swap above, when a game needs the bottom
  screen (menus, touch controls), press L+R. Touch-only screens still need a touch screen.
- Auto-swap and Gen 5 battle screens: checked on French Platinum, Black and Black 2 (single and double battles,
  bag, party, X menu, save screen). Not tested: triple and rotation battles, your Pokémon fainting in a double
  battle, losing, long play. Other languages and romhacks: the move details and type colours turn on only when the
  game's battle data is found; otherwise the move bar keeps the game's badge colours. If a game is not recognised
  at all, you simply get plain L+R. The C-Gear stays on the bottom screen (L+R).
- Platinum battle bar (experimental): checked on French Platinum in wild battles only. Trainer battles, double
  battles, switching Pokémon, fainting and losing were not reached. Bag, party and target pages use the full-screen
  swap. A move name the bar does not recognise keeps the game's own pixels. `OSC_GEN4_BAR=0` turns the bar off.
- HeartGold / SoulSilver battle bar (experimental outputs `crossover-x9` and `barre-attaques`, French dumps only:
  command page drawn over the x7 menu, then the move bar): checked in wild battles in melonDS. On arriving at the
  command menu, the first D-pad press is sometimes ignored, as on the x7 output itself. Trainer and double battles,
  fainting and capture with the bar not tested; not tried on DeSmuME. Its code lives at the top of the game's main memory arena (the default x7 output is unchanged); wireless
  play, the Pokéwalker and trades were not tested with it, so use the default output for those.
- Romhacks (Renegade Platinum, Platinum Redux, Blaze Black 2 Redux, Sacred Gold, Storm Silver…): converted and
  checked to start only; no battle was played. Moon Black 2 converts since 2.1.0-rc.5 (not played).
- Level 2 may fail on romhacks that rewrote the menu or battle code; the app then offers level 3.
- Tested on melonDS 1.1 (and DeSmuME 0.9.13 for HeartGold FR) under Windows. Not tested on real hardware or
  flashcarts.
- HeartGold FR verified output: move learning, evolution, double battles, Safari Zone, Bug-Catching Contest not
  tested; the old battle menu can flash for 2 frames; Pokégear calls are on the other screen (L+R).
- SoulSilver FR: experimental, no human playtest yet.
- macOS launcher prepared but never run on a Mac.
- Engine messages, code comments and the detailed docs (`docs/fr/`) are in French; the app is in English.

## Report your game

In the app, **Report compatibility** (left menu) prepares a short text from public facts only (game family,
4-character game id, converter version, operating system). Copy it into the *Compatibility report* issue form of
this repository. The app sends nothing itself. Never attach a ROM, a save or a file path. How reports are handled:
[compat/CONTRIBUTING.md](compat/CONTRIBUTING.md).

## Security

The code was audited before publication: no network access, no telemetry, no external program launched by the
app, no overwrite of existing files, no secrets, no ROM or game data in this repository. The code added to ROMs
runs only inside the emulated game. Details, scope and how to
report a problem: [SECURITY.md](SECURITY.md).

## Tests

```powershell
.venv\Scripts\python.exe -B -m unittest discover -s tests -t .
```

The suite uses synthetic ROMs only (no game data).

## Legal

- **No ROMs are provided** and none are downloaded. Use a dump of a cartridge you own.
- This is an independent fan project, **not affiliated with or endorsed by** Nintendo, The Pokémon Company,
  Game Freak or Creatures. Game names are used only to describe compatibility. Pokémon and all related names are
  trademarks of their respective owners.

## How it was made

This project was built with heavy help from an AI coding assistant (Claude, by Anthropic). Every change goes
through the automated test suite (synthetic ROMs, more than 1,300 tests) and the main games were played in emulators
before release; the scope of what was really checked is written down in [COMPATIBILITY.md](COMPATIBILITY.md). Bug
reports and code reviews are welcome.

## Credits

- **1ScreenHGSS** by yabi4 (MIT), version 0.3, commit `67b725ab7bf9a8b5b2475c6bc992f63119bef8c8`: the one-screen
  hook and patch this project builds on. Shipped unmodified in `third_party/1screenhgss/` and checked by hash.
- **ndspy** by RoadrunnerWMC (GPLv3+): ROM reading and writing (runtime dependency, not included).
- Research references used by 1ScreenHGSS: pret/pokeheartgold decompilation.

## License

Copyright (C) 2026 Rob.nvr. 1Screen Convert is free software under the **GNU GPL v3 or later**
(`GPL-3.0-or-later`), see [LICENSE](LICENSE). It comes with **no warranty**. Third-party components keep their
own licenses: [THIRD_PARTY.md](THIRD_PARTY.md).
