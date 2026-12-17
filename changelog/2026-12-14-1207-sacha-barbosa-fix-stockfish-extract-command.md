## 2026-12-14 12:07:29 — Fix the Stockfish extraction command for Windows PowerShell

**Author:** Sacha Barbosa

**Summary:** `git archive motor ... | tar -x -C "$HOME\stockfish"` fails in Windows PowerShell 5.1 with "Damaged tar archive (bad header checksum)", because PowerShell passes the pipe between two programs as text and corrupts the binary archive. Replaced it with `git archive --output` to a `.tar` file, then `tar -xf`. Checked: the extracted file is 103,046,300 bytes and `bench` runs.

### Added
- Nothing.

### Changed
- `GAME_TEST_PC_WINDOWS.md`: new extraction commands, plus a note on why not to pipe.
- `CHESSMATE_GAME_PC_WINDOWS.md`: same extraction commands.
- `tests_game/test_game_windows.ps1`: same commands in the hint shown when Stockfish is missing.

### Removed
- Nothing.
