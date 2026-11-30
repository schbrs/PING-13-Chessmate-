# Chessmate

## Change logging (required)

After making ANY change to files in this project (create, edit, rename, delete), use the `log-changes` skill before ending your turn. It writes a new entry file to `changelog/` named `YYYY-MM-DD-HHMM-author-short-title.md`, recording the date, time, author (from `git config user.name`, never guessed), and what was added/changed/removed.

- One new file per entry. Never append to a shared log file, and never edit or delete existing entries.
- If `git config user.name` is empty, ask the user for their name first.
