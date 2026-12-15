# Chess game with Chessmate's comments: can the LLM understand a game?

You play against Stockfish in the team's game window (taken from branch `motor`). After each of your moves, **Chessmate comments it** (LLM through Ollama), and you can **ask it questions** about the game. A **benchmark** measures, on 30 test positions, whether the LLM understands the position correctly, using Stockfish's answers as the reference.

## Two branches, two approaches

| Branch | What the LLM receives | Question it answers |
|---|---|---|
| `feature/chess-llm-alone` | the position (FEN + list of pieces), the moves played, the last move in words | Can the LLM understand and comment the game **by itself**? |
| `feature/chess-llm-stockfish` (**this one**, contains both modes) | the same, **plus Stockfish's analysis** turned into French facts (evaluation, move quality, better move, threats, material) | Does the comment become reliable when the LLM only has to **put the engine's facts into words**? |

This branch is built on top of `feature/chess-llm-alone` and keeps its mode, so a single benchmark run compares both approaches on the same test set. In the game, `--mode` chooses (default: `stockfish`).

In `stockfish` mode, a **second Stockfish** analyses each of your moves (depth 14 by default, `[analysis] depth`, about 0.1–0.5 s), so the opponent's moves are never delayed. The LLM receives, under the position, facts like:
```
Qualité du coup joué : une gaffe (une grosse erreur qui change le cours de la partie).
Avant le coup : la partie est équilibrée.
Après le coup : les Blancs peuvent faire échec et mat en 1 coup.
Le meilleur coup était : pion de g7 en g6.
Meilleure réponse de l'adversaire maintenant : dame de h5 prend le pion en f7, échec et mat.
Matériel après le coup : matériel égal.
Phase de jeu : ouverture.
```

## Two roles, one model

| Role | Does | Setting |
|---|---|---|
| **commentator** | comments each of your moves | `[commentator] model` in [chess_config.toml](chess_config.toml) |
| **conversation** | answers your questions, knowing the game (persona of `chat_config.toml`) | `[conversation] model` |

**Both roles use the same model, `mistral-small3.2:24b`.** Ollama loads a model only once per name, so the two roles share one copy in GPU memory: **~15 GB, not 30**. Each role only has its own prompt and settings (temperature, answer length).

| Setup | GPU memory |
|---|---|
| **one 24B model for both roles (chosen)** | ~15 GB |
| + Whisper large-v3, once the voice is added to the game | ~19–20 GB |
| *optional test:* 24B conversation + a separate 8B commentator | ~21 GB (~25 GB with Whisper: no longer fits) |

Giving a role a different model name is still possible (`--commentator-model`), but it loads a second model.

## Install

Everything runs on **Ubuntu 24.04** (the Alienware). Windows is not supported.
```bash
cd laptop_chat
./setup_alienware.sh          # now also installs python3-tk, stockfish and python-chess
./run_chess.sh                # play
```
`./setup_alienware.sh` skips what is already installed (step 0), so on a laptop that is already set up it only adds the chess part.

**Wrong clock on the laptop:** the script handles it. apt ignores the date (it still checks the package signatures), and before the HTTPS downloads the script sets the clock from an Ubuntu web server (it asks for the sudo password). If the laptop has no internet access at that moment, it says so; then set the time by hand: `sudo date -s '2026-12-15 14:00'`. `CHESSMATE_KEEP_CLOCK=1 ./setup_alienware.sh` leaves the clock alone.

Stockfish comes from the Ubuntu package (`/usr/games/stockfish`). To use another build, set `STOCKFISH_PATH=/path/to/stockfish`.

### Options
```bash
./run_chess.sh --mode alone                             # approach 1: no Stockfish facts for the LLM
./run_chess.sh --no-llm                                 # only the game
```
The comments also appear in the terminal.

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

By default the benchmark runs **both modes** (`--modes alone,stockfish`). In `stockfish` mode it uses the analysis stored in `positions_truth.json` (the same facts the game would compute, at depth 18), so it doesn't need Stockfish. There, the quiz mostly measures whether the LLM **repeats the facts faithfully**; the comment shows whether it **explains** them well.

```bash
./run_chess.sh bench --limit 5        # quick check
./run_chess.sh bench                  # the 30 positions, both modes, with mistral-small3.2:24b
```
Optional: `--models a,b` runs the same test with several models, and `--also-load MODEL` keeps another model loaded during the test, to measure whether two models fit together.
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

Every function, with its parameters, types and return values: [CHESS_REFERENCE.md](CHESS_REFERENCE.md).


| File | Role |
|---|---|
| `chess_game/__main__.py`, `gui.py` | Game window (from `motor`) + Chessmate panel (comments, questions). LLM calls run in a background thread |
| `chess_game/game.py` | Game state and Stockfish opponent (from `motor`); finds Stockfish (`STOCKFISH_PATH`, PATH, `/usr/games`) |
| `chess_game/commentator.py` | The two roles: what the LLM is told, comment, quiz, questions about the game |
| `chess_game/french.py` | Moves and positions in French words ("cavalier de g1 en f3"), material, game phase |
| `chess_game/analysis.py` | Stockfish review of a move (evaluation, quality as on lichess, good moves): live in the game, stored for the benchmark |
| `chess_game/facts.py` | That review written as French facts for the LLM (mode `stockfish`) |
| `chess_game/score.py`, `bench.py`, `truth.py` | Scoring, benchmark, correct answers |
| `chess_config.toml` | Models and prompts of the two roles |
| `run_chess.sh`, `setup_alienware.sh` | Start / install |
| `tests/test_chess.py`, `tests/test_chess_stockfish.py` | 20 tests, without Ollama or GPU. Two use the real Stockfish if it is installed |

## Status

- **Tested on a development PC (no LLM, no GPU):**
  - all tests pass;
  - the game window ran with a fake LLM: the comment and the answer appeared, and Stockfish replied;
  - in `stockfish` mode, the live analysis reached the LLM in under 0.1 s (`f3` correctly classed as an inaccuracy).
- **Not run yet on the Alienware:** `setup_alienware.sh` with the chess packages, the game window, and the benchmark with a real model. That is the next step: `./run_chess.sh bench` gives one report comparing **both approaches** with Mistral Small 24B.
- **The comment only covers your moves.** Commenting Chessmate's own moves needs a different prompt ("explain your move").
- **Chessmate owns its moves.** The moves Stockfish chooses are presented to the LLM as Chessmate's own ("toi"), the human's as "le joueur", in every prompt (comment and questions): the move list, the last move of each side, "Tes pièces" / "Pièces du joueur", and the Stockfish facts ("tu (Blancs) peux faire échec et mat"). A fixed rule tells the LLM that the player's "mon coup" means the player's move and "ton coup" means Chessmate's, and never to mention Stockfish. Same convention as Sacha's `context_builder.py`. The window also says "Chessmate réfléchit…" / "Chessmate a gagné."
