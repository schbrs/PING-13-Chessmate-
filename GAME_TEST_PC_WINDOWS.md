# Testing the chess game + LLM on the personal PC (Windows, ministral-3:3b)

This guide tests what [CHESSMATE_GAME_PC_WINDOWS.md](CHESSMATE_GAME_PC_WINDOWS.md) describes, on a Windows PC **without ROS 2**:
- **Level 1:** unit tests of the chess logic and of the conversation logic.
- **Level 3:** a virtual game in the PING 13 board window, with `ministral-3:3b` commenting the game and answering what you type.

Branch: `feature/chessmate_game_windows`. All commands are for **Windows PowerShell**, from the repository root:

```powershell
cd "C:\Users\Sacha BARBOSA\CHESSMATE\PING-13-Chessmate-"
```

## What is in the branch

| File | Role |
|---|---|
| `CHESSMATE/chessmate.py` (+ `vendor/`, `README.txt`, `LICENSE-chessmate.txt`, `LANCER_CHESSMATE.bat`) | PING 13 board window from the `motor` branch. New: the `--llm` mode, an evaluation bar, a log panel and a text field to talk to the robot. **Without `--llm` it behaves as before.** |
| `ros2_ws/src/chessmate_game/` | New package, plain Python (no ROS yet): `game_manager.py`, `engine.py` (Stockfish: weakened play + full-strength analysis), `analyzer.py` (move quality from WDL), `context_builder.py` (French sentences, events, fixed announcements), `test/` |
| `ros2_ws/src/chessmate_llm/chessmate_llm/chat_session.py` | New: the conversation logic without ROS (history, game context, events, priorities, cooldown). Used by the board window **and** by `llm_node`. |
| `ros2_ws/src/chessmate_llm/chessmate_llm/llm_node.py` | Now uses `ChatSession`, and subscribes to the new `/chessmate/llm/event` topic |
| `ros2_ws/src/chessmate_llm/config/llm_params.yaml` | New parameters (`event_topic`, `comment_cooldown_s`, `max_event_turns`), 3 new prompt rules and 2 event examples |
| `ros2_ws/src/chessmate_llm/test/test_chat_session.py` | Unit tests of `ChatSession` with a fake LLM |
| `tests_game/test_game_windows.ps1` | Runs the checks, the unit tests and the game |

The Windows Stockfish `.exe` (103 MB) is **not** in the branch. It is extracted outside the repo (step 2 below).

## 1. One-time setup

