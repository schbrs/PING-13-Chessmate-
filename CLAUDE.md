# Chessmate

## Change logging (required)

After making ANY change to files in this project (create, edit, rename, delete), use the `log-changes` skill before ending your turn. It writes a new entry file to `changelog/` named `YYYY-MM-DD-HHMM-author-short-title.md`, recording the date, time, author (from `git config user.name`, never guessed), and what was added/changed/removed.

- One new file per entry. Never append to a shared log file, and never edit or delete existing entries.
- If `git config user.name` is empty, ask the user for their name first.

## Conversation logging (required)

At the end of EVERY turn, use the `log-conversation` skill before giving the final answer (after `log-changes` if files changed). It appends the user's message and Claude's reply, verbatim, to this conversation's file in `conversations/<username>/`, named `YYYY-MM-DD-HHMM-<username>-short-title.md` (`<username>` = `git config user.name`, lowercased, never guessed).

- One folder per teammate, one file per conversation. Append to the same file for the whole conversation.
- Never write secrets (passwords, tokens, Wi-Fi passwords, robot credentials or serial number): replace them with `[REDACTED]`.
- Writing to `conversations/` does not itself need a `log-changes` entry.
