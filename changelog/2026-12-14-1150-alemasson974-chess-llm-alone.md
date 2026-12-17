## 2026-12-14 11:50:56 — Chess game with LLM comments, approach 1: the LLM alone

**Author:** ALemasson974

**Summary:** New branch `feature/chess-llm-alone` (from `feature/llm-mistral-small-laptop`). The team's chess game from branch `motor` now has Chessmate comment each of the player's moves and answer questions about the game, through two LLM roles that can use different models: commentator and conversation. In this approach the LLM only gets the position and the moves, no engine analysis. A benchmark of 30 positions scores the LLM against Stockfish 19, so a big model and a small one can be compared on quality, speed and GPU memory. Prepared for both the Alienware (Ubuntu) and Windows. Tested here without an LLM; not run yet with a real model.

**Added**
- `laptop_chat/chess_game/`:
  - `gui.py`, `__main__.py` — the game window from `motor`, plus a Chessmate panel with streamed comments and a question box. LLM calls run in a background thread.
  - `game.py` — game state and the Stockfish opponent from `motor`. It finds Stockfish on Windows and Linux.
  - `commentator.py` — the commentator and conversation roles, the prompts, and the JSON quiz for the benchmark.
  - `french.py` — moves and positions in French words, material, game phase.
  - `analysis.py` — Stockfish review of a move (evaluation, move quality as on lichess, good moves), used for the correct answers.
  - `score.py`, `bench.py`, `truth.py` — scoring, the benchmark with its Markdown report and GPU memory from `ollama ps`, and the correct answers.
  - `positions.json` — the 30-position test set.
  - `positions_truth.json` — Stockfish 19's answers at depth 18.
- `laptop_chat/chess_config.toml` — models and prompts of the two roles.
- `laptop_chat/run_chess.sh` — start the game or the benchmark on Ubuntu.
- `laptop_chat/setup_windows.bat`, `run_chess.bat`, `bench_chess.bat`, `requirements-chess.txt` — Windows install and start. Stockfish is copied from the `motor` branch into the git-ignored `chess_game/bin/`.
- `laptop_chat/tests/test_chess.py` — 14 tests (French descriptions, scoring, roles against a fake Ollama, the full benchmark, a real Stockfish analysis when Stockfish is installed).
- `laptop_chat/CHESS.md` — the two approaches, the two roles and their GPU memory, install on Ubuntu and Windows, how to run and read the benchmark.
- `.gitattributes` — `.bat` files keep Windows line endings and `.sh` files Linux ones, otherwise the scripts break.

**Changed**
- `laptop_chat/chessmate_chat/llm.py` — JSON answers (`fmt`), per-call options, `loaded_models()` (`/api/ps`), `unload()`.
- `laptop_chat/tests/conftest.py` — the fake Ollama also answers `/api/ps` and can choose its reply from the request.
- `laptop_chat/setup_alienware.sh`, `laptop_chat/requirements.txt` — install `python3-tk`, `stockfish` and `python-chess`.
- `laptop_chat/README.md` — link to `CHESS.md`.
- `.gitignore` — ignore `laptop_chat/chess_game/bin/` (local Stockfish, about 100 MB).
