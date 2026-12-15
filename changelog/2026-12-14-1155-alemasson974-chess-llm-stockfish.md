## 2026-12-14 11:55:00 — Chess game with LLM comments, approach 2: Stockfish facts

**Author:** ALemasson974

**Summary:** New branch `feature/chess-llm-stockfish` (from `feature/chess-llm-alone`). The commentator gets a second mode, `stockfish`. A second Stockfish process analyses each of the player's moves, and the LLM receives that analysis as French facts: move quality, evaluation before and after, the better move, the opponent's best reply, material and game phase. It then only has to put the engine's facts into words. The first mode, `alone`, is kept, so one benchmark run compares both approaches, and both models, on the same 30 positions. Tested here with live analysis and a fake LLM; not run yet with a real model.

**Added**
- `laptop_chat/chess_game/facts.py` — the Stockfish review written as short French facts ("Le meilleur coup était : pion de g7 en g6.").
- `laptop_chat/tests/test_chess_stockfish.py` — 6 tests:
  - evaluation in words;
  - facts for a blunder, a good move and a stalemate;
  - the analysis runs once for both the comment and the quiz;
  - a live analysis with the real Stockfish;
  - the benchmark runs both modes.

**Changed**
- `laptop_chat/chess_game/commentator.py` — new mode `stockfish`, which receives a review function: live Stockfish in the game, the stored analysis in the benchmark.
- `laptop_chat/chess_game/__main__.py` — `--mode alone|stockfish` (default `stockfish`). In `stockfish` mode a second Stockfish is started for the analysis, so the opponent's moves are never delayed.
- `laptop_chat/chess_game/gui.py` — an analysis error is shown in the Chessmate panel instead of being lost.
- `laptop_chat/chess_game/bench.py` — runs `alone` and `stockfish` by default. In `stockfish` mode it uses the analysis stored in `positions_truth.json`.
- `laptop_chat/chess_config.toml` — new `[analysis] depth = 14`.
- `laptop_chat/CHESS.md` — describes the second approach, the facts given to the LLM, the `--mode` option and the two-mode benchmark.
