# Third-party components

1Screen Convert's own code (the `osc` engine and the app) is licensed under **GPL-3.0-or-later**, Copyright (C) 2026 Rob.nvr:
see `LICENSE`. The components below keep their own licenses.

| Component | Version | License | Use |
|---|---|---|---|
| 1ScreenHGSS (yabi4) | 0.3, commit `67b725ab` (HeartGold and SoulSilver, `soulsilver` theme included) | MIT | Unmodified copy in `third_party/1screenhgss/` (MIT notice kept, GPLv3-compatible). Some variants patch the payload in memory, for the duration of one conversion, before injection (`hgss_code.py`, `hgss_hook.py`); the copy on disk is never modified |
| ndspy (RoadrunnerWMC) | 4.2.0 | GPLv3 or later | Runtime dependency, not included in this repository |

Any distributed build of OSC must come with its corresponding source code (GPLv3, section 6).
A build that bundles `ndspy` or Python must include their license notices.

No ROM, save file, screenshot or data extracted from a game is part of this repository.