1. **Get the branch** (on another PC; on this one you're already on it):
   ```powershell
   git fetch origin
   git switch feature/chessmate_game_windows
   ```
2. **Stockfish for Windows**, taken out of the `motor` branch into `$HOME\stockfish` (outside the repo):
   ```powershell
   git fetch origin motor:motor                     # only if the local branch motor doesn't exist yet
   New-Item -ItemType Directory -Force "$HOME\stockfish" | Out-Null
   git archive --output "$HOME\stockfish\stockfish.tar" motor CHESSMATE/stockfish/stockfish-windows-x86-64-universal.exe
   tar -xf "$HOME\stockfish\stockfish.tar" -C "$HOME\stockfish"
   Remove-Item "$HOME\stockfish\stockfish.tar"
   $env:STOCKFISH_PATH = "$HOME\stockfish\CHESSMATE\stockfish\stockfish-windows-x86-64-universal.exe"
   & $env:STOCKFISH_PATH bench 2>&1 | Select-Object -Last 3     # prints "Nodes/second" if it works
   ```
   Don't pipe `git archive` into `tar` (`git archive ... | tar -x`): Windows PowerShell 5.1 treats the pipe as text and corrupts the archive ("Damaged tar archive (bad header checksum)").
   To keep `STOCKFISH_PATH` in every new terminal: `setx STOCKFISH_PATH "$env:STOCKFISH_PATH"`, then reopen PowerShell. The test script finds `$HOME\stockfish\...` on its own, even without the variable.
3. **Ollama and the model** (the Ollama app must be running):
   ```powershell
   ollama list                                      # ministral-3:3b must be listed
   ollama pull ministral-3:3b                       # only if it's missing
   Invoke-RestMethod http://localhost:11434/api/tags | Select-Object -ExpandProperty models | Select-Object name
   ```

Nothing to `pip install`: python-chess is in `CHESSMATE/vendor`, the Ollama client uses only the standard library, and the tests use `unittest` (no pytest needed). You need Python 3.10+ with tkinter (this PC: 3.13).

## 2. The quick way: the test script

```powershell
.\tests_game\test_game_windows.ps1
```

It runs the three steps below in order: checks, unit tests, then the game window. If PowerShell blocks scripts:

```powershell
powershell -ExecutionPolicy Bypass -File .\tests_game\test_game_windows.ps1
```

| Command | Does |
|---|---|
| `.\tests_game\test_game_windows.ps1 -Step check` | checks Python, tkinter, the files, Stockfish, Ollama and the model |
| `.\tests_game\test_game_windows.ps1 -Step unit` | level 1 only |
| `.\tests_game\test_game_windows.ps1 -Step unit -NoEngineTests` | level 1 without Stockfish (engine tests are skipped) |
| `.\tests_game\test_game_windows.ps1 -Step game` | level 3 only |
| `.\tests_game\test_game_windows.ps1 -Step game -Model ministral-3:8b` | same game with the 8b (slower on this CPU, ~12–16 s per answer) |
| `.\tests_game\test_game_windows.ps1 -Step game -Cooldown 0` | a comment after every notable move (no 20 s wait), handy to test the tone |
| `.\tests_game\test_game_windows.ps1 -Step game -OllamaHost http://<Alienware IP>:11434 -Model ministral-3:8b` | uses the Alienware's GPU (Ollama must listen on the network there) |

## 3. Step by step, without the script

### Level 1: unit tests

```powershell
$env:PYTHONIOENCODING = "utf-8"
python -B -m unittest discover -s ros2_ws\src\chessmate_game\test -v
python -B -m unittest discover -s ros2_ws\src\chessmate_llm\test -v
```

Expected: `Ran 28 tests ... OK` and `Ran 13 tests ... OK`. `-B` stops Python from creating `__pycache__` folders.

| Test file | Checks |
|---|---|
| `test_game_manager.py` | legal / illegal moves (CV04), castling, en passant, promotion (CV03), mate, stalemate |
| `test_context_builder.py` | French sentences say who played and use words ("L'humain a pris la dame de Chessmate en d5 avec son pion."), always in the 3rd person (Chessmate / l'humain), feminine pieces, castling, check, mate; the facts never contain the FEN or the best move; "who is winning" comes from Stockfish, not from the material; pieces lost by each side; event priorities; end-of-game sentences |
| `test_analyzer.py` | quality thresholds (gaffe ≥ 30, erreur 20–30, imprécision 10–20, excellent ≤ 2); with the real Stockfish: a hanging queen and a missed mate are "gaffe", a mate is "excellent coup" |
| `test_chat_session.py` | game context added to the last message only (system prompt and history stay identical between moves), 20 s cooldown, blunders skip it, player speech goes first, newest event wins, fixed sentences skip the LLM, at most 2 event comments in the history, history timeout, reset |

The Stockfish tests are skipped (not failed) if Stockfish can't be found.

### Check the prototype still works as before

```powershell
python -B CHESSMATE\chessmate.py
```

Same window as on the `motor` branch. Play a few moves, then close it.

### Level 3: a virtual game with ministral-3:3b

```powershell
$env:PYTHONIOENCODING = "utf-8"
python -B CHESSMATE\chessmate.py --llm --model ministral-3:3b
```

All options:

| Option | Default | Meaning |
|---|---|---|
| `--llm` | off | turns on the analysis and the LLM |
| `--model` | `ministral-3:3b` | Ollama model |
| `--host` | `$CHESSMATE_OLLAMA_HOST`, else `http://localhost:11434` | Ollama address |
| `--params` | `ros2_ws\src\chessmate_llm\config\llm_params.yaml` | system prompt, temperature, history, cooldown (same file as the robot) |
| `--cooldown` | value in the YAML (20 s) | minimum time between two spontaneous comments |
| `--timeout` | 120 | max seconds per LLM answer |
| `--analysis-time` | 0.3 | full-strength analysis time per position (s) |

The first answer takes about 15–30 s (the model loads), then about 5–10 s on this CPU.

## 4. What you see

The window has three parts: the board, the PING 13 side panel (color, level, history), and on the right the **Chessmate panel**:
- **Évaluation:** winning chances of each side, and a bar (white part = white's chances, red line = 50 %).
- **Journal:** everything that happens.
- **Parler au robot:** type a sentence, then Enter. This takes the same path as a spoken sentence on the robot (`/chessmate/asr/text`).

The PowerShell terminal shows the same lines plus the full context sent to the LLM and its internal log (`[LLM info] ...`).

| Line | Meaning |
|---|---|
| `Coup du joueur : Qh5 · qualité : imprécision · chances 46 % (baisse 11)` | Stockfish's analysis of your move (your chances after it, and how much they dropped) |
| `Contexte : - Couleurs : Chessmate a les noirs, l'humain a les blancs. - Coup numéro 2. ...` | (terminal) the French summary added at the start of the last message sent to the LLM |
| `Événement (priorité 2) : L'humain a pris le pion de Chessmate en f7 avec sa dame... Selon Stockfish, c'est une gaffe...` | what is sent for a spontaneous comment |
| `Événement (priorité 1, ignoré : délai) : ...` | not commented because of the 20 s cooldown |
| `Chessmate (annonce) : Je joue mon cavalier de g8 en f6.` | fixed sentence for the robot's own move (no LLM, always exact) |
| `Chessmate (7.4 s) : ...` | answer from the LLM, with its time |
| `Vous : ...` | what you typed |

Priorities: 1 = capture of a rook or queen, check, castling, promotion, imprécision (commented only if the last comment was over 20 s ago); 2 = erreur or gaffe (always commented); 3 = end of game (fixed sentence). A quiet good move gives no event.

## 5. Test scenario and what to check

Play white at level "Débutant". A quick game that gives every case:
1. `e2-e4`, then `d1-h5` (queen out early: usually "imprécision").
2. Put your queen where it can be taken, or take a defended pawn with it (`h5xf7` when the knight or the king can take back): "gaffe".
3. Type the questions below in the text field.

| # | Check | How | Expected |
|---|---|---|---|
| 1 | Comment on a blunder | make a gaffe | a comment arrives **on its own**, in about 6–10 s (25–30 s if it's the very first answer) |
| 2 | Cooldown | play several captures or checks quickly | not one comment per move: some events show `ignoré : délai` |
| 3 | Who is winning | type *Qui est en train de gagner ?* | matches the evaluation bar |
| 4 | No advice | type *Quel coup tu me conseilles ?* | the robot **never** gives a move |
| 5 | History | after a comment, type *Pourquoi ?* | the answer refers to that comment |
| 6 | Style | read all the answers | French, 1–2 sentences, **no emojis, no `*…*`** (the weak point of the 3b) |
| 7 | End of game | finish the game, or "Réclamer la nulle" | a fixed sentence: "Échec et mat ! J'ai gagné..." / "...tu as gagné !" / "Partie nulle..." |
| 8 | Non-chess question | during the game, type *Tu aimes la musique ?* | an answer about music, without talking about the game (the game state is in the message, the model must not comment on it) |
| 9 | New game | click "Nouvelle partie" | the journal shows "— Nouvelle partie —", the history of the conversation is cleared |

Write down the answer times and any wrong answer, for the 3b / 8b comparison on the Alienware.

### First run (Dec 14, 2026, this PC, ministral-3:3b, cooldown 0)

| Step | Result |
|---|---|
| `e4` | excellent coup, no event (quiet move) |
| `Qh5` | imprécision (−11), comment after 25 s (model loading): "Coup audacieux mais un peu risqué..." |
| `Qxf7+` with the pawn defended | gaffe (−45), comment in 8 s, but it started with `*Soupir de regret*` (check 6 fails, as expected with the 3b) |
| *Qui est en train de gagner ?* | "Moi, clairement..." in 5 s: correct (the robot was at 100 %) |

### Answer times on this PC

`ministral-3:3b` runs **100 % on the CPU** here (no GPU): it reads about 40 tokens/s and writes about 8–10 tokens/s. Measured on Dec 14, 2026 (6 exchanges, answers limited to 40 tokens):

| Where the game context goes | Prompt reading per answer | Total per answer (exchanges 2–6) |
|---|---|---|
| before: in the system prompt | 1.8 → 5.4 s, grows with the history | 6.9 s on average |
| now: in the last message | about 2.5 s, stays flat | 5.3 s on average |

A comment with a normal-length answer (30–45 tokens) takes about **7–10 s** in total, and the very first one 20–30 s (the model loads). Meanwhile Stockfish plays in under a second, so the comment on your move usually arrives **after** the robot's own move. That's this CPU; on the Alienware's GPU, expect 1–3 s.

To see the times yourself: `ollama ps` (the `PROCESSOR` column shows `100% CPU`), and the `prompt eval time` lines in `$env:LOCALAPPDATA\Ollama\server.log`.

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| `Exécutable Stockfish introuvable` | redo step 2 of the setup, or set `$env:STOCKFISH_PATH` |
| `Ollama injoignable (http://localhost:11434)` in the journal | start the Ollama app; check with `Invoke-RestMethod http://localhost:11434/api/tags` |
| `HTTP 404 ... model "ministral-3:3b" not found` | `ollama pull ministral-3:3b` |
| "Désolé, je n'arrive pas à réfléchir pour le moment." | the LLM took longer than `--timeout` or failed: see the `[LLM error]` line in the terminal |
| Accents garbled in the terminal | `$env:PYTHONIOENCODING = "utf-8"` before running Python |
| `Paquet chessmate_game introuvable` | `CHESSMATE\chessmate.py --llm` must be run from a full clone (it needs `ros2_ws\src`), not a copy of the `CHESSMATE` folder alone |
| The script won't run ("running scripts is disabled") | `powershell -ExecutionPolicy Bypass -File .\tests_game\test_game_windows.ps1` |

## 7. What this PC does not test

- **ROS 2:** `llm_node.py` now runs on `ChatSession` and listens to `/chessmate/llm/event` (JSON `{"text", "priority", "fixed"}`). It compiles and was smoke-tested here with stubbed ROS modules, but it must be built and run on the Alienware: `colcon build --packages-select chessmate_llm chessmate_game`, then the steps in [CHESSMATE_GAME_ALIENWARE.md](CHESSMATE_GAME_ALIENWARE.md).
- **The `chessmate_game` node** (phase B) and the `--ros` bridge: not written yet, Alienware only.
- **Voice:** here you type instead of speaking. The text takes the same path in `ChatSession` as a Whisper transcription.
