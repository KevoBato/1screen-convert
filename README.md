# 1Screen Convert

Play Pokémon HeartGold / SoulSilver on **one screen**, with buttons only.

1Screen Convert takes **your own** Nintendo DS dump and writes a **new** `.nds` file in which everything
(field, menus, battles) is shown on a single screen. Your original file is never modified. It comes as a desktop
app (Windows and macOS) and a command-line tool (the engine's Python package is `osc`).

> **Status: public pre-release `2.0.0-rc.2`.** It works on the dumps listed below and has been played in
> emulators, but it has not been tested by many players yet. Keep a copy of your saves.

It builds on [1ScreenHGSS](#credits) by yabi4 (MIT), and adds exact-dump profiles, verified outputs, a GBA-style
compact menu layout, a 2×2 battle menu with a cursor, and a GUI.

## What it supports

OSC only converts **exact, known dumps**, recognised by their SHA-256. Anything else is refused with a clear
reason (other region, other revision, already converted, modified file…). This is deliberate: every output is
checked byte for byte against a known result.

| Game | Accepted dump (SHA-256) | Default output | Status |
|---|---|---|---|
| Pokémon HeartGold — **French** (`IPKF`) | `ee540ea4eff5268e8b7a85bc63db654c627dd82c25ebe921211870646b25356a` | `crossover-x7` | Partially supported: played on melonDS 1.1 and DeSmuME 0.9.13 (trainer battles, prompts, save/reload) |
| Pokémon SoulSilver — **French** (`IPGF`) | `bd224ab12e954c6469abcad66415a3dbeda68cebb14f66db4e29f4460f7502ca` | none | **Experimental** only, must be confirmed explicitly |

**English (US/EU) and other languages are not supported yet.** Adding a dump means writing and validating a new
profile (see `docs/fr/ENGINE.md`, "Ajouter un profil"); contributions and test reports are welcome.

What the default `crossover-x7` output changes:

- X menu in two text columns, GBA style;
- battle menu as a 2×2 grid (ATTAQUE, SAC, POKéMON, FUITE in the French game) with a triangle cursor;
- underlined Yes/No prompts;
- the bottom screen is still reachable: press **L+R together** to swap screens (Pokégear calls, touch-only screens).

Not tested yet: move learning, evolution, double battles, Safari Zone, Bug-Catching Contest and other special modes. See "Known limits".

## Quick start (Windows)

You need **Python 3.12** (python.org, with Tk) and **`ndspy` 4.2.0**. Nothing else is installed, and the app never
goes online.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -B -m osc.app
```

Then in 1Screen Convert: **Choose your ROM** (or drag and drop it), check what was recognised, pick the destination,
and press **Convert**. The 16 engine checks are shown one by one; the file is published only after the last one.

Or use a release package: unzip it in a personal folder, run `Diagnostic-1Screen-Convert.cmd`, then `1Screen-Convert.cmd`
(details in the package's `README.md`).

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

- **melonDS 1.1**: View → Screen sizing → **Top only**. Keep the normal screen order.
- **DeSmuME 0.9.13**: single-screen layout, top screen first.
- Map L and R: pressing both swaps screens when the game needs the bottom one.
- Save files keep the game's format. To keep your progress, copy your `.sav` next to the new ROM with the same
  name. **Back up your saves first.**

## Known limits

- Only the two French dumps above; everything else is refused.
- Tested on melonDS 1.1 and DeSmuME 0.9.13 under Windows. Not tested on real hardware or flashcarts.
- Not tested: move learning, evolution, double battles, Safari Zone, Bug-Catching Contest. Secondary battle
  menus (second Pokémon in doubles, Safari, Contest) keep a 3×2 drawing with 2×2 navigation.
- When the battle menu appears, the old menu can flash for 2 frames.
- Phone calls (Pokégear) are shown on the other screen: press L+R to read them.
- SoulSilver: experimental, no human playtest yet.
- macOS launcher prepared but never run on a Mac.
- Engine messages, code comments and the detailed docs (`docs/fr/`) are in French; the app is in English.

## Security

The code was audited before publication: no network access, no telemetry, no external program launched by the
app, no overwrite of existing files, no secrets, no ROM or game data in this repository. Details, scope and how to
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

## Credits

- **1ScreenHGSS** by yabi4 (MIT), version 0.3, commit `67b725ab7bf9a8b5b2475c6bc992f63119bef8c8`: the one-screen
  hook and patch this project builds on. Shipped unmodified in `third_party/1screenhgss/` and checked by hash.
- **ndspy** by RoadrunnerWMC (GPLv3+): ROM reading and writing (runtime dependency, not included).
- Research references used by 1ScreenHGSS: pret/pokeheartgold decompilation.

## License

Copyright (C) 2026 Rob.nvr. 1Screen Convert is free software under the **GNU GPL v3 or later**
(`GPL-3.0-or-later`), see [LICENSE](LICENSE). It comes with **no warranty**. Third-party components keep their
own licenses: [THIRD_PARTY.md](THIRD_PARTY.md).
