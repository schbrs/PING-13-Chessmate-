## 2026-12-15 15:44:45 — Chessmate's suggested moves are checked before it speaks

**Author:** ALemasson974

**Summary:** Chessmate had suggested impossible moves (castling through a bishop, a pawn blocked by a knight). Its analysis answers are now written in full, every move they suggest is checked with python-chess, and an impossible one makes the LLM rewrite its answer once, told why; if it is still wrong, those sentences are removed.

**Added**
- `laptop_chat/chess_game/legality.py` — finds the moves suggested in French words ("cavalier en f3", "petit roque"), checks them against the legal moves of both sides, explains why one is impossible (e.g. "il y a encore des pièces entre le roi et la tour (fou en f1)"). Ignores descriptions, negations, the past and later plan steps ("puis", "ensuite"…).

**Changed**
- `laptop_chat/chess_game/partner.py` — analysis answers go through `_checked_answer()` (no streaming, one retry with `RETRY`, then removal of bad sentences or `FALLBACK`); new `debug` hook.
- `laptop_chat/chess_game/gui.py` — the partner's `debug` lines go to the terminal.
- `laptop_chat/tests/test_partner.py` — tests for the legality check and the rewrite of an analysis (19 tests).
- `laptop_chat/CHESS.md`, `laptop_chat/CHESS_REFERENCE.md` — new section 5d, file table, test counts.
