## 2026-12-14 10:23:33 — Add chess engine architecture document

**Author:** Sacha Barbosa

**Summary:** Converted the PDF "CHESSMATE chess engine: architecture, integration and testing" (Dec 11, 2026) to Markdown, so the plan for the `chessmate_game` node lives in the repo. Content unchanged; the architecture diagram was redrawn as text.

**Added**
- `CHESSMATE_GAME_ARCHITECTURE.md`:
  - the `chessmate_game` architecture: state machine, two Stockfish instances, move quality, French context builder;
  - the `chessmate_interfaces` messages, topics and services;
  - the `chessmate_llm` changes for proactive comments;
  - testing without vision with the PING 13 board window (phase A and phase B);
  - per-platform setup and roadmap.
