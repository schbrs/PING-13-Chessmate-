## 2026-11-30 10:07:12 — One file per changelog entry

**Author:** Sacha Barbosa

**Summary:** Switched change logging from a single shared CHANGELOG.md to one file per entry in `changelog/` to avoid merge conflicts, and added the author to every entry.

**Added**
- `changelog/2026-11-30-0948-sacha-barbosa-add-change-logging-skill.md` — the first log entry, moved from CHANGELOG.md into the new format.

**Changed**
- `.claude/skills/log-changes/SKILL.md` — entries now go in their own `changelog/YYYY-MM-DD-HHMM-author-short-title.md` file and include an `**Author:**` line taken from `git config user.name`.
- `CLAUDE.md` — describes the new one-file-per-entry system.

**Removed**
- `CHANGELOG.md` — replaced by the `changelog/` folder.
