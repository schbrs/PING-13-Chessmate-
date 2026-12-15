## 2026-12-14 14:29:54 — Chess game: Ubuntu only, Windows support removed

**Author:** ALemasson974

**Summary:** The chess pipeline must run on Ubuntu (the Alienware), not Windows. Removed the Windows scripts and code paths, switched the GUI to a font Ubuntu ships, and updated the docs.

**Changed**
- `laptop_chat/chess_game/game.py` — `find_stockfish()` now looks only at `STOCKFISH_PATH`, the PATH, `/usr/games/stockfish` and `/usr/local/bin/stockfish` (no more `chess_game/bin/*.exe`); simpler error message; unused `sys` and `HERE` removed.
- `laptop_chat/chess_game/gui.py` — the text uses "DejaVu Sans" (`UI_FONT`) instead of "Segoe UI", which doesn't exist on Ubuntu; the piece font only tries DejaVu Sans and Noto Sans Symbols 2.
- `laptop_chat/chess_game/truth.py` — `--stockfish` help text lists the Linux search order.
- `laptop_chat/setup_alienware.sh` — `fonts-dejavu-core` added to the apt packages.
- `laptop_chat/CHESS.md` — install section is Ubuntu only (with `STOCKFISH_PATH` for another build); Windows commands, file table entries and test notes removed.
- `laptop_chat/CHESS_REFERENCE.md` — Stockfish search order, data files and scripts tables updated without the Windows parts.
- `.gitattributes` — keeps only the LF rule for `*.sh`.
- `.gitignore` — `laptop_chat/chess_game/bin/` entry removed.

**Removed**
- `laptop_chat/setup_windows.bat`, `laptop_chat/run_chess.bat`, `laptop_chat/bench_chess.bat` — Windows install and launch scripts, no longer supported.
- `laptop_chat/requirements-chess.txt` — only used by the Windows setup; Ubuntu uses `requirements.txt`.
- local, git-ignored `laptop_chat/chess_game/bin/stockfish.exe` — Windows Stockfish copy.
