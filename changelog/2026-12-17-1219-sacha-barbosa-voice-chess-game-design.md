## 2026-12-17 12:19:54 — Design doc: talking to Chessmate by voice during a laptop_chat game

**Author:** Sacha Barbosa

**Summary:** Added a design document (no code) for joining the `laptop_chat` chess game with the voice chat: you speak during the game, Whisper turns it into text, and the question follows the same path as a typed one through `Partner`. Typing still works; spoken answers (Piper FR) come in a later phase.

**Added**
- `docs/design/VOICE_CHESS_GAME.md` — goal, reused pieces (`audio.py`, `vad.py`, `asr.py`, `TurnAssembler`, `Partner`), architecture diagram, the planned `VoiceInput` class and `gui.py` changes, turn-taking rules, spoken answers with Piper, `[voice]` config and command line, per-machine table with expected delays, link with the ROS path, phases, tests, risks.

**Changed**
- `docs/design/CHESSMATE_GAME.md` — the Dec 17 update note now links to `VOICE_CHESS_GAME.md`.
