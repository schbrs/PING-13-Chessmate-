---
name: log-changes
description: Record every change made to the Chessmate project as a new entry file in the changelog/ folder, with the date, time, author, and a description of what was added, modified, or removed. Use this after ANY file in the project is created, edited, renamed, or deleted (code, config, docs, assets) before ending the turn.
---

# Log changes

Every change made to this project is recorded as **its own new file** in the `changelog/` folder at the repository root. One file per entry means two people logging changes on different branches never edit the same file, so entries can't cause merge conflicts.

Run this after finishing a set of edits, **before** giving your final answer to the user.

## Steps

1. **Get the current local date and time.** Do not guess it. Run a command:
   - Bash: `date "+%Y-%m-%d %H:%M:%S"`
   - PowerShell: `Get-Date -Format "yyyy-MM-dd HH:mm:ss"`

2. **Get the author.** Run `git config user.name`. Never guess the name. If the command prints nothing, stop and ask the user for their name before writing the entry.

3. **List what changed.** Use `git status --short` (and `git diff --stat` if helpful) so every touched file is accounted for, including deleted or renamed files.

4. **Create a new file** in `changelog/` (create the folder if it doesn't exist) named:

   ```
   YYYY-MM-DD-HHMM-author-short-title.md
   ```

   - `author`: the git user.name in lowercase, spaces replaced by dashes, other punctuation removed (e.g. `Sacha Barbosa` → `sacha-barbosa`).
   - `short-title`: 2–6 words in lowercase with dashes (e.g. `add-en-passant-validation`).
   - Example: `changelog/2026-11-30-0948-sacha-barbosa-add-change-logging-skill.md`
   - If a file with that name already exists, add `-2`, `-3`, and so on before `.md`.

5. **Write the entry** using this exact format:

   ```markdown
   ## YYYY-MM-DD HH:MM:SS — <short title of the change>

   **Author:** <git user.name>

   **Summary:** <one or two sentences on what was done and why>

   **Added**
   - `path/to/new_file` — what it is / what it does

   **Changed**
   - `path/to/file` — what was modified

   **Removed**
   - `path/to/file` — what was deleted and why
   ```

   - Leave out any of the Added / Changed / Removed sections that are empty.
   - Describe *what* the change does for the project (e.g. "added en passant move validation"), not just "edited file".
   - One entry per task or user request. If several edits belong to the same request, group them in one entry.

## Rules

- Do not list the changelog entry file itself in the entry.
- Never edit, rename, or delete existing entry files. The log is append-only.
- To read the history in order, sort the files in `changelog/` by name. The date-time prefix keeps them chronological.
