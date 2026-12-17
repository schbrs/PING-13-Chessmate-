## 2026-12-17 10:05:40 — Reorganize root docs into docs/ and merge the two design docs

**Author:** Sacha Barbosa

**Summary:** Cleaned the repo root: the loose project `.md` files moved into a `docs/` folder (robot, design, tests), the two per-platform design docs were merged into one, and the obsolete PowerShell LLM test guide was deleted. `CLAUDE.md`, `README.md`, the package READMEs, `laptop_chat/` docs and `changelog/` stay where they are.

**Added**
- `docs/design/CHESSMATE_GAME.md` — single design doc merging the Windows PC and Alienware versions: one summary and architecture (both diagrams), the shared design once, a Testing section per machine, one per-platform table, roadmap and sources. Also updates the context example to the current 3rd-person Stockfish facts and points to `laptop_chat/PLAY.md` as the preferred game for virtual tests.

**Changed**
- `BOOSTER_ANALYSIS.md`, `BOOSTER_LLM_FRENCH.md` — moved to `docs/robot/`; links to `ros2_ws/` fixed for the new location.
- `GAME_TEST_PC_WINDOWS.md`, `GAME_TEST_ALIENWARE.md`, `test_reco_llm.md` — moved to `docs/tests/`; links now point to `../design/CHESSMATE_GAME.md`.
- `CHESSMATE/chessmate.py`, `tests_game/test_game_windows.ps1`, `tests_game/test_game_alienware.sh` — comments point to the new guide paths in `docs/tests/`.
- `ros2_ws/src/chessmate_voice/README.md` — link to `docs/robot/BOOSTER_ANALYSIS.md`.
- `laptop_chat/PLAY.md` — link to `docs/tests/test_reco_llm.md`.

**Removed**
- `CHESSMATE_GAME_PC_WINDOWS.md`, `CHESSMATE_GAME_ALIENWARE.md` — merged into `docs/design/CHESSMATE_GAME.md` (about 80% was duplicated).
- `LLM_TEST_POWERSHELL.md` — deleted at the user's request; its one mention in the design doc was removed.
