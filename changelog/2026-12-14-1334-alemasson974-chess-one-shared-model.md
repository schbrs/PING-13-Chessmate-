## 2026-12-14 13:34:30 — Chess: say clearly that one model serves both roles

**Author:** ALemasson974

**Summary:** The team chose a single Mistral Small 24B for the chess game. The config and docs suggested "two roles, each with its own model", which read as two 24B models (about 30 GB, which doesn't fit in 24 GB). They now say the two roles share one model, loaded once (~15 GB). The code doesn't change: giving a role another model is still possible, but it's presented as an optional test.

**Changed**
- `laptop_chat/chess_config.toml` — header comment: two roles, one model, loaded once.
- `laptop_chat/CHESS.md`:
  - section renamed "Two roles, one model";
  - memory table with the chosen setup first;
  - small-model examples removed from the main commands;
  - benchmark status updated.
- `laptop_chat/chess_game/bench.py` — the header gives the one-model commands first, and the multi-model options as optional.
- `laptop_chat/run_chess.sh`, `laptop_chat/run_chess.bat`, `laptop_chat/bench_chess.bat` — the example comments no longer suggest a small commentator.
