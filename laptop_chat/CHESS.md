# Chess game with Chessmate's comments: can the LLM understand a game?

You play against Stockfish in the team's game window (taken from branch `motor`). After each of your moves, **Chessmate comments it** (LLM through Ollama), and you can **ask it questions** about the game. A **benchmark** measures, on 30 test positions, whether the LLM understands the position correctly, using Stockfish's answers as the reference.

## Two branches, two approaches

| Branch | What the LLM receives | Question it answers |
|---|---|---|
| `feature/chess-llm-alone` (**this one**) | the position (FEN + list of pieces), the moves played, the last move in words | Can the LLM understand and comment the game **by itself**? |
| `feature/chess-llm-stockfish` | the same, **plus Stockfish's analysis** turned into French facts (evaluation, move quality, better move, threats, material) | Does the comment become reliable when the LLM only has to **put the engine's facts into words**? |

The second branch is built on top of this one, so both use the same game, the same test set and the same benchmark. Only the mode changes.

## Two roles, two models

| Role | Does | Setting |
|---|---|---|
| **commentator** | comments each of your moves | `[commentator] model` in [chess_config.toml](chess_config.toml) |
| **conversation** | answers your questions, knowing the game (persona of `chat_config.toml`) | `[conversation] model` |

Both start on `mistral-small3.2:24b`. To try a small commentator, change one line, or pass `--commentator-model`. Approximate GPU memory **in the game** (no Whisper here):

| Setup | GPU memory |
|---|---|
| one 24B model for both roles | ~15 GB |
| 24B conversation + 8B commentator | ~21 GB |
| 24B conversation + 3B commentator | ~18 GB |
| + Whisper large-v3, once the voice is added to the game | +4 GB (24B + 8B would no longer fit) |

The benchmark measures the real numbers (`--also-load`, below).

## Install

### Alienware (Ubuntu 24.04)
```bash
cd laptop_chat
./setup_alienware.sh          # now also installs python3-tk, stockfish and python-chess
./run_chess.sh                # play
```
`./setup_alienware.sh` skips what is already installed (step 0), so on a laptop that is already set up it only adds the chess part.

### Windows PC
Install first: **Python 3.11+** (python.org, tick "Add python.exe to PATH"), **Git**, **Ollama for Windows** (ollama.com/download). Then, in PowerShell or cmd:
```bat
cd laptop_chat
.\setup_windows.bat           # Python environment, Stockfish (copied from branch motor), the LLM
.\run_chess.bat               # play
```
The Stockfish 19 `.exe` goes to `chess_game\bin\`, which git ignores (about 100 MB).

### Options (both systems)
```bash
./run_chess.sh --commentator-model ministral-3:8b       # small commentator (check the exact tag on ollama.com)
./run_chess.sh --conversation-model mistral-small3.2:24b
./run_chess.sh --no-llm                                 # only the game
```
On Windows: same options with `.\run_chess.bat`. The comments also appear in the terminal.

## The benchmark

For every model and every test position, the LLM gives:
1. **a free comment**, like in the game, checked automatically:
   - compact notation ("Cf3", "exd5", "O-O") although the prompt forbids it;
   - **pieces that are not on the board** ("ton fou en c4" when no bishop is on c4);
   - blunders it doesn't point out;
   - good moves it calls mistakes (false alarms);
   - more than 2 sentences.
2. **a quiz in JSON**, scored against Stockfish:
   - who is better after the move;
   - quality of the move (good, inaccuracy, mistake or blunder);
   - the move that should have been played (legal? as good as Stockfish's choice?).

```bash
./run_chess.sh bench --limit 5                                       # quick check (Windows: .\bench_chess.bat --limit 5)
./run_chess.sh bench --models mistral-small3.2:24b,ministral-3:8b    # big vs small, same test
./run_chess.sh bench --models ministral-3:8b --also-load mistral-small3.2:24b
                                                                     # small commentator while the 24B conversation
                                                                     # model stays loaded: does it all fit in the GPU?
```
The report goes to `chess_game/reports/<date>-chess-bench.md` (plus the raw `.json`). It contains:
- one comparison table for understanding;
- one for comments and speed;
- the GPU memory reported by `ollama ps`. `100% GPU` means the model fits; less means part of it runs on the processor, and it gets much slower;
- per-position details, with an empty **Manual score (0-2)** column for judging relevance and tone yourself.

### The test set
[chess_game/positions.json](chess_game/positions.json) holds 30 positions:
- normal openings;
- blunders that allow mate;
- a queen left hanging;
- known traps (Blackburne, Légal);
- Morphy's Opera game;
- endgames, including a stalemate by mistake and a missed mate in one.

Stockfish 19's answers, computed at depth 18, are stored in `positions_truth.json`, so the benchmark doesn't need Stockfish. To add a position, edit `positions.json`, then:
```bash
python -m chess_game.truth          # recomputes positions_truth.json (needs Stockfish)
```

## Files

| File | Role |
|---|---|
| `chess_game/__main__.py`, `gui.py` | Game window (from `motor`) + Chessmate panel (comments, questions). LLM calls run in a background thread |
| `chess_game/game.py` | Game state and Stockfish opponent (from `motor`); finds Stockfish on Windows and Linux |
| `chess_game/commentator.py` | The two roles: what the LLM is told, comment, quiz, questions about the game |
| `chess_game/french.py` | Moves and positions in French words ("cavalier de g1 en f3"), material, game phase |
| `chess_game/analysis.py` | Stockfish review of a move (evaluation, quality as on lichess, good moves). Here it is only used for the correct answers |
| `chess_game/score.py`, `bench.py`, `truth.py` | Scoring, benchmark, correct answers |
| `chess_config.toml` | Models and prompts of the two roles |
| `run_chess.sh` / `run_chess.bat`, `bench_chess.bat`, `setup_windows.bat` | Start / install |
| `tests/test_chess.py` | 14 tests, without Ollama or GPU. One uses the real Stockfish if it is installed |

## Status

- **Tested here (Windows PC, no LLM):**
  - all tests pass;
  - the game window ran with a fake LLM: the comment and the answer appeared, and Stockfish replied;
  - `setup_windows.bat` installed everything except Ollama, which isn't on that PC.
- **Not run yet:** the benchmark with a real model, on the Alienware or on Windows. That is the next step. The two approaches are compared once both branches have been run.
- **The comment only covers your moves.** Commenting Chessmate's own moves needs a different prompt ("explain your move").
