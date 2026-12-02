# Reporting compatibility

Thank you for testing 1Screen Convert with your games. Reports are **voluntary** and go through a public GitHub
issue. The app has no network access and no telemetry: it never sends anything by itself.

## How to report

1. Convert your own dump with 1Screen Convert and play the result (emulator or console).
2. In the app, open **Report compatibility** (left menu). It prepares a short text from public facts only:
   - game family and the 4-character game id (for example `CPUF`);
   - converter version and operating system name;
   - whether the conversion succeeded.
3. Open the *Compatibility report* form of the repository (the app shows and copies its link) and fill in what you
   actually tried. Leave anything you did not try as `untested`:
   - boot, exploration and menus;
   - single, double, triple and rotation battles;
   - save and reload;
   - for a romhack, its name and version.
4. Describe bugs in words: where in the game, what you pressed, what happened.

## Never include

- a ROM, a save file, a savestate, or a link to one;
- a file path, a user name, a computer name, an e-mail address, or a full log;
- screenshots that show personal information (desktop, file names).

Reports that contain any of these are hidden or edited by a maintainer.

## What happens next

Every community report starts as **UNVERIFIED**. A maintainer may then:

- reproduce it and move the result to the internal list (`compat/compatibility-database.json`, `source: internal`);
- keep it as a community entry (`source: community`) with the status the reporter observed. A community entry can
  be at most `GAMEPLAY_LIMITED`, `BATTLE_PASS`, `MENUS_PASS`, `BOOTS`, `CONVERTS`, `UNTESTED` or `BROKEN`, and is
  **never `VERIFIED`**;
- ask for more details, or close it as a duplicate.

## Statuses

| Status | Meaning |
|---|---|
| `UNTESTED` | nothing tried yet |
| `CONVERTS` | the converter produced a file |
| `BOOTS` | the converted game reaches its title or first screen |
| `MENUS_PASS` | menus work on one screen |
| `BATTLE_PASS` | at least one battle played to the end |
| `GAMEPLAY_LIMITED` | played for a while, with known gaps |
| `VERIFIED` | reproduced by the project (internal results only) |
| `BROKEN` | refused, does not start, or blocks play |

The public view of the database can be printed with `python -B -m osc.community` (a Markdown table). The
human-readable summary is [COMPATIBILITY.md](../COMPATIBILITY.md).
