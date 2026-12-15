## 2026-12-15 11:43:51 — Alienware test guide and scripts for the chess game + LLM

**Author:** Sacha Barbosa

**Summary:** Added the Alienware version of the game test: a guide, a bash test script (checks, unit tests, game with `ministral-3:8b`, ROS test), and a ROS 2 script that tests `llm_node`'s new event input through the real topics, which the Windows PC couldn't do (no ROS). The two new scripts were only syntax-checked here; they still have to be run on the Alienware.

### Added
- `GAME_TEST_ALIENWARE.md`: getting the branch, one-time setup (apt Stockfish and tkinter, Ollama model, ROS version, copying the LLM settings again for the new parameters and prompt rules, colcon build), the test script, step-by-step levels 1, 2 and 3, optional voice test, scenario with 11 checks, PC vs Alienware comparison table, troubleshooting, what is still not tested.
- `tests_game/test_game_alienware.sh`: steps `check`, `unit`, `game`, `ros`, `all`; `MODEL` and `COOLDOWN` variables.
- `tests_game/ros_event_test.py`: rclpy test of `llm_node` (context + question, gaffe event commented, ordinary event ignored by the cooldown, fixed sentence said as it is, history, reset service).

### Changed
- Nothing.

### Removed
- Nothing.
