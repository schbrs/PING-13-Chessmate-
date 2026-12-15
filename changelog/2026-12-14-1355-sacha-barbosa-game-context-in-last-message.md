## 2026-12-14 13:55:35 — Game context moved from the system prompt to the last message

**Author:** Sacha Barbosa

**Summary:** `ChatSession` now sends the game context at the start of the last message, labelled `[État de la partie, …]`, instead of appending it to the system prompt. The system prompt and the history then stay identical between moves, so Ollama reuses them (prefix cache) instead of reading them again. Measured with `ministral-3:3b` on the Windows PC's CPU over 6 exchanges: prompt reading stays at about 2.5 s instead of growing from 1.8 to 5.4 s, and the average total per answer drops from 6.9 s to 5.3 s. The robot's `llm_node` gets the same change, since it uses `ChatSession`.

### Added
- `ros2_ws/src/chessmate_llm/test/test_chat_session.py`: tests that the context is only in the last message, that a message without context is sent as it is, that the history stores the text without the context, and that the system prompt and history stay identical between moves (13 tests in total).
- `GAME_TEST_PC_WINDOWS.md`: "Answer times on this PC" section, and check 8 (non-chess question during a game).

### Changed
- `ros2_ws/src/chessmate_llm/chessmate_llm/chat_session.py`: `build_messages()` with the new `CONTEXT_PREFIX`, fixed system prompt.
- `ros2_ws/src/chessmate_llm/config/llm_params.yaml`: new rule saying that `[État de la partie, ...]` is information for the robot, not the player's words, and must not be commented on unless asked; the event rule now says "contient" instead of "commence par".
- `ros2_ws/src/chessmate_llm/README_FR.md`, `ros2_ws/src/chessmate_game/chessmate_game/context_builder.py` (docstring): where the context goes.
- `CHESSMATE_GAME_PC_WINDOWS.md`, `CHESSMATE_GAME_ALIENWARE.md`: dated update note in "What already works"; PC doc tables say "last message".
- `GAME_TEST_PC_WINDOWS.md`: test descriptions, expected test count (13), log table.

### Removed
- Nothing.
