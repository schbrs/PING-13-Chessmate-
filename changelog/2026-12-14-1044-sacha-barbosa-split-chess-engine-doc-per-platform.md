## 2026-12-14 10:44:20 — Split the chess engine doc into a Windows PC version and an Alienware version

**Author:** Sacha Barbosa

**Summary:** Replaced the generic chess engine architecture doc with two versions adapted to the repo, keeping the same structure: one for a test on the personal Windows PC with `ministral-3:3b` (no ROS), one for a test on the Alienware with `ministral-3:8b` (ROS 2).

### Added
- `CHESSMATE_GAME_PC_WINDOWS.md`: no-ROS test with `chessmate.py --llm`, a ROS-free `chat_session.py`, an `LlmBridge`, the Windows Stockfish binary from the `motor` branch kept outside the repo, PowerShell setup.
- `CHESSMATE_GAME_ALIENWARE.md`: Ubuntu 24.04 setup (apt Stockfish, `~/chessmate_venv`, `~/llm_params_alienware.yaml` with `ministral-3:8b`), `RosBridge` for `chessmate.py --ros`, a corrected tmux script, per-platform table, roadmap.
- Both docs fix points of the original: Alienware OS, nonexistent prompt rule, `intent_node` only on `main`/`motor`, event priority actually applied, events kept in history, JSON `std_msgs/String` before custom messages.

### Changed
- Nothing.

### Removed
- `CHESSMATE_GAME_ARCHITECTURE.md` (replaced by the two files above).
