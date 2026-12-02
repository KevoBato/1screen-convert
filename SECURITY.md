# Security

## Audit before publication (2026-11-29, updated for 2.1.0-rc.1; candidate 2.1.0-rc.2 reviewed 2026-12-01; CLOSURE-02 candidate 2.1.0-rc.3 reviewed and published 2026-12-02; candidate 2.1.0-rc.4 reviewed 2026-12-02)

The whole repository was reviewed before this pre-release (`2.1.0-rc.1`): an automated scan for secrets, sensitive
files and dangerous code patterns, then a manual review of every entry point. **Result: no vulnerability found,
nothing malicious, nothing that phones home.**

What the software does and does not do:

| Check | Result |
|---|---|
| Network access | **None.** No socket, HTTP, update check or telemetry anywhere in the app or the engine. A test fails if one appears. |
| Running other programs | **None from the app.** No `subprocess`, `eval` or `exec` in the application (enforced by tests). The only `subprocess` call is an optional `git` query in `osc/provenance.py`, used only when the engine folder is its own Git checkout, to put the commit in reports. On Windows, "Open folder" / "Report" use `os.startfile` on a folder or report the app itself produced. |
| Your original ROM | Opened **read-only**, re-hashed before and after conversion. Files over 512 MiB are refused. |
| Writing files | Only a **new** `.nds` file in the folder you choose, plus reports and preferences. File names are validated (no `..`, separators, reserved Windows names; must end in `.nds`); the output path must stay inside the chosen folder; an existing file is **never overwritten**; on error or cancel, partial and temporary files are removed. Save files (`.sav`) are never touched. |
| Untrusted input | Profiles are parsed with `tomllib`, preferences with `json`; no `pickle`, no `yaml`, no dynamic code. Level 1: a ROM is transformed only if its SHA-256 matches a known profile, and the output is published only if its SHA-256 matches the expected result. Levels 2-3 (no profile): experimental, confirmed explicitly; the conversion is done twice and must give identical bytes, and unreadable files are refused. |
| Secrets and personal data | None in the code or history. Reports contain file names and hashes, never absolute paths. |
| Launchers | `1Screen-Convert.cmd` calls Windows tools by absolute path (`%SystemRoot%\System32\…`), never searches the current folder, ignores the Microsoft Store `python` alias, and starts Python with `-B -I` (isolated mode). `1Screen-Convert.command` (macOS) looks for Python 3.12+ on `PATH` and also uses `-B -I`. Nothing is installed; registry and `PATH` are not modified. |
| Windows drag and drop | `osc/app/dnd_windows.py` uses `ctypes` to receive dropped file names (sized buffers, at most 16 files); dropped files are only inspected, never executed. |
| Dependencies | One: `ndspy==4.2.0` (PyPI, by RoadrunnerWMC, GPLv3+, published since 2019). Standard library otherwise. |
| Binary blobs | `third_party/1screenhgss/onescreen/payload/hook.bin` is the unmodified ARM hook from 1ScreenHGSS 0.3 (MIT), checked against `third_party/1screenhgss/MANIFEST.sha256` before every conversion. `osc/resident/pokegear_phone_swap/phone_swap.bin` is built from `phone_swap.s` in the same folder (see its `BUILD.md` and `MANIFEST.sha256`). Both only run **inside the emulated game**, never on your computer. |
| Code added to ROMs | Level 3 (`lr-swap`, `osc/universal/swap.py`) writes an ARM routine of 156 to 244 bytes (up to 1 KB is allowed), assembled in Python from named instructions, into the top of the DS's ITCM, and redirects the first instruction of the SDK interrupt handler to it. It reads the DS keypad register and, for Platinum, Black/White and Black 2/White 2, the game's table of loaded code modules and the bottom engine's display-control register; it only ever flips the DS screen-assignment bit. For Black/White and Black 2/White 2 it also applies 1ScreenHGSS's own in-place screen-choice edits (`onescreen.sites`: a literal and one instruction) to the bag and party code modules, which are then stored uncompressed. The unit tests execute this routine in a small ARM interpreter. Like the 1ScreenHGSS hook, it runs **inside the emulated game**, never on your computer. |
| Platinum battle bar (CLOSURE-02, experimental) | `osc/universal/gen4_wide.py` adds an ARM program of about 9 KB to the free top of the DS's ITCM (same interrupt hook as above) and data blocks after the battle code modules 14 and 21, which are then stored uncompressed. In the emulated game it reads the bottom screen's sprite table and graphics, and draws on the top screen's background layer 2 only after checking that the video memory it uses is empty; it restores the layer, palettes, windows and interrupt settings when leaving the battle menu. A hook on the game's keypad update translates the D-pad on the command menu. Disable with `OSC_GEN4_BAR=0`. Runs **inside the emulated game** only. |
| Compatibility reports | `osc/community.py` prepares a report from public facts (game family, title id, converter version, OS name); a filter refuses paths, e-mail addresses, MAC addresses and long hashes. The app only copies the text and the public form address to the clipboard: **no network, no browser launched** (a test fails if `webbrowser`, `urllib`, `socket` or `http` appear in the app). |
| ROMs and game data | **None** in this repository (`.nds`, saves, screenshots and archives are git-ignored). Tests use synthetic ROMs. |

Notes from the review (no action required):

- SHA-1 appears next to SHA-256 only to identify dumps (as in No-Intro lists), not for security.
- Development-only emulator test harnesses were left out of the public repository.

Limits: this review covers this repository at the published commit. It is not a guarantee of absence of bugs; the
GPL "no warranty" clause applies. Always keep a copy of your saves.

## Reporting a problem

If you find a security issue, please open a GitHub issue **without** attaching ROMs, saves or personal paths, or
use GitHub's private vulnerability reporting if it is enabled on the repository. Never send ROM files.
