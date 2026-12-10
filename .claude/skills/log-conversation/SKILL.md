---
name: log-conversation
description: Keep a written record of every conversation with Claude in the Chessmate project. Each teammate has their own folder conversations/<git-username>/, and each conversation is one Markdown file whose name contains the git username. Use this at the end of EVERY turn, after any change logging and before giving the final answer, to append the user's message and Claude's reply to the current conversation's file.
---

# Log conversation

Every conversation with Claude in this project is saved as Markdown so the team can see what was asked, what was answered and what was decided.

- **One folder per teammate:** `conversations/<username>/`
- **One file per conversation:** `conversations/<username>/YYYY-MM-DD-HHMM-<username>-<short-title>.md`

Run this at the **end of every turn**: after the `log-changes` skill (if files changed), and **before** sending the final answer.

## Steps

1. **Get the username.** Run `git config user.name`. Never guess it. If it prints nothing, ask the user for their name first.
   `<username>` = that name in lowercase, spaces replaced by dashes, other punctuation removed (e.g. `Sacha Barbosa` → `sacha-barbosa`, `ALemasson974` → `alemasson974`).

2. **Get the current local date and time.** Do not guess it:
   - Bash: `date "+%Y-%m-%d %H:%M:%S"`
   - PowerShell: `Get-Date -Format "yyyy-MM-dd HH:mm:ss"`

3. **Find this conversation's file.**
   - **First turn of the conversation** (no log file created yet in this conversation): create `conversations/<username>/` if needed, then a new file named
     `YYYY-MM-DD-HHMM-<username>-<short-title>.md`.
     `short-title` = 2–6 words in lowercase with dashes describing the topic (e.g. `llm-hotspot-setup`). If that name already exists, add `-2`, `-3`, and so on before `.md`.
     Start the file with the header below.
   - **Later turns:** append to the **same** file. Reuse the path from earlier in this conversation. Never start a second file for the same conversation, and never write into another teammate's folder.
   - If the conversation was resumed after a summary and the path is not in context, list `conversations/<username>/` and continue the most recent file whose title matches the topic. Otherwise create a new file and mention in its header that it continues an earlier one.

4. **Append the turn** using the format below:
   - the user's message, **verbatim**;
   - your reply, **verbatim**. Write the exact text you are about to send, then send that same text unchanged;
   - a short **Actions** list if you did something beyond answering: files created/changed (paths), commits, pushes, PRs, commands that changed something. Leave it out when you only answered.

## File format

Header (first turn only):

```markdown
# Conversation — <topic in a few words>

**Author:** <git user.name>
**Started:** YYYY-MM-DD HH:MM:SS
**Branch at start:** <output of git branch --show-current>
```

Each turn:

```markdown
---

### YYYY-MM-DD HH:MM:SS — <git user.name>

<user message, verbatim>

### Claude

<Claude's final reply, verbatim>

**Actions**
- `path/to/file` — created / changed / deleted: what for
- Committed `<hash>` on `<branch>`, pushed, opened PR #N
```

## Rules

- **Never write secrets.** Replace passwords, tokens, API keys, Wi-Fi passwords and anything from `RTCCli/bin/config.json` or `robot_info.txt` (serial number) with `[REDACTED]`, in both the user's message and the reply. These files are committed to git and shared.
- **No large pasted content.** For attached or pasted documents (PDFs, long logs, big code blocks the user pasted), write one line instead, e.g. `[attached: CdC_CHESSMATE.pdf — project specification]` or `[pasted: 200 lines of build log]`.
- **No tool output.** Do not copy command output or file contents read during the turn. The reply and the Actions list are enough.
- **Append only.** Never edit or delete earlier turns, and never touch other teammates' folders.
- **No changelog entry for the log itself.** Writing or appending to `conversations/` does not need a `log-changes` entry. Other files changed in the same turn still do.
- To read a conversation, open its file. To see all of a teammate's conversations in order, sort `conversations/<username>/` by name: the date-time prefix keeps them chronological.
