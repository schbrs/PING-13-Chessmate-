## 2026-12-15 15:36:19 — Analysis on demand, rare move remarks, advice from legal moves only

**Author:** ALemasson974

**Summary:** The three analysis modes (Partenaire, Coach, Analyste) are removed. Chessmate now mostly plays and chats: it sometimes, rarely, comments the player's move or its own, starts conversations by itself (chess or anything else), and answers like an analyst only when asked. When asked for advice it gets the list of the player's legal moves, because it had suggested impossible moves (castling through a bishop, a blocked pawn).

**Changed**
- `laptop_chat/chess_game/partner.py` — removed `Style`, `STYLES`, `DEFAULT_STYLE`, `MUST_TALK`, `current_style()`. New `TalkPolicy` fields `move_chance` (0.12), `notable_chance` (0.5), `own_move_chance` (0.1), `min_gap_s` (40). New `speak_after_own_move()`, `wants_analysis()`, `Partner.own_move()`, `Partner.position_facts()` (Stockfish facts on the player's last move and on the position now), and the prompts `PLAYER_MOVE`, `OWN_MOVE`, `ANALYST`, `ANALYSIS_INTRO`, `LEGAL_INTRO`. `ask()` answers like an analyst (300 tokens, Stockfish facts, legal moves) when the message asks for analysis or advice; the facts are not kept in memory. The idle question may be about chess or anything else.
- `laptop_chat/chess_game/facts.py` — `facts_text()` gets `reply=False` to leave out Chessmate's best answer once it has answered; new `now_facts_text()` (position now, player's best move, likely line).
- `laptop_chat/chess_game/french.py` — new `legal_moves_text()`: every legal move of the side to move in words, and "Le roque n'est pas possible maintenant." when it isn't.
- `laptop_chat/chess_game/gui.py` — removed the "Analyse de Chessmate" choice and `change_style()`; the sidebar rows are renumbered. `own_move_job()` now uses `speak_after_own_move()` and `Partner.own_move()`.
- `laptop_chat/chess_game/__main__.py`, `laptop_chat/chess_game/commentator.py` — no more `analysis_style`.
- `laptop_chat/chess_config.toml` — new `[talk]` numbers, `analysis_style` removed, partner rules updated (rare remarks, analyst when asked, never suggest a move outside the legal list).
- `laptop_chat/tests/test_partner.py` — tests for the rare remarks, analysis requests, the "now" facts, analysis on demand with and without Stockfish, and advice from legal moves only (17 tests).
- `laptop_chat/CHESS.md`, `laptop_chat/CHESS_REFERENCE.md` — documentation updated.
