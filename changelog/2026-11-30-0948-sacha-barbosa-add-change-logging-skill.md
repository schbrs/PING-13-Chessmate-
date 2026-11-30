## 2026-11-30 09:48:01 — Add change-logging skill

**Author:** Sacha Barbosa

**Summary:** Set up automatic change logging so every modification to the project is recorded with its date, time, and description.

**Added**
- `.claude/skills/log-changes/SKILL.md` — skill telling Claude how to log each change (get real timestamp, check `git status`, write a structured entry).
- `CLAUDE.md` — project instructions requiring the `log-changes` skill to run after every change.
- `CHANGELOG.md` — the original append-only change log.
