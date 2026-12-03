# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Rob.nvr
"""Compatibility reports and the local compatibility database (no network, no ROM collected).

A report describes what a user tested with a converted game. It is built only from public facts (game family,
public title id, region, converter version, operating system name) plus what the user ticks; it never contains
a ROM, a save, a file path, a machine identifier, a user name or a log. Nothing is sent: the application shows
the text, the user may copy it and open the public issue form themselves.

Database (`compat/compatibility-database.json`, schema `compat/compatibility-schema.json`, version 2) keeps INTERNAL results (tested by the project, may be
VERIFIED) apart from COMMUNITY reports (never VERIFIED automatically: a maintainer has to reproduce them).
"""
from __future__ import annotations

import json
import pathlib
import platform
import re

SCHEMA_VERSION = 2
STATUSES = ("UNTESTED", "CONVERTS", "BOOTS", "MENUS_PASS", "BATTLE_PASS", "GAMEPLAY_LIMITED", "VERIFIED", "BROKEN")
SOURCES = ("internal", "community")
EVIDENCE = ("none", "user_report", "screenshot", "emulator_session", "maintainer_reproduced")
BATTLE_KINDS = ("single", "double", "triple", "rotation")
CHECKS = ("converts", "boots", "exploration", "menus", "save")     # one value of CHECK_VALUES each
CHECK_VALUES = ("untested", "pass", "fail", "partial")
ISSUE_FORM_URL = "https://github.com/rob-nrv/1screen-convert/issues/new?template=compatibility.yml"
DB_PATH = pathlib.Path(__file__).resolve().parent.parent / "compat" / "compatibility-database.json"

ENTRY_FIELDS = {
    "id": str, "source": str, "status": str, "evidence": str, "family": str, "title_id": str, "region": str,
    "romhack": str, "romhack_version": str, "converter_version": str, "os": str, "emulator": str,
    "converts": str, "boots": str, "exploration": str, "menus": str, "battles": dict, "save": str, "bugs": list,
    "date": str, "notes": str,
}
REQUIRED = ("id", "source", "status", "family", "title_id", "converter_version", "date")

# anything that looks like a path, a mail address, a user folder, a MAC address or a long hex blob
_PRIVATE = (
    re.compile(r"[A-Za-z]:[\\/]"),                      # C:\ or D:/
    re.compile(r"(^|\s)(/|~/)[\w.-]+/"),                 # /home/... ~/...
    re.compile(r"\\\\[\w.-]+\\"),                       # \\server\share
    re.compile(r"(?i)\b(users|home|documents and settings)[\\/]"),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),             # e-mail
    re.compile(r"(?i)\b([0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b"),   # MAC address
    re.compile(r"(?i)\b[0-9a-f]{33,}\b"),                # long hashes / serials
)


class ReportError(ValueError):
    """An entry or a report is not acceptable (missing field, bad value, private data)."""


def find_private(text: str) -> str | None:
    """The first private-looking fragment of `text`, or None."""
    for rx in _PRIVATE:
        m = rx.search(text or "")
        if m:
            return m.group(0)
    return None


def validate_entry(entry: dict) -> dict:
    """Check one database entry; returns it unchanged, raises ReportError otherwise."""
    if not isinstance(entry, dict):
        raise ReportError("entry is not an object")
    for key in REQUIRED:
        if not entry.get(key):
            raise ReportError(f"missing field: {key}")
    for key, value in entry.items():
        if key not in ENTRY_FIELDS:
            raise ReportError(f"unknown field: {key}")
        if not isinstance(value, ENTRY_FIELDS[key]):
            raise ReportError(f"field {key} has the wrong type")
        texts = [value] if isinstance(value, str) else (value if isinstance(value, list) else list(value.values()))
        for t in texts:
            if isinstance(t, str) and find_private(t):
                raise ReportError(f"field {key} looks private: {find_private(t)!r}")
    if entry["source"] not in SOURCES:
        raise ReportError("source must be internal or community")
    if entry["status"] not in STATUSES:
        raise ReportError(f"unknown status: {entry['status']}")
    if entry.get("evidence", "none") not in EVIDENCE:
        raise ReportError("unknown evidence level")
    if entry["source"] == "community" and entry["status"] == "VERIFIED":
        raise ReportError("a community report is never VERIFIED automatically (a maintainer must reproduce it)")
    for key in CHECKS:
        if key in entry and entry[key] not in CHECK_VALUES:
            raise ReportError(f"{key} must be one of {CHECK_VALUES}")
    for kind, value in entry.get("battles", {}).items():
        if kind not in BATTLE_KINDS or value not in CHECK_VALUES:
            raise ReportError(f"battles.{kind} is not valid")
    return entry


def load_db(path: pathlib.Path = DB_PATH) -> dict:
    """Read and validate the database file."""
    data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ReportError("unsupported schema version")
    seen = set()
    for part in SOURCES:
        for entry in data.get(part, []):
            validate_entry(entry)
            if entry["source"] != part:
                raise ReportError(f"entry {entry['id']} is in the {part} list but says {entry['source']}")
            if entry["id"] in seen:
                raise ReportError(f"duplicate id: {entry['id']}")
            seen.add(entry["id"])
    return data


