# Chess game against Chessmate: a partner, not a commentator

You play against Chessmate in the team's game window (taken from branch `motor`). Its moves are chosen by Stockfish, but presented to the LLM as its own; its words come from the LLM (through Ollama). Chessmate behaves like **a friend playing against you**:
- it **mostly just plays**: its move comes after about 5 s (`[game] move_delay_s`; less with a short time control, so it never loses on time);
- **sometimes, not often**, it says a word about a move: yours (12 % of ordinary moves, 50 % after a blunder, a mistake, a check, a big capture or a promotion) or its own (10 %); never within 40 s of its last remark. The end of the game always gets a sentence;
- **while you think** and nobody says anything for 30 to 60 s (random), it **sometimes** (70 %) starts a conversation by itself, about the game, chess or anything else, once, then waits for you to do something;
- **when you ask for it** ("analyse la position", "pourquoi c'était mauvais ?", "je joue quoi ?", "qui est mieux ?"…), it answers **like an analyst**, in 3 to 5 precise sentences. In mode `stockfish` it then gets Stockfish's facts: your last move (quality, better moves, other good moves, likely line) and, once it has answered, the position now (who is better, your best move, likely line). When it is your turn it also gets **the list of your legal moves** and may only suggest one of them (no castling through a bishop, no blocked pawn). Its analysis is then **checked before it is shown**: every move it suggests is tested with python-chess; if one is impossible, it rewrites its answer once, told why ("petit roque impossible : fou en f1"); still wrong, those sentences are removed. So an analysis appears all at once, not word by word, and the terminal says when a correction happened;
- you can **talk to it** at any time (text field under the board). Everything (its remarks, its questions, your answers) is in **one memory**, so it knows what it asked you.

**In the window** (sidebar):

| Setting | Choices | Effect |
|---|---|---|
| **Difficulté** (next game) | Débutant, Intermédiaire, Avancé, Expert | Stockfish's strength **and Chessmate's tone**: *Débutant* patient, encouraging, simple words; *Intermédiaire* friendly, common chess terms; *Avancé* technical, as an equal; *Expert* concise, technical, competitive |
| **Cadence** (next game) | Sans pendule, 3 min + 2 s, 5 min, 10 min, 15 min + 10 s, 30 min | two live clocks top right (the running one is highlighted, red under 30 s). A clock starts after the first move; the increment is added after each move; **out of time = game lost**. Chessmate knows the clocks and can mention them |

The numbers are in `[talk]` and `[game]` of [chess_config.toml](chess_config.toml). When it stays quiet, the terminal says why (`[Chessmate se tait après votre coup (bon)]`).

A **benchmark** measures, on 30 test positions, whether the LLM understands the position correctly, using Stockfish's answers as the reference. It uses a separate role (the commentator), which comments one move at a time.

## Two branches, two approaches

| Branch | What the LLM receives | Question it answers |
|---|---|---|
| `feature/chess-llm-alone` | the position (FEN + list of pieces), the moves played, the last move in words | Can the LLM understand and comment the game **by itself**? |
| `feature/chess-llm-stockfish` (**this one**, contains both modes) | the same, **plus Stockfish's analysis** turned into French facts (evaluation, move quality, better move, threats, material) | Does the comment become reliable when the LLM only has to **put the engine's facts into words**? |

This branch is built on top of `feature/chess-llm-alone` and keeps its mode, so a single benchmark run compares both approaches on the same test set. In the game, `--mode` chooses (default: `stockfish`).

In `stockfish` mode, a **second Stockfish** analyses each of your moves (depth 14 by default, `[analysis] depth`, about 0.1–0.5 s), so Chessmate's moves are never delayed. The move quality also makes a remark more likely (blunder, mistake: 50 % instead of 12 %). The LLM receives, under the position, facts like:
```
Qualité du coup du joueur : une gaffe (une grosse erreur qui change le cours de la partie).
Avant son coup : la partie est équilibrée.
Après son coup : tu (Blancs) peux faire échec et mat en 1 coup.
Le meilleur coup du joueur aurait été : pion de g7 en g6.
Ta meilleure réponse possible maintenant (ne promets pas de la jouer) : dame de h5 prend le pion en f7, échec et mat.
Matériel après son coup : matériel égal.
Phase de jeu : ouverture.
```

## Two roles, one model

| Role | Does | Setting |
|---|---|---|
| **partner** | Chessmate in the game: reacts when it wants, talks about anything, answers you (persona of `chat_config.toml` + `[partner] rules`) | `[partner] model` in [chess_config.toml](chess_config.toml) |
| **commentator** | the benchmark only: comments one move, answers the quiz | `[commentator] model` |

**Both roles use the same model, `mistral-small3.2:24b`.** Ollama loads a model only once per name, so the two roles share one copy in GPU memory: **~15 GB, not 30**. Each role only has its own prompt and settings (temperature, answer length).

| Setup | GPU memory |
|---|---|
| **one 24B model for both roles (chosen)** | ~15 GB |
| + Whisper large-v3, once the voice is added to the game | ~19–20 GB |
| *optional test:* 24B partner + a separate 8B commentator | ~21 GB (~25 GB with Whisper: no longer fits) |

