## 2026-12-14 14:20:09 — Remove the comments at the start of functions

**Author:** ALemasson974

**Summary:** At the team's request, the descriptions (docstrings) at the start of functions and methods were removed from the chess pipeline and the Ollama client. File and class descriptions are kept. The removed information is in `laptop_chat/CHESS_REFERENCE.md`, which documents every function. No code changed; the 40 tests still pass.

**Changed**
- `laptop_chat/chess_game/analysis.py` — `win_percent`, `score_cp`, `mate_in`, `side_better`.
- `laptop_chat/chess_game/commentator.py` — `position_context`, `comment`, `quiz`, `ask`.
- `laptop_chat/chess_game/facts.py` — `eval_words`.
- `laptop_chat/chess_game/french.py` — `move_words`, `pieces_text`, `moves_text`, `material`, `phase`.
- `laptop_chat/chess_game/game.py` — `play`, `find_stockfish`.
- `laptop_chat/chess_game/gui.py` — `prepare_llm`, `drain_llm_queue`.
- `laptop_chat/chess_game/score.py` — `norm`, `parse_move`, `wrong_pieces`.
- `laptop_chat/chess_game/truth.py` — `build`, `load`.
- `laptop_chat/chessmate_chat/llm.py` — `check_model`, `warmup`, `unload`, `loaded_models`, `stream`.
