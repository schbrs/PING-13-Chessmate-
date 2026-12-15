## 2026-12-15 13:15:09 — Game facts in the 3rd person and a "Stockfish facts only" prompt

**Author:** Sacha Barbosa

**Summary:** The LLM made many mistakes when asked about the game. Main cause: the facts were written to the robot as "tu" ("Tu joues les noirs, tu as 2 points d'avance") but sent inside the player's message, so the model applied "tu" to the player. The facts are now a list in the 3rd person with explicit names (Chessmate / l'humain), including a ready-made "who is winning" line from Stockfish and the pieces lost by each side; the prompt now says to use only these facts and to say "je ne sais pas" otherwise. Measured on a fixed game: with `ministral-3:8b`, who is winning, the colours and "I don't know" for the king's safety became right; it still invents some details (who captured what, the player's last move). With `ministral-3:3b`, colours and last moves improved, the material question is still wrong.

### Added
- `context_builder.py`: voices `human` and `chessmate` (3rd person), `lost_pieces()`, `captured_sentence()`, `winner_sentence()` ("Qui gagne selon Stockfish : …, chances de gagner : Chessmate X %, l'humain Y %"), a line when a king is in check.
- `test_context_builder.py`: 4 tests (robot move in the 3rd person, lost pieces, winner from Stockfish and not from material, check stated); the context test now also checks there is no "tu/ton/ta/toi" (28 tests in total).

### Changed
- `context_builder.py`: `build_context()` returns one fact per line (colours, move number, last moves, quality, material, lost pieces, who is winning, check, whose turn); events use the 3rd person and say "Selon Stockfish"; `advantage_sentence()` replaced by `winner_sentence()`; default voice of `describe_move()` is now `human`.
- `CHESSMATE/chessmate.py`: describes the last moves with the `human` and `chessmate` voices.
- `chat_session.py`: new `CONTEXT_PREFIX` "[Faits sur la partie, donnés par Stockfish. Chessmate = toi. L'humain = la personne qui te parle.]", facts on their own lines.
- `llm_params.yaml`: new rules (only facts from Stockfish, Chessmate = "je" / l'humain = "tu", nothing added — no move, piece, square, threat, plan or reason that isn't in the facts —, "je ne sais pas" otherwise, who is winning only from the Stockfish line, don't talk about the facts if not asked); examples for "who is winning", "is your king in danger" and two events in the 3rd person, without invented reasons.
- `tests_game/ros_event_test.py`, `GAME_TEST_ALIENWARE.md`, `GAME_TEST_PC_WINDOWS.md`, `llm_node.py` docstring: new wording of the facts and events, test count 28.

### Removed
- `advantage_sentence()` in `context_builder.py` (replaced by `winner_sentence()`).
