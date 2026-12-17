## 2026-12-17 14:49:01 — Point the guides to main after deleting merged branches

**Author:** Sacha Barbosa

**Summary:** Nine branches fully merged into `main` were deleted on GitHub and locally (`feature/log-changes`, `feature/llm-chat-1stTRY`, `-2ndTRY`, `-3rdTRY`, `-TESTS`, `-TESTS2`, `feature/chessmate_game_windows`, `feature/chessmate_game_alienware`, `feature/chessmate_game_alienware2`). The guides that told you to check out one of them now use `main`.

**Changed**
- `laptop_chat/PLAY.md` — branch line and the two checkout commands now use `main`.
- `docs/tests/GAME_TEST_PC_WINDOWS.md` — branch line and `git switch main` + `git pull`.
- `docs/tests/GAME_TEST_ALIENWARE.md` — tests `main`; checkout command uses `main`.
- `docs/tests/test_reco_llm.md` — checkout command and the "not on branch" check use `main`.
- `docs/design/CHESSMATE_GAME.md` — Windows and Alienware setup step 1 now just switch to `main` (the old Windows step also copied files from `motor`, which would now overwrite the updated `chessmate.py`).
- `tests_game/test_game_alienware.sh` — the "missing file" hint says `git checkout main`.
