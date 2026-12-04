# 1Screen Convert — user guide

1Screen Convert turns **your own** Nintendo DS dump into a copy that plays on **one screen**. The original
file is never modified: the result is a new file. (Guide en français : `LISEZMOI.md`.)

> **Pre-release candidate 2.1.0-rc.6** (`OSC-V2-1-RC6`). Played in emulators, not yet tested by many players.
> Keep a copy of your saves.

## Supported games

| Level | ROMs | Result |
|---|---|---|
| Verified | Pokémon HeartGold (French), one exact dump; SoulSilver (French), experimental | Everything on the top screen, GBA-style menus, 2×2 battle menu |
| One-screen (`1screenhgss-generic`) | HeartGold / SoulSilver in any language, and romhacks built on them | Menus and battles on the top screen (1ScreenHGSS), experimental |
| L+R swap (`lr-swap`) | Any other DS game: Platinum, Black, Black 2, romhacks, non-Pokémon games | L+R shows the other screen. Platinum: battle bar on the top screen (commands, moves, hold **L** for details, "L Info" tab). Black/White, Black 2/White 2: battle menu and move bar on the top screen; bag, party and X menu come to the top. Experimental |

The app picks the best level automatically. Experimental outputs need the confirmation box. Unreadable files and
already converted ROMs are refused. Output details for the verified games: `COMPATIBILITE.md` (French).

What was really checked (melonDS 1.1): Platinum battle bar in **wild battles only** (trainer and double battles,
switching, fainting not tested); Black / Black 2 single battles, and double battles on Black 2; **triple and
rotation battles not validated** (code-tested only); **romhacks checked to start only**. Any other game, or a game
whose battle data is not confirmed (other languages, modified hacks), gets the **plain L+R swap** only. Full table:
`COMPATIBILITY.md` in the GitHub repository.

## Requirements

- Windows 10 or 11 (macOS: see below).
- **Python 3.12** with **`ndspy` 4.2.0** (`py -3.12 -m pip install ndspy==4.2.0`) and `tkinter` for the window
  (included in the python.org installer). None of this is bundled. Point to it with the `OSC_PYTHON` variable (full
  path to `python.exe`), or make it reachable as `py -3.12` or `python`.
- No Internet connection.

## Start (Windows)

1. Copy the `1Screen-Convert-V2` folder into a **personal** folder (for example Documents), not into
   `Program Files` or read-only media: the app writes its reports next to itself.
2. Double-click **`Diagnostic-1Screen-Convert.cmd`**. It checks the setup and leaves nothing behind. Every line should be `[OK]`.
3. Double-click **`1Screen-Convert.cmd`**. The 1Screen Convert window opens.

Nothing is installed; the Windows registry and `PATH` are not modified. The launcher never looks for programs in
the current folder and ignores the Microsoft Store "python" alias.

## Start (macOS, prepared but not yet tested on a Mac)

- Python **3.12 or later** from python.org (it includes Tk) and `python3 -m pip install ndspy==4.2.0`.
- First time only, in Terminal: `chmod +x` followed by the path of **`1Screen-Convert.command`** (the package contains
  no executable file). Then double-click it; if macOS blocks it: right-click (or Ctrl+click), then **Open**.
- **Open folder** and **Reports** copy the folder path (paste it in Finder with Cmd+Shift+G): the app never starts
  another program.
- Drag and drop is Windows-only: use **Choose your ROM**. Shortcuts: Cmd+O, Cmd+Enter.

## Converting

1. **Choose your ROM** (or drop it on the window). The app shows what it recognised: game, code, size, fingerprint.
2. If the game is not supported, the app says so and nothing else can be done.
3. Check the **Output** panel: destination folder (by default the ROM's folder) and file name (must end in `.nds`).
4. For an **experimental** output, tick the confirmation box. Without it, conversion does not start.
5. Press **Convert**. The 16 real engine checks are ticked one by one. Nothing is written until check 16.
6. At the end the file is re-read and its fingerprint compared with the reference.

## What the app guarantees

- Your original ROM is never opened for writing, and is re-checked before and after.
- No existing file is ever overwritten.
- On error or cancel, no final file is left and temporary files are removed.
- Your `.sav` files are never touched.
- A report is written for every attempt, without any full path.
- No setting can disable a check. No network access.

## Playing

- melonDS 1.1: View → Screen sizing → **Top only**. DeSmuME 0.9.13: single screen, top screen first.
- Map L and R: pressing **L+R** together swaps screens when the game needs the bottom one (Pokégear calls).
- To keep your progress, copy your `.sav` next to the new ROM with the same name. Back it up first.

## License, author and trademarks

- 1Screen Convert is free software under the **GNU GPL version 3 or later** (`GPL-3.0-or-later`), full text in
  `LICENCES/GPL-3.0.txt`, provided **without any warranty**. Copyright (C) 2026 Rob.nvr.
- Third-party: 1ScreenHGSS (MIT) and ndspy (GPLv3+), notices in `LICENCES/`.
- Independent fan project, **not affiliated with or endorsed by** Nintendo, The Pokémon Company, Game Freak or
  Creatures. No ROM is provided; use a dump of a cartridge you own.
