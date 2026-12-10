## 2026-12-03 15:26:21 — Add conversation logging skill

**Author:** ALemasson974

**Summary:** Added a skill that keeps a written record of every conversation with Claude, one folder per teammate and one Markdown file per conversation, so the team can see what was asked, answered and decided.

**Added**
- `.claude/skills/log-conversation/SKILL.md` — skill run at the end of every turn. It appends the user's message and Claude's reply (verbatim, plus a short list of actions taken) to `conversations/<username>/YYYY-MM-DD-HHMM-<username>-short-title.md`, where `<username>` comes from `git config user.name`. Secrets are replaced with `[REDACTED]`, and pasted documents and tool output are not copied.

**Changed**
- `CLAUDE.md` — new "Conversation logging (required)" section: run `log-conversation` at the end of every turn. Writing to `conversations/` does not itself need a changelog entry.
