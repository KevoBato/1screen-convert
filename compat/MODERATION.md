# Moderation rules for compatibility reports

These rules are for maintainers handling *Compatibility report* issues.

## Privacy first

- If a report or a comment contains a ROM, a save, a savestate, a download link to one, a file path, a user name,
  an e-mail address or a full log, **edit it out or hide the comment** before anything else, then tell the
  reporter why.
- Never ask a reporter for their ROM or save. Ask for the game id, the version and the steps instead.
- Never copy personal data into `compat/compatibility-database.json`. `python -B -m unittest tests.test_community`
  refuses entries that look like paths, e-mail addresses, MAC addresses or long serials.

## From an issue to the database

1. Check the report is complete: game family, game id, converter version, what was tried.
2. Add or update a `community` entry:
   - `evidence: user_report` (or `screenshot` when a clean screenshot is attached);
   - the status the reporter observed, **never `VERIFIED`** (the schema and the tests refuse it).
3. If a maintainer reproduces it, record the result as an `internal` entry with `evidence: emulator_session` or
   `maintainer_reproduced`. Only internal entries may be `VERIFIED`, and only when the maintainer played the
   reported parts.
4. Run the tests (`python -B -m unittest discover -s tests -t .`) before committing the database.
5. Keep `COMPATIBILITY.md` in line with the database for anything that changes the public summary.

## Labels

The form asks for the labels `compatibility` and `unverified`. GitHub only applies labels that exist in the
repository: create them once in the repository settings. Remove `unverified` when a maintainer reproduces the
report.

## Tone

Thank reporters, keep answers short, and do not promise a fix date. Romhacks that rewrote battle or menu code may
stay on the plain L+R swap: say so plainly rather than marking them broken.
