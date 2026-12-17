## 2026-12-15 13:36:36 — Chessmate treats Stockfish's moves as its own

**Author:** ALemasson974

**Summary:** The LLM had to work out from move order which moves were its own (raw notation "1. e4 e5 2. Nf3", pieces listed as "Blancs"/"Noirs", facts about "l'adversaire" and "Analyse du moteur Stockfish"). Now every prompt says who played each move: the moves Stockfish picks for Chessmate are "toi", the human's are "le joueur". A fixed rule resolves "mon coup" / "ton coup" in the player's questions. Same convention as Sacha Barbosa's `context_builder.py` (branch `feature/chessmate_game_alienware`), checked before writing this.

**Added**
- `laptop_chat/chess_game/french.py` — `pieces_of`, `owner`, `owned_pieces_text` ("Tes pièces" / "Pièces du joueur"), `owned_moves_text` (one line per move with its owner, in words, last 20 detailed), `last_moves_text` ("Ton dernier coup" / "Dernier coup du joueur"), `OWNERSHIP_RULE` (who "toi", "mon coup", "ton coup" refer to; never mention Stockfish).
- `laptop_chat/tests/test_chess.py` — `test_every_move_says_who_played_it`, plus ownership checks in the context and question tests.

**Changed**
- `laptop_chat/chess_game/commentator.py` — `position_context` and `GameChat.game_context` use the owned move list, owned pieces and `OWNERSHIP_RULE`; the question context also gives each side's last move and whose turn it is. `STOCKFISH_INTRO` becomes "Ton analyse de ce coup" (no "Stockfish").
- `laptop_chat/chess_game/facts.py` — new `subject()`; `eval_words(…, me)` and the facts name the sides "tu (Blancs)" / "le joueur (Noirs)"; "l'adversaire" removed; the best reply is "Ta meilleure réponse possible (ne promets pas de la jouer)", since at low levels the game may play another move.
- `laptop_chat/chess_game/french.py` — `material_words(board, chessmate_color=None)` can say "tu as" / "le joueur a"; `pieces_text` built from `pieces_of`.
- `laptop_chat/chess_config.toml` — commentator prompt: your moves are "toi", talk in the first person, never mention Stockfish or an engine.
- `laptop_chat/chess_game/gui.py` — window text says "Chessmate réfléchit…", "Tour de Chessmate.", "Chessmate a gagné.", title "Jouer contre Chessmate"; the engine name is shown as "Moteur de jeu : …".
- `laptop_chat/tests/test_chess_stockfish.py` — expectations updated to the new wording.
- `laptop_chat/CHESS.md`, `laptop_chat/CHESS_REFERENCE.md` — documented.
