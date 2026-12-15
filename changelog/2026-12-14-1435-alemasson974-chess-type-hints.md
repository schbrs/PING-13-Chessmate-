## 2026-12-14 14:35:39 — Type hints on every chess function

**Author:** ALemasson974

**Summary:** Every function of the chess game and of the Ollama client now shows the type of each parameter and of its return value, written as Python type hints in the signature (e.g. `def move_words(board: chess.Board, move: chess.Move) -> str:`), so readers no longer have to guess them. Also removed the last Windows-only font.

**Changed**
- `laptop_chat/chess_game/analysis.py`, `facts.py`, `french.py`, `game.py`, `score.py`, `truth.py`, `bench.py`, `__main__.py`, `commentator.py`, `gui.py` — parameter and return types on every function and method; types on the non-obvious attributes (`Game.history`, `Commentator._cache`, `ChessApp.llm_queue`, `future`, `selected`, `last_move`); `MoveReview.good_moves` / `pv_after` typed as `list[str]`; `from __future__ import annotations` added to each file.
- `laptop_chat/chessmate_chat/llm.py` — same for `OllamaChat`, `Conversation` and `TurnAssembler`.
- `laptop_chat/chess_game/gui.py` — the move history used "Consolas" (Windows only); now "DejaVu Sans Mono" (`UI_FONT_MONO`), from the same Ubuntu package as DejaVu Sans.
- `laptop_chat/chess_game/french.py` — `material()` builds its `(white, black)` pair explicitly, to match its `tuple[int, int]` type. Same result.
- `laptop_chat/chess_game/commentator.py` — `DEFAULTS` typed as `dict[str, dict]`.
