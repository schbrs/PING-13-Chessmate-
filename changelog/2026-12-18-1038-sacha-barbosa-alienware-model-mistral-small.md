## 2026-12-18 10:38:22 — Alienware guides and test script: switch to mistral-small3.2:24b

**Author:** Sacha Barbosa

**Summary:** The Alienware now uses `mistral-small3.2:24b` instead of `ministral-3:8b`. Every Alienware command and expected output in the other guides and in the Alienware test script now uses it. Windows PC parts and past test results were left as they were.

**Changed**
- `docs/tests/GAME_TEST_ALIENWARE.md` — title, Ollama check and pull, LLM settings step (backup of the current copy, model set again after copying, timeout 30 s), game command, expected node logs, comparison table column, troubleshooting row.
- `docs/design/CHESSMATE_GAME.md` — Alienware model in the intro, machine facts, architecture diagram, test levels, Alienware setup (same settings commands), expected comment time, per-platform table and roadmap. The past `ministral-3:8b` test observation is kept as history.
- `docs/tests/GAME_TEST_PC_WINDOWS.md` — the command that uses the Alienware's GPU from the PC, and the comparison note.
- `tests_game/test_game_alienware.sh` — default model `mistral-small3.2:24b` (still overridable with `MODEL=...`).