def lookup(data: dict, title_id: str, romhack: str = "") -> list:
    """Entries for a public title id (internal first), optionally restricted to a romhack name."""
    out = [e for part in SOURCES for e in data.get(part, [])
           if e["title_id"] == title_id and (not romhack or e.get("romhack", "") == romhack)]
    return out


FAMILY_BY_CODE = {"CPU": "Platinum", "ADA": "Diamond/Pearl", "APA": "Diamond/Pearl", "IPK": "HeartGold/SoulSilver",
                  "IPG": "HeartGold/SoulSilver", "IRB": "Black/White", "IRA": "Black/White",
                  "IRE": "Black 2/White 2", "IRD": "Black 2/White 2"}


def family_of(title_id: str, fallback: str = "unknown") -> str:
    """Family name from the public title id (first three characters), or `fallback`."""
    return FAMILY_BY_CODE.get((title_id or "")[:3], fallback)


def os_name() -> str:
    """Operating system family and release only (no host name, no build number)."""
    return f"{platform.system()} {platform.release()}".strip() or "unknown"


def draft_report(inspection=None, result=None, converter_version: str = "", family: str | None = None,
                 romhack: str = "", romhack_version: str = "") -> dict:
    """A community report draft from what the application knows; checks the user did not run stay `untested`."""
    ok = result is not None and bool(getattr(result, "ok", False))
    entry = {
        "source": "community",
        "status": "CONVERTS" if ok else "UNTESTED",
        "evidence": "user_report",
        "family": family or family_of(getattr(inspection, "game_code", ""),
                                      getattr(inspection, "game", None) or "unknown"),
        "title_id": getattr(inspection, "game_code", "") or "unknown",
        "region": getattr(inspection, "region", "") or "",
        "romhack": romhack,
        "romhack_version": romhack_version,
        "converter_version": converter_version,
        "os": os_name(),
        "emulator": "",
        "converts": "pass" if ok else ("fail" if result is not None else "untested"),
        "boots": "untested",
        "exploration": "untested",
        "menus": "untested",
        "battles": {k: "untested" for k in BATTLE_KINDS},
        "save": "untested",
        "bugs": [],
    }
    if result is not None and not ok:                                    # rc.5: the error code helps remote support
        code, detail = str(getattr(result, "code", "") or ""), str(getattr(result, "detail", "") or "")
        if code:
            entry["bugs"].append(f"Conversion error {code}" + (f": {detail}" if detail else ""))
    for key, value in list(entry.items()):
        if isinstance(value, str) and find_private(value):
            entry[key] = ""                                              # never let a private fragment through
    entry["bugs"] = [b for b in entry["bugs"] if not find_private(b)]
    return entry


def issue_text(entry: dict) -> str:
    """Plain text for the public issue form (the user copies it; nothing is sent by the application)."""
    battles = ", ".join(f"{k}: {v}" for k, v in entry.get("battles", {}).items())
    lines = [
        "### Compatibility report (1Screen Convert)",
        f"- Game family: {entry.get('family', '')}",
        f"- Public title id: {entry.get('title_id', '')} {entry.get('region', '')}".rstrip(),
        f"- Romhack: {entry.get('romhack') or 'none'} {entry.get('romhack_version', '')}".rstrip(),
        f"- Converter version: {entry.get('converter_version', '')}",
        f"- Operating system: {entry.get('os', '')}",
        f"- Emulator / console: {entry.get('emulator') or '(fill in)'}",
        f"- Conversion: {entry.get('converts', 'untested')}",
        f"- Boots: {entry.get('boots', 'untested')}",
        f"- Exploration: {entry.get('exploration', 'untested')}",
        f"- Menus: {entry.get('menus', 'untested')}",
        f"- Battles: {battles}",
        f"- Save and reload: {entry.get('save', 'untested')}",
        "- Bugs seen: " + ("; ".join(entry["bugs"]) if entry.get("bugs")
                           else "(describe, no file paths, no save files, no ROM)"),
        "",
        "Status suggested by the reporter: " + entry.get("status", "UNTESTED"),
        "No ROM, save, path or personal data is included. This report stays UNVERIFIED until reproduced.",
    ]
    text = "\n".join(lines)
    leak = find_private(text)
    if leak:
        raise ReportError(f"report contains private data: {leak!r}")
    return text


def table_markdown(data: dict) -> str:
    """Public, read-only view of the database as a Markdown table (internal results first, then community reports)."""
    head = ["| Source | Game | Romhack | Status | Converts | Boots | Exploration | Menus | Single | Double | Triple "
            "| Rotation | Save | Version |", "|" + "---|" * 14]
    rows = []
    for part in SOURCES:
        for e in data.get(part, []):
            b = e.get("battles", {})
            hack = (e.get("romhack", "") + " " + e.get("romhack_version", "")).strip() or "-"
            rows.append(f"| {part} | {e['family']} ({e['title_id']}) | {hack} | {e['status']} | "
                        + " | ".join(e.get(k, "untested") for k in ("converts", "boots", "exploration", "menus"))
                        + " | " + " | ".join(b.get(k, "untested") for k in BATTLE_KINDS)
                        + f" | {e.get('save', 'untested')} | {e['converter_version']} |")
    return "\n".join(head + rows) + "\n"


if __name__ == "__main__":                                                # python -B -m osc.community
    print(table_markdown(load_db()), end="")
