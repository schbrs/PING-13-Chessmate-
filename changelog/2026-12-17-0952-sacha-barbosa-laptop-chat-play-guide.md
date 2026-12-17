## 2026-12-17 09:52:53 — Guide to play the laptop_chat chess game on Windows and on the Alienware

**Author:** Sacha Barbosa

**Summary:** Added a guide to play ALemasson974's chess game (`laptop_chat`, new interface and new LLM settings) on the personal Windows PC with `ministral-3:3b` and on the Alienware with `mistral-small3.2:24b`. The game itself already runs on Windows without code changes (only `STOCKFISH_PATH` and `--model` are needed). The guide also warns that `setup_alienware.sh` uses `~/chessmate_venv` by default, the same name as the voice node's environment, and can turn off its `--system-site-packages` setting; it gives `CHESSMATE_VENV=~/laptop_chat_venv` to avoid it.

### Added
- `laptop_chat/PLAY.md`: one-time setup and start commands for each machine, options, what the window does, the parameters of `chess_config.toml`, 8 checks during a game, troubleshooting.

### Changed
- Nothing.

### Removed
- Nothing.
