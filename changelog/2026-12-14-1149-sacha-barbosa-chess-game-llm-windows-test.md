## 2026-12-14 11:49:40 — Chess game + LLM commentary, testable on Windows without ROS

**Author:** Sacha Barbosa

**Summary:** On the new branch `feature/chessmate_game_windows`, implemented what `CHESSMATE_GAME_PC_WINDOWS.md` describes: the chess core (`chessmate_game`), the ROS-free conversation logic (`chat_session.py`) shared with `llm_node`, the `--llm` mode of the PING 13 board window, a PowerShell test script and a test guide. Unit tests pass (24 + 10), and a game was driven with `ministral-3:3b`.

### Added
- `CHESSMATE/chessmate.py`, `CHESSMATE/vendor/` (python-chess 1.11.2), `CHESSMATE/README.txt`, `CHESSMATE/LICENSE-chessmate.txt`, `CHESSMATE/LANCER_CHESSMATE.bat`: taken from the `motor` branch (without the 103 MB Stockfish `.exe`, which is extracted to `$HOME\stockfish`, outside the repo).
- `chessmate.py --llm` (options `--model`, `--host`, `--params`, `--cooldown`, `--timeout`, `--analysis-time`): full-strength analysis of each human move, French context and events sent to an `LlmBridge` (no ROS), fixed announcement of the robot's moves and of the end of the game, evaluation bar, log panel, text field to talk to the robot. Without `--llm` the window behaves as before.
- `ros2_ws/src/chessmate_game/` (plain Python, no ROS node yet): `game_manager.py`, `engine.py`, `analyzer.py` (move quality from Stockfish WDL), `context_builder.py` (French sentences, events with priorities, fixed sentences), `package.xml`, `setup.py`, `setup.cfg`, `resource/`, `test/` (24 unittest tests, the Stockfish ones skipped if it's missing).
- `ros2_ws/src/chessmate_llm/chessmate_llm/chat_session.py`: history, game context, events, priorities, cooldown, at most 2 event comments in history, fixed sentences without LLM.
- `ros2_ws/src/chessmate_llm/test/test_chat_session.py`: 10 tests with a fake LLM client.
- `tests_game/test_game_windows.ps1`: checks (Python, tkinter, Stockfish, Ollama, model), unit tests and the game.
- `GAME_TEST_PC_WINDOWS.md`: how to test on Windows, with every command.

### Changed
- `ros2_ws/src/chessmate_llm/chessmate_llm/llm_node.py`: the conversation logic moved to `ChatSession`; new subscription to `/chessmate/llm/event` (JSON `{"text", "priority", "fixed"}` or plain text); new parameters `event_topic`, `comment_cooldown_s`, `max_event_turns`. Not run under ROS yet (smoke-tested with stubbed ROS modules).
- `ros2_ws/src/chessmate_llm/config/llm_params.yaml`: the three new parameters, three prompt rules (react to the quality given, never advise a move, comment `[Événement de la partie]` messages) and two event examples.

### Removed
- Nothing.