Giving a role a different model name is still possible (`--model` for the game, `--models` for the benchmark), but it loads a second model.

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
./run_chess.sh --no-llm                                 # only the game, Chessmate silent
./run_chess.sh --model other-model                      # another Ollama model for Chessmate
./run_chess.sh --voice local                            # push-to-talk with the laptop's microphone
./run_chess.sh --voice off                              # no push-to-talk button
```
Everything Chessmate says also appears in the terminal, with its timings.

### Talking with your voice (push-to-talk)
Under the Chessmate panel, the button **"Maintenir pour parler (micro du robot)"**: hold it, speak in French, release. Whisper turns what you said into text, and it is asked to Chessmate exactly like a typed question (advice and analysis included).

By default the audio comes from the **robot's microphone** (`[voice] source = "robot"` in `chess_config.toml`). On the robot, start the streamer once (same as for the voice chat, see [README.md](README.md)):
```bash
bash /opt/booster/RTCCli/bin/load_device.sh
python3 mic_streamer.py --host <laptop-IP> --port 5005
```
The robot streams all the time, but the game keeps the audio **only while the button is held**: nothing else is recorded or transcribed. If the robot sends nothing, the button says so instead of recording.
- Whisper uses the `[asr]` settings of `chat_config.toml` (by default `large-v3` on the GPU, ~3.5 GB, next to the LLM's ~15 GB). It loads in the background at start: the button turns green when it is ready.
- Don't run `./run_chat.sh --source robot` at the same time: both listen on port 5005.
- Presses shorter than 0.3 s are ignored, and speech is cut after 30 s (`min_press_s`, `max_press_s`).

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
| `chess_game/__main__.py`, `gui.py` | Game window (from `motor`) + Chessmate panel, clocks, move delay. Decides when Chessmate talks (after your move or its own, after a silence, at the end); LLM calls run in a background thread |
| `chess_game/partner.py` | Chessmate as a partner: the talk rules (`TalkPolicy`), analysis on demand (`wants_analysis`, `position_facts`), the tone per level (`TONES`), what the LLM is told, one memory for everything |
| `chess_game/voice.py` | Push-to-talk: keeps the microphone audio (robot or laptop) only while the button is held; Whisper comes from `chessmate_chat` |
| `chess_game/clock.py` | The chess clock (`ChessClock`) and the time controls (`CONTROLS`) |
| `chess_game/legality.py` | Finds the moves Chessmate suggests in its words and checks they are legal, with the reason when they are not |
| `chess_game/game.py` | Game state and Stockfish opponent (from `motor`); finds Stockfish (`STOCKFISH_PATH`, PATH, `/usr/games`) |
| `chess_game/commentator.py` | Settings of both roles, and the benchmark's commentator (comment + quiz) |
| `chess_game/french.py` | Moves and positions in French words ("cavalier de g1 en f3"), material, game phase |
| `chess_game/analysis.py` | Stockfish review of a move (evaluation, quality as on lichess, good moves): live in the game, stored for the benchmark |
| `chess_game/facts.py` | That review written as French facts for the LLM (mode `stockfish`) |
| `chess_game/score.py`, `bench.py`, `truth.py` | Scoring, benchmark, correct answers |
| `chess_config.toml` | Models and prompts of the two roles |
| `run_chess.sh`, `setup_alienware.sh` | Start / install |
| `tests/test_chess.py`, `tests/test_chess_stockfish.py`, `tests/test_partner.py`, `tests/test_voice.py` | 43 tests, without Ollama, GPU or microphone. Two use the real Stockfish if it is installed |

## Status

- **Tested on a development PC (no LLM, no GPU):**
  - all tests pass;
  - the game window ran with a fake LLM: the comment and the answer appeared, and Stockfish replied;
  - in `stockfish` mode, the live analysis reached the LLM in under 0.1 s (`f3` correctly classed as an inaccuracy).
- **Not run yet on the Alienware:** `setup_alienware.sh` with the chess packages, the game window, and the benchmark with a real model. That is the next step: `./run_chess.sh bench` gives one report comparing **both approaches** with Mistral Small 24B.
- **Not tested with the real model yet:** the partner (when to talk, off-topic remarks, questions while you think, analysis modes, tones, clocks) was tested with a fake LLM and the real Stockfish. How natural it sounds with Mistral needs a live game: tune `[talk]` and `[partner] rules` from there.
- **Chessmate owns its moves.** The moves Stockfish chooses are presented to the LLM as Chessmate's own ("toi"), the human's as "le joueur", in every prompt (comment and questions): the move list, the last move of each side, "Tes pièces" / "Pièces du joueur", and the Stockfish facts ("tu (Blancs) peux faire échec et mat"). A fixed rule tells the LLM that the player's "mon coup" means the player's move and "ton coup" means Chessmate's, and never to mention Stockfish. Same convention as Sacha's `context_builder.py`. The window also says "Chessmate réfléchit…" / "Chessmate a gagné."
