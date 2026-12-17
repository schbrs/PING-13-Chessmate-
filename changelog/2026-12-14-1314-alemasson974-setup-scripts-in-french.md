## 2026-12-14 13:14:04 — Setup scripts in French, updated for the chess game

**Author:** ALemasson974

**Summary:** Both setup scripts now speak French, messages and comments, for the team. The Alienware script also shows the chess game's part: Stockfish has its own line in step 0, and the final message gives the chess commands. Both scripts state that a single Mistral Small 24B, loaded once, serves every role. If another model is passed as an argument, they say which config files to update.

**Changed**
- `laptop_chat/setup_alienware.sh`:
  - messages and comments in French;
  - new line "Stockfish (jeu d'échecs)" in step 0;
  - final message lists the chat and chess commands;
  - warning when the model differs from `mistral-small3.2:24b`.
- `laptop_chat/setup_windows.bat`:
  - messages and comments in French;
  - `chcp 65001` so accents display correctly in `cmd`;
  - the same model warning.
- `laptop_chat/TUTORIAL.md` — the expected end of the setup is now `Terminé.`.
