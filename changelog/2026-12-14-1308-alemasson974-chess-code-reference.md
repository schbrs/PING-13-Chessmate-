## 2026-12-14 13:08:05 — Code reference for the chess pipeline

**Author:** ALemasson974

**Summary:** Added a detailed reference of the chess game with LLM comments. For each file it gives the role in the pipeline, and for each function its parameters with their types, what it returns, and where the result goes. It also has the pipeline diagrams for the game and the benchmark, and the threads. It describes the code as it is now, with both roles on `mistral-small3.2:24b` by default.

**Added**
- `laptop_chat/CHESS_REFERENCE.md` — reference of every file in `chess_game/`, the Ollama client parts it uses, the data files, the scripts and the tests. Items that exist only on `feature/chess-llm-stockfish` are marked.

**Changed**
- `laptop_chat/CHESS.md` — link to the reference.
