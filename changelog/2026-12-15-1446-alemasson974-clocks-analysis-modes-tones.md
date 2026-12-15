## 2026-12-15 14:46:29 — Chess clocks, analysis modes, tone per level; Chessmate just plays its moves

**Author:** ALemasson974

**Summary:** Chessmate no longer comments its own moves: it plays them after about 5 s (shorter with a short time control) and only speaks if its move ends the game. Its small question during a silence now only comes while the player thinks, and only sometimes (70 %). Added real chess clocks, three analysis modes that can be switched during the game (Partenaire, Coach, Analyste), and a tone that follows the level (Débutant … Expert).

**Added**
- `laptop_chat/chess_game/clock.py` — `ChessClock` (two countdowns, increment, `moved`, `left`, `flagged`), `CONTROLS` (Sans pendule, 3 min + 2 s, 5 min, 10 min, 15 min + 10 s, 30 min), `clock_text`, `clock_words`.
- `laptop_chat/chess_game/facts.py` — `deep_facts_text()`: most precise move, other good moves, likely continuation with who plays what (Analyste mode).
- `laptop_chat/chess_game/partner.py` — `Style` and `STYLES` (Partenaire / Coach / Analyste: chance, always, deep facts, instructions, answer length), `TONES` per level, `time_out_words`, `Partner.current_style`, `system_text`, `own_move_ends_game`, `time_out`; `level`, `style`, `clock` attributes read at every call; `game_context` takes a status and the clocks.

**Changed**
- `laptop_chat/chess_game/partner.py` — no more own-move remarks (`speak_after_own_move`, `own_move`, `own_move_chance`, `own_notable_chance` removed); `speak_after_player_move` takes the style; new `TalkPolicy.idle_chance`; per-call answer length.
- `laptop_chat/chess_game/gui.py` — two live clocks in the header (running one highlighted, red under 30 s), loss on time, "Cadence" and "Analyse de Chessmate" choices in the sidebar, Chessmate's move shown after `move_delay()`, silence counted from the start of the player's turn and only on the player's turn, tone set from the level at each new game.
- `laptop_chat/chess_game/__main__.py`, `laptop_chat/chess_game/commentator.py` — `[game]` clock, analysis_style, move_delay_s passed to the window (with defaults).
- `laptop_chat/chess_config.toml` — `[talk]` without own-move settings, with `idle_chance`; `[game]` gains `clock`, `analysis_style`, `move_delay_s`; `[partner] rules`: don't comment your own moves, follow the tone, the analysis instruction may ask for the best move.
- `laptop_chat/tests/test_partner.py` — rewritten: 14 tests (styles, clock, deep facts, tone/style/clock changing live, end by mate or time, a tone per level).
- `laptop_chat/CHESS.md`, `laptop_chat/CHESS_REFERENCE.md` — new window settings table, sections 5b (partner) and 5c (clock), deep facts, window methods.
