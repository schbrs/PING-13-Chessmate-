# Chess pipeline — code reference

Every file of the chess game against Chessmate: what it does, where it sits in the pipeline, and each function with its parameters (and types), what it returns, and where the result goes.

- Written from branch `feature/chess-llm-stockfish`, which contains both approaches.
- Items marked **[stockfish]** exist only on that branch. Everything else is identical on `feature/chess-llm-alone`.
- For installing and running, see [CHESS.md](CHESS.md).

**Type conventions** (from `python-chess`):

| Type | Meaning |
|---|---|
| `chess.Board` | a position, with the moves that led to it (`move_stack`) |
| `chess.Move` | a move (`e2e4`) |
| `chess.Color` | a `bool`: `chess.WHITE == True`, `chess.BLACK == False` |
| `chess.Square` | an `int`, 0 = a1 … 63 = h8 |
| `cp` | centipawns, 100 = one pawn of advantage |

---

## 1. The pipeline at a glance

### In the game (`python -m chess_game`)
```
__main__.main()
  ├─ reads chess_config.toml ............................ commentator.load_config()
  ├─ starts Stockfish (Chessmate's moves) ............... game.StockfishEngine
  ├─ [stockfish] starts a 2nd Stockfish (analysis) ...... game.StockfishEngine + analysis.Analyzer
  ├─ builds Chessmate's voice ........................... commentator.make_llm(cfg, "partner") → partner.Partner
  └─ opens the window ................................... gui.ChessApp(…, partner, TalkPolicy.from_config(cfg["talk"]),
                                                            level, clock, move_delay_s  ← [game])

You click a move ─► ChessApp.click_board()
  ├─ Game.play(move) ──► position before the move (chess.Board)
  ├─ on_player_move(before, move) ──► LLM thread: player_move_job()
  │     ├─ [stockfish] Partner.analyse(): Analyzer.review() → facts.facts_text()  (quality + facts)
  │     ├─ partner.speak_after_player_move() decides: talk (rarely) or stay quiet
  │     └─ Partner.player_move() ──► OllamaChat.stream() ──► speak() ──► llm_queue ──► write_talk() ──► panel + terminal
  └─ request_engine_move() ──► engine thread: StockfishEngine.best_move()
        └─ poll_engine(): waits for the move AND move_delay() (~5 s) ──► Game.play(), ChessClock.moved()
              └─ own_move_job(): speak_after_own_move() decides (rarely; always at the end) ──► Partner.own_move()

Every 100 ms ─► ChessApp.tick(): redraws the clocks; out of time ──► time_out_job() ──► Partner.time_out()
Every second ─► ChessApp.check_idle(): your turn, 30–60 s of silence, 70 % ──► idle_job() ──► Partner.start_topic()
You type ─► ChessApp.ask() ──► ask_job() ──► Partner.ask(): an analysis request ("pourquoi", "analyse"…) gets
            ANALYST + [stockfish] Partner.position_facts() (Analyzer.review() → facts_text / deep_facts_text / now_facts_text)

You type something ─► ChessApp.ask() ──► LLM thread: ask_job() ──► Partner.ask() ──► panel + terminal
```
All of Chessmate's replies, and what you type, go into the same `Partner.conversation`, so it remembers its own remarks and questions.

### In the benchmark (`python -m chess_game.bench`)
```
positions.json ──(truth.main, Stockfish depth 18, run once)──► positions_truth.json
bench.main()
  ├─ truth.load() ──► 30 entries (board before the move, move, Stockfish's answers)
  ├─ for each model: OllamaChat.check_model(), unload the other models, warmup()
  │   └─ for each mode (alone, [stockfish]) and each position: run_position()
  │        ├─ Commentator.comment() ──► score.score_comment()
  │        └─ Commentator.quiz()    ──► score.score_quiz()
  ├─ summarize() + OllamaChat.loaded_models() (GPU memory)
  └─ write_report() ──► chess_game/reports/<date>-chess-bench.md and .json
```

### Threads in the game
| Thread | Runs | Talks to the window through |
|---|---|---|
| Tk main thread | window, clicks, drawing, `write_talk()` | — |
| engine thread (`ChessApp.executor`, 1 worker) | `StockfishEngine.best_move()` | a `Future`, polled every 70 ms by `poll_engine()` |
| microphone thread (`PushToTalk._listen`, daemon) | reads the robot's (or laptop's) audio all the time, keeps it only while the button is held | `PushToTalk.release()` (with a lock) |
| voice thread (`ChessApp.voice_executor`, 1 worker) | `prepare_voice()` (loads Whisper), `transcribe_job()` | `llm_queue`: `("heard", text)` and `("voice", "")` |
| LLM thread (`ChessApp.llm_executor`, 1 worker) | `prepare_llm()`, `player_move_job()`, `own_move_job()`, `idle_job()`, `time_out_job()`, `ask_job()`, `Partner.reset()`, and the Stockfish analysis **[stockfish]** | `llm_queue` (`queue.Queue`), drained every 50 ms by `drain_llm_queue()` |

Tkinter is only touched from the main thread. The other threads only put messages in the queue.

---

## 2. `chess_game/__main__.py` — start the game

**Purpose:** entry point of `python -m chess_game` (called by `run_chess.sh`). It reads the settings, starts Stockfish, builds Chessmate's voice and opens the window.

### `parse_args(argv=None) -> argparse.Namespace`
| Parameter | Type | Meaning |
|---|---|---|
| `argv` | `list[str] \| None` | command-line arguments; `None` = the real ones (`sys.argv`) |

**Returns:** a `Namespace`, used by `main()`, with:
- `config: str`: path of `chess_config.toml`;
- `model: str | None`: overrides `[partner] model`;
- `mode: str`: `"alone"` or `"stockfish"`; the default is the last of `MODES`, so `"stockfish"` on branch 2;
- `no_llm: bool`: play with Chessmate silent;
- `voice: str | None`: `"robot"`, `"local"` or `"off"`, overrides `[voice] source`.

### `main(argv=None) -> int`
| Parameter | Type | Meaning |
|---|---|---|
| `argv` | `list[str] \| None` | passed to `parse_args()` |

**What it does:**
1. Loads the config, applying `--model` and `--voice`.
2. Creates a hidden `tk.Tk()` and starts Chessmate's engine, `StockfishEngine(find_stockfish())`. If Stockfish is missing, it shows an error box and returns `1`.
3. Unless `--no-llm`:
   - **[stockfish]** In mode `stockfish`, it starts a **second** `StockfishEngine` and an `Analyzer(..., depth=[analysis] depth)`. `Analyzer.review` becomes the `review` function given to the `Partner`.
   - It builds `Partner(make_llm(cfg, "partner"), persona(), [partner] rules, mode, review)`.
4. Unless `--no-llm` or `[voice] source = "off"`, builds `voice` = the `[voice]` section plus `asr` = the `[asr]` section of `chat_config.toml`.
5. Creates `ChessApp(root, engine, partner, TalkPolicy.from_config(cfg["talk"]), level, clock, move_delay_s, voice)` (`level`, `clock`, `move_delay_s` from `[game]`) and runs `root.mainloop()`. **[stockfish]** When the window closes, it closes the analysis Stockfish.

**Returns:** the exit code, `0` (OK) or `1` (Stockfish not found), given to `sys.exit()`.

---

## 3. `chess_game/gui.py` — the window

**Purpose:** the game window.
- **From `motor`:** the board, the side panel and the move handling come from the team's prototype (branch `motor`).
- **New:** the "Chessmate" panel under the board, the background LLM thread, **when Chessmate talks** (sometimes after your move or its own, while you think, at the end, when you write to it), the **clocks**, the **move delay**, and the "Cadence" choice.

**Constants:** `BG`, `PANEL`, `LIGHT`, `DARK`, `SELECT`, `LAST_LIGHT`, `LAST_DARK`, `TEXT`, `MUTED`, `ACCENT` (`str`, hex colours); `UI_FONT`, `UI_FONT_MONO` (DejaVu fonts, installed on Ubuntu).

### `class ChessApp`
#### `__init__(root, engine, partner=None, policy=None, level="Débutant", clock="10 min", move_delay_s=5.0, voice=None)`
`voice: dict | None`: the `[voice]` settings plus `"asr"` (Whisper settings); `None`, no `partner` or `source = "off"` = no push-to-talk button.

| Parameter | Type | Meaning |
|---|---|---|
| `root` | `tk.Tk` | main window |
| `engine` | `game.StockfishEngine` | chooses Chessmate's moves |
| `partner` | `partner.Partner \| None` | Chessmate's voice; `None` = Chessmate silent |
| `policy` | `partner.TalkPolicy \| None` | when it talks; `None` = the defaults |
| `level` | `str` | key of `game.LEVELS`; an unknown value falls back to `"Débutant"`. Also Chessmate's tone |
| `clock` | `str` | key of `clock.CONTROLS` (time control at start); unknown → `"10 min"` |
| `move_delay_s` | `float` | Chessmate plays after about this long |

**Main attributes:**

| Attribute | Type | Role |
|---|---|---|
| `game` | `Game` | the current game |
| `executor` | `ThreadPoolExecutor` (1 worker) | runs Stockfish's moves |
| `llm_executor` | `ThreadPoolExecutor` (1 worker) | runs every LLM job, one after another |
| `llm_queue` | `queue.Queue[tuple[str, str]]` | messages `(kind, text)` from the LLM thread to the window (kinds below) |
| `llm_ready` | `bool` | `True` once the model is checked and loaded |
| `rng` | `random.Random` | the dice of `TalkPolicy` |
| `pending` | `int` | LLM jobs queued or running (no silence question while one is pending) |
| `turn_seq` | `int` | +1 at each move of yours and each new game; a job started for an older value is dropped |
| `clock` | `ChessClock \| None` | the clocks of the current game; `None` = no clock |
| `control` | `tk.StringVar` | the "Cadence" choice |
| `time_loser` | `chess.Color \| None` | who ran out of time |
| `turn_started` | `float` | when it became your turn (the silence is counted from there) |
| `move_delay_s`, `engine_started` | `float` | the delay, and when Stockfish was asked for its move |
| `last_spoke` | `float` | `time.monotonic()` when Chessmate last finished talking (`-inf` at start) |
| `last_activity` | `float` | when you last moved, wrote, or started a game |
| `idle_after` | `float` | silence (s) before Chessmate starts a conversation, drawn between `idle_min_s` and `idle_max_s` at each activity of yours |
| `idle_asked` | `bool` | it already started a conversation in this silence; reset by your next activity |
| `future` | `Future \| None` | Stockfish's move being computed |

**At startup:**
- it schedules `drain_llm_queue()`;
- it schedules `tick()` every 100 ms;
- with a `partner`, it sets `partner.level` and `partner.clock = clock_sentence`, submits `prepare_llm()` to the LLM thread and schedules `check_idle()` every second.

#### Board and moves (from `motor`, unchanged unless noted)
| Method | Parameters | Returns | Role |
|---|---|---|---|
| `build_ui()` | — | `None` | builds the widgets. **New:** the Chessmate panel (`talk_text: tk.Text`, `question: tk.StringVar`, button "Demander à Chessmate"; Enter also sends) |
| `square_at(col, row)` | `int`, `int` (0–7, screen grid) | `chess.Square` | screen cell → square, flipped when you play Black |
| `draw_board()` | — | `None` | redraws the board, legal targets and last move |
| `refresh()` | — | `None` | redraws, rebuilds the move list, updates the status ("Chessmate réfléchit…") and buttons |
| `click_board(event)` | `tk.Event` | `None` | selects a piece or plays a move. **New:** `before = self.game.play(move)`, `clock.moved()`, then `on_player_move(before, move)` before Chessmate's turn |
| `choose_promotion(moves)` | `list[chess.Move]` | `chess.Move \| None` | dialog to choose the promotion piece; `None` = cancelled |
| `new_game()` | — | `None` | new `Game` with the chosen colour and level. **New:** new `ChessClock` from "Cadence", `partner.level` = the level (tone), `turn_seq += 1` (pending remarks of the old game are dropped), `player_active()`, and `Partner.reset()` in the LLM thread (forgets the old game) |
| `claim_draw()` | — | `None` | claims a draw when allowed |
| `request_engine_move()` | — | `None` | if it is Chessmate's turn, submits `engine.best_move()` to `executor` and polls it |
| `poll_engine()` | — | `None` | every 70 ms: **new:** waits until the move is ready **and** `move_delay()` has passed; dropped if the game ended on time. Then `Game.play()`, `clock.moved()`, `turn_started`, `on_own_move()`, `refresh()`. On error, an error box and the "Réessayer le moteur" button |
| `retry_engine()` | — | `None` | restarts Stockfish after an error |

#### Clocks and delay (new)
| Method | Parameters | Returns | Role |
|---|---|---|---|
| `game_over()` | — | `bool` | mate, draw, claimed draw, or out of time |
| `move_delay()` | — | `float` | `move_delay_s`, or less with a clock: at most 1/30 of Chessmate's remaining time |
| `tick()` | — | `None` | every 100 ms: shows both clocks ("Vous 4:32", "Chessmate 0:09.4"), highlights the running one (red under 30 s). When one falls to 0: sets `time_loser`, stops the clock, and submits `time_out_job()` |
| `clock_sentence()` | — | `str`: `"Pendule : il te reste 4 min 12 s, il reste 3 min 05 s au joueur."` or `""` | given to the `Partner` as `partner.clock`, read at every LLM call |
| `time_out_job(seq, board, loser, color)` | `int`, `chess.Board`, `chess.Color`, `chess.Color` | `None` | LLM thread: `speak(Partner.time_out(…))` |

#### Chessmate (new)
| Method | Parameters | Returns | Runs in | Role |
|---|---|---|---|---|
| `prepare_llm()` | — | `None` | LLM thread | `llm.check_model()` then `llm.warmup()` (loads the model in GPU memory). Puts `("info", "Chessmate est prêt (…)")` or `("info", "Chessmate ne peut pas parler : …")`; sets `llm_ready` |
| `submit(job, *args)` | `Callable[..., None]`, its arguments | `None` | Tk thread | runs `job(*args)` in the LLM thread, counting it in `pending`; an exception becomes `("info", "Erreur : …")` |
| `player_active()` | — | `None` | Tk thread | you did something: `last_activity` = now, `idle_asked = False`, new `idle_after` |
| `on_player_move(before, move)` | `chess.Board` (before), `chess.Move` | `None` | Tk thread | `turn_seq += 1`, `player_active()`, submits `player_move_job()` |
| `player_move_job(seq, before, move, color)` | `int`, `chess.Board`, `chess.Move`, `chess.Color` (Chessmate's) | `None` | LLM thread | dropped if `seq` is old. **[stockfish]** `Partner.analyse()` (an analysis error is shown, Chessmate goes on without it). Then `speak_after_player_move(policy, …)`: if no, `("debug", "se tait après votre coup (…)")`; if yes, `speak(Partner.player_move(…))` |
| `on_own_move(before, move)` | `chess.Board` (before), `chess.Move` | `None` | Tk thread | submits `own_move_job()` |
| `own_move_job(seq, before, move, color)` | same | `None` | LLM thread | dropped if `seq` is old. `speak_after_own_move(policy, …)`: if yes (rarely, always when the move ends the game), `speak(Partner.own_move(…))`; otherwise Chessmate just plays |
| `check_idle()` | — | `None` | Tk thread, every second | if it is **your turn**, the game goes on, the silence since `max(last_activity, last_spoke, turn_started)` ≥ `idle_after`, nothing is pending and `idle_asked` is `False`: `idle_asked = True`, then with chance `idle_chance` submits `idle_job()` (else a `"debug"` line) |
| `idle_job(seq, board, color, quiet)` | `int`, `chess.Board`, `chess.Color`, `float` (seconds of silence) | `None` | LLM thread | `speak(Partner.start_topic(…))` unless `seq` is old |
| `ask()` | — (reads `question`) | `None` | Tk thread | empty or no `partner`: nothing. Not ready: info message. Otherwise `player_active()`, puts `("you", question)`, submits `ask_job()` with a copy of the board |
| `ask_job(question, board, color, status)` | `str`, `chess.Board`, `chess.Color`, `str` (time-out sentence or `""`) | `None` | LLM thread | `speak(Partner.ask(…))` |
| `speak(pieces)` | `Iterator[str]` | `None` | LLM thread | streams the reply into the queue: `("start", "")` at the first piece, `("piece", text)`, then `("end", "1er mot x s, réponse y s")`. `LlmError` becomes `("info", "Erreur du LLM : …")`. Sets `last_spoke` |
| `say_info(text)` | `str` | `None` | any | puts `("info", text)` |
| `drain_llm_queue()` | — | `None` | Tk thread, every 50 ms | empties `llm_queue` into `write_talk()` |
| `write_talk(kind, text)` | `str`, `str` | `None` | Tk thread | writes to the panel **and** prints to the terminal |
| `close()` | — | `None` | Tk thread | closes the window, stops the LLM thread without waiting, waits for Stockfish's move, closes Stockfish |

#### Push-to-talk (new)
| Method | Parameters | Returns | Runs in | Role |
|---|---|---|---|---|
| `prepare_voice()` | — | `None` | voice thread | `make_source()` (robot: opens the TCP server on `listen_port`), starts `PushToTalk`, loads Whisper with `make_transcriber()`, sets `voice_ready`. A failure becomes `("info", "Micro indisponible : …")`; the game goes on without voice |
| `mic_name()` | — | `str` | Tk thread | `"micro du robot"` or `"micro du PC"` |
| `update_talk_button()` | — | `None` | Tk thread | the button's text and colour: recording (red), transcribing, ready (green), loading |
| `voice_press()` | — | `None` | Tk thread (`<ButtonPress-1>`) | refuses (info line) if Whisper is not ready, a transcription is running, or no audio arrived in the last second; otherwise `player_active()` and `PushToTalk.press()` |
| `voice_release()` | — | `None` | Tk thread (`<ButtonRelease-1>`) | `PushToTalk.release()`; shorter than `min_press_s`: "Trop court"; otherwise submits `transcribe_job()` |
| `transcribe_job(pcm)` | `bytes` (16 kHz mono int16) | `None` | voice thread | `Transcriber.transcribe()`; puts `("heard", text)`, or "Je n'ai rien compris" when Whisper hears nothing; a `"debug"` line with the timings |
| `ask_text(question)` | `str` | `None` | Tk thread | what `ask()` did, for a typed question (`ask()` reads the entry) or a heard one |

**Queue message kinds (`kind`):**
- `"start"`: begins a "Chessmate :" line;
- `"piece"`: a piece of text;
- `"end"`: timings in grey;
- `"you"`: what you typed;
- `"info"`: a grey `[…]` line;
- `"debug"`: terminal only, why Chessmate stayed quiet (`[Chessmate se tait après votre coup (bon)]`);
- `"heard"`: what Whisper heard, asked with `ask_text()` (not written directly);
- `"voice"`: refresh the push-to-talk button.

---

## 4. `chess_game/game.py` — game state and Stockfish opponent

**Purpose:** chess rules and the Stockfish opponent, with no interface. It comes from `motor`, with two changes:
- Stockfish is also searched in the Linux places;
- `play()` returns the position before the move.

**Constants:**

| Name | Type | Value |
|---|---|---|
| `HERE` | `Path` | this folder |
| `LEVELS` | `dict[str, tuple[int, float]]` | level → (Stockfish "Skill Level" 0–20, thinking time in s): `Débutant (0, 0.30)`, `Intermédiaire (5, 0.65)`, `Avancé (12, 1.0)`, `Expert (20, 1.5)` |

### `class Game`
#### `__init__(human_color=chess.WHITE)`
| Parameter | Type | Meaning |
|---|---|---|
| `human_color` | `chess.Color` | your colour |

**Attributes:**
- `board: chess.Board`: starting position;
- `human_color: chess.Color`;
- `history: list[str]`: every move, in standard notation.

| Member | Parameters | Returns | Used by |
|---|---|---|---|
| `human_turn` (property) | — | `bool`: is it your turn? | `ChessApp` |
| `play(move)` | `chess.Move` | `chess.Board`: **a copy of the position before the move**, with its move stack. Raises `ValueError` if the move is illegal | `ChessApp.click_board()`, which passes it to `on_player_move()`; `ChessApp.poll_engine()`, which passes it to `on_own_move()` |
| `possible_moves(square)` | `chess.Square` | `list[chess.Move]`: legal moves from that square | `ChessApp.draw_board()`, `click_board()` |
| `outcome()` | — | `chess.Outcome \| None`: `None` while the game goes on | `ChessApp.refresh()` and click checks |

### `find_stockfish() -> pathlib.Path`
Finds the Stockfish executable. It looks, in this order:
1. `STOCKFISH_PATH` (environment variable);
2. `stockfish` in the `PATH`;
3. `/usr/games/stockfish` (where the Ubuntu package puts it);
4. `/usr/local/bin/stockfish`.

**Returns:** the path. **Raises** `FileNotFoundError`, with install instructions, if nothing is found.
**Used by:** `StockfishEngine()` (default), `__main__.main()`, `ChessApp.retry_engine()`, the tests.

### `class StockfishEngine`
#### `__init__(executable=None, threads=2, hash_mb=64)`
| Parameter | Type | Meaning |
|---|---|---|
| `executable` | `str \| Path \| None` | `None` = `find_stockfish()` |
| `threads` | `int` | processor threads, capped at the machine's count |
| `hash_mb` | `int` | Stockfish memory (MB) |

**Attributes:**
- `engine: chess.engine.SimpleEngine`: the UCI connection. `Analyzer` uses it directly;
- `name: str`, e.g. `"Stockfish 19"`.

**Raises** `RuntimeError` if the program is not Stockfish.

| Method | Parameters | Returns | Notes |
|---|---|---|---|
| `best_move(board, level, game_id=None)` | `chess.Board`, `str` (key of `LEVELS`), `object \| None` (identifies the game for Stockfish) | `chess.Move` | raises `ValueError` if the game is over, `RuntimeError` if Stockfish returns an illegal move. Called in `ChessApp.executor` |
| `close()` | — | `None` | quits Stockfish cleanly, or kills it |

---

## 5. `chess_game/commentator.py` — settings and the benchmark's commentator

**Purpose:** loads the settings of both roles, and the benchmark's commentator.
- **Commentator:** comments one move and answers the quiz, in mode `"alone"` or **[stockfish]** `"stockfish"`. Used by the benchmark only; the game uses `partner.Partner`.
- **persona():** the voice chat's persona, used by the game's `Partner`.

**Constants:**

| Name | Type | Meaning |
|---|---|---|
| `DEFAULT_CONFIG` | `str` | path of `laptop_chat/chess_config.toml` |
| `MODES` | `tuple[str, ...]` | `("alone",)` on branch 1, `("alone", "stockfish")` on branch 2 |
| `DEFAULTS` | `dict[str, dict]` | default settings, overwritten by the TOML: `ollama`, `partner`, `talk`, `commentator`, `game`, **[stockfish]** `analysis` (`depth = 14`) |
| `QUIZ_SYSTEM`, `QUIZ_QUESTION` | `str` | system prompt and question of the quiz (JSON with `avantage`, `qualite`, `meilleur_coup`) |
| `STOCKFISH_INTRO` **[stockfish]** | `str` | sentence placed before the facts: "Ton analyse de ce coup (calculs fiables : appuie-toi dessus, ne les contredis pas…)". It never says "Stockfish": the analysis is presented as Chessmate's own |

### `load_config(path=DEFAULT_CONFIG, overrides=None) -> dict`
| Parameter | Type | Meaning |
|---|---|---|
| `path` | `str \| None` | TOML file; missing or `None` = defaults only |
| `overrides` | `dict[tuple[str, str], Any] \| None` | e.g. `{("commentator", "model"): "ministral-3:8b"}`; `None` values are ignored |

**Returns:** the settings as `dict[section][key]`. **Used by:** `__main__.main()`, `bench.main()`, the tests.

### `make_llm(cfg, role) -> OllamaChat`
| Parameter | Type | Meaning |
|---|---|---|
| `cfg` | `dict` | from `load_config()` |
| `role` | `str` | `"commentator"` or `"partner"` |

**Returns:** an `OllamaChat` with the role's model, `temperature`, `num_predict`, `num_ctx`, and the `[ollama]` host, `keep_alive` and `timeout_s`. It goes into `Commentator` (benchmark) or `Partner` (game).

### `position_context(board_before, move, chessmate_color) -> str`
| Parameter | Type | Meaning |
|---|---|---|
| `board_before` | `chess.Board` | position **before** the move, with its move stack |
| `move` | `chess.Move` | the move to comment |
| `chessmate_color` | `chess.Color` | the side Chessmate plays (the player is the other one) |

**Returns:** the French text that describes the game to the LLM:
- who plays which side ("Tu es Chessmate et tu joues les Blancs ; le joueur joue les Noirs.");
- `french.OWNERSHIP_RULE` (who "toi", "mon coup", "ton coup"… refer to);
- the moves played so far, one per line, each with its owner (`french.owned_moves_text`);
- the FEN;
- the pieces: "Tes pièces" and "Pièces du joueur" (`french.owned_pieces_text`);
- the move, in notation **and** in words (`french.move_words`).

**Used by:** `Commentator.context()`. This is **all the LLM sees in mode `alone`**.

### `class Commentator`
#### `__init__(llm, system_prompt, mode="alone", review=None)`
| Parameter | Type | Meaning |
|---|---|---|
| `llm` | `OllamaChat` | the commentator model |
| `system_prompt` | `str` | `[commentator] system_prompt` (leading and trailing blank lines removed) |
| `mode` | `str` | one of `MODES`; anything else raises `ValueError` |
| `review` **[stockfish]** | `Callable[[chess.Board, chess.Move], MoveReview] \| None` | gives Stockfish's review of a move. **In the game:** `Analyzer.review`, live. **In the benchmark:** a lookup in `positions_truth.json`. Required in mode `stockfish` (`ValueError` otherwise) |

| Method | Parameters | Returns | Where the result goes |
|---|---|---|---|
| `facts(board_before, move)` **[stockfish]** | `chess.Board`, `chess.Move` | `str`: `facts.facts_text(self.review(...))`, **cached** per (FEN, move) so the comment and the quiz analyse once | `context()` |
| `context(board_before, move, chessmate_color)` | `chess.Board`, `chess.Move`, `chess.Color` | `str`: `position_context()`, plus `STOCKFISH_INTRO` + `facts()` in mode `stockfish` | `comment_messages()`, `quiz()` |
| `comment_messages(board_before, move, chessmate_color)` | same | `list[dict]`: `[{"role": "system", …}, {"role": "user", context + "Commente ce coup pour le joueur."}]` | `comment()` |
| `comment(board_before, move, chessmate_color)` | same | `Iterator[str]`: the comment, piece by piece (`OllamaChat.stream`). Raises `LlmError`; **[stockfish]** can also raise a Stockfish error from `review` | `bench.run_position()` → `score_comment()` |
| `quiz(board_before, move, chessmate_color)` | same | `tuple[dict \| None, str]`: (answer parsed by `parse_json()`, `None` if it is not JSON; raw text). Asked with `format="json"` and `temperature = 0` | `bench.run_position()` → `score_quiz()` (benchmark only) |

### `parse_json(raw) -> dict | None`
| Parameter | Type | Meaning |
|---|---|---|
| `raw` | `str` | the LLM's text |

**Returns:** the JSON object. If there is text around it, the first `{…}` is used. Returns `None` if there is no JSON object, or if it's a list. **Used by:** `Commentator.quiz()`.

### `persona() -> str`
**Returns:** `[llm] system_prompt` of `chat_config.toml`, the same persona as the voice chat (talks about anything). **Used by:** `__main__.main()`, which gives it to `Partner`.

---

## 5b. `chess_game/partner.py` — Chessmate as a chess partner

**Purpose:** Chessmate's voice in the game. It is not a commentator: it mostly plays and chats. Sometimes, not often, it says a word about your move or its own; while you think it starts conversations by itself, about chess or anything else; when you ask for it, it answers **like an analyst**. It keeps **one memory** (its remarks, its questions, your messages). Its tone (`TONES`, from the level) changes with each new game. Messages starting with `[Partie]` or `[Silence]` are information for the LLM, not your words; the `[partner] rules` say so.

**Constants:**
- `BAD = ("gaffe", "erreur")`; `NOTABLE = ("échec", "grosse prise", "promotion")`;
- `FACTS_INTRO` **[stockfish]** (facts after your move), `ANALYSIS_INTRO` **[stockfish]** (facts for an analysis);
- `IDLE` (you are thinking, `{seconds}` of silence: start a conversation about the game, chess or anything else);
- `PLAYER_MOVE[notable]` (react in one sentence / a small natural sentence about the move or the game), `OWN_MOVE` (a small sentence about its own move, without revealing its plan), `ANALYST` (answer like an analyst, 3–5 sentences, from the facts);
- `ANALYSIS_WORDS`: what makes a message an analysis request ("analyse", "pourquoi", "explique", "conseil", "meilleur coup", "je joue quoi", "qui est mieux", "erreur"…).

### `@dataclass TalkPolicy` — when Chessmate talks on its own (`[talk]`)
| Field | Type | Default | Meaning |
|---|---|---|---|
| `move_chance` | `float` | 0.12 | chance of a word after an ordinary move of yours |
| `notable_chance` | `float` | 0.5 | … after a blunder or mistake **[stockfish]**, a check, a big capture or a promotion |
| `own_move_chance` | `float` | 0.1 | chance of a word about its own move |
| `min_gap_s` | `float` | 40 | no remark on a move sooner than this after it last spoke (the end of the game excepted) |
| `idle_min_s`, `idle_max_s` | `float` | 30, 60 | while you think: silence before it may start a conversation, random between the two |
| `idle_chance` | `float` | 0.7 | then it does so only with this chance |

| Method | Parameters | Returns | Used by |
|---|---|---|---|
| `from_config(section)` (class method) | `dict` (`[talk]` of the TOML) | `TalkPolicy`; unknown keys are ignored, values become `float` | `__main__.main()` |
| `idle_delay(rng)` | `random.Random` | `float`, uniform between `idle_min_s` and `idle_max_s` | `ChessApp.player_active()` |

### `TONES` — the tone per level
`dict[str, str]`, one instruction per key of `game.LEVELS` (`DEFAULT_TONE = "Débutant"`): *Débutant* patient, encouraging, simple words, basic ideas; *Intermédiaire* friendly, a bit teasing, common chess terms; *Avancé* technical, as an equal; *Expert* concise, technical, competitive. Added to the system prompt as "Ton à adopter (niveau …) : …".

### Functions
| Function | Parameters | Returns | Used by |
|---|---|---|---|
| `event_of(board_before, move)` | `chess.Board`, `chess.Move` | `str \| None`: `"fin"` (game over), `"échec"`, `"grosse prise"` (queen or rook taken), `"promotion"`, `"prise"`, `"roque"`, or `None` | `speak_after_player_move()`, `speak_after_own_move()`, `Partner.player_move()` |
| `speak_after_player_move(policy, board_before, move, quality, since_last_s, rng)` | `TalkPolicy`, `chess.Board`, `chess.Move`, `str \| None` (**[stockfish]** quality), `float` (s since Chessmate last spoke), `random.Random` | `bool`. **Always** `True` if the move ends the game. Otherwise `False` within `min_gap_s`, else `notable_chance` for a `NOTABLE` event or a `BAD` quality, `move_chance` for the rest | `ChessApp.player_move_job()` |
| `speak_after_own_move(policy, board_before, move, since_last_s, rng)` | `TalkPolicy`, `chess.Board`, `chess.Move`, `float`, `random.Random` | `bool`. **Always** `True` if the move ends the game; otherwise `False` within `min_gap_s`, else `own_move_chance` | `ChessApp.own_move_job()` |
| `wants_analysis(question)` | `str` | `bool`: the message contains one of `ANALYSIS_WORDS` (case and apostrophe insensitive) | `Partner.ask()` |
| `result_words(board, chessmate_color)` | `chess.Board`, `chess.Color` | `str`: `"La partie est finie (échec et mat) : tu as gagné."`, `"… le joueur a gagné."`, `"La partie est finie : match nul."`, or `""` | `game_context()`, `Partner.player_move()`, `own_move_ends_game()` |
| `time_out_words(loser, chessmate_color)` | `chess.Color`, `chess.Color` | `str`: `"La partie est finie : le temps du joueur est écoulé, tu as gagné au temps."` or `"… ton temps est écoulé, le joueur a gagné au temps."` | `Partner.time_out()`, `ChessApp.ask()` |
| `game_context(board, chessmate_color, status="", clock="")` | `chess.Board`, `chess.Color`, `str` (replaces the turn/result line), `str` (clock sentence) | `str`: which side Chessmate plays, `french.OWNERSHIP_RULE`, every move with its owner, each side's last move, "Tes pièces" / "Pièces du joueur", whose turn it is (or `status`, or the result), the clocks, the FEN | `Partner.system_text()` |

### `class Partner`
#### `__init__(llm, persona, rules, mode="alone", review=None, max_turns=8)`
| Parameter | Type | Meaning |
|---|---|---|
| `llm` | `OllamaChat` | the `[partner]` model |
| `persona` | `str` | `commentator.persona()`: the voice chat's persona |
| `rules` | `str` | `[partner] rules`: a friend playing against you, not a commentator; mostly silent on moves; an analyst when asked |
| `mode` | `str` | one of `MODES`; anything else raises `ValueError` |
| `review` **[stockfish]** | `Callable[[chess.Board, chess.Move], MoveReview] \| None` | `Analyzer.review`. Required in mode `stockfish` |
| `max_turns` | `int` | exchanges kept in memory |

**Attributes:**
- `system_prompt: str` (persona + rules);
- `conversation: Conversation` (the one memory, forgotten after 1 h of silence);
- set by the window, read at every call:
  - `level: str` (tone);
  - `debug: Callable[[str], None] | None` (a line for the terminal, e.g. a corrected analysis);
  - `clock: Callable[[], str] | None` (clock sentence).

| Method | Parameters | Returns | Where the result goes |
|---|---|---|---|
| `analyse(board_before, move)` | `chess.Board`, `chess.Move` | `tuple[str \| None, str]`: **[stockfish]** (quality, `facts_text()`); `(None, "")` in mode alone | `ChessApp.player_move_job()` |
| `position_facts(board, chessmate_color)` | `chess.Board` (now), `chess.Color` | `str`, **[stockfish]** only (`""` in mode alone or before the first move). If the last move is yours: "Le dernier coup du joueur :" + `facts_text()` + `deep_facts_text()` (1 review). If Chessmate has answered: "Le dernier coup du joueur (avant ta réponse) :" + `facts_text(…, reply=False)`, then `now_facts_text()` from the review of Chessmate's move (2 reviews, ~0.2–1 s) | `ask()` |
| `system_text(board, chessmate_color, status="")` | `chess.Board`, `chess.Color`, `str` | `str`: system prompt + "Ton à adopter (niveau …)" + `game_context(…, clock())` | `_say()` |
| `player_move(board_before, move, chessmate_color, quality=None, facts="")` | `chess.Board`, `chess.Move`, `chess.Color`, `str \| None`, `str` | `Iterator[str]`. Prompt: `"[Partie] Le joueur vient de jouer : <words>."`, the result if the game is over, **[stockfish]** `FACTS_INTRO` + facts, then `PLAYER_MOVE[notable]` (`notable`: the end, a `NOTABLE` event or a `BAD` quality). **Remembered** as `"[Partie] Le joueur a joué : <words> (<quality>)."`: the facts are not kept | `ChessApp.speak()` |
| `own_move(board_before, move, chessmate_color)` | `chess.Board`, `chess.Move`, `chess.Color` | `Iterator[str]`: `"[Partie] Tu viens de jouer : <words>."` + `OWN_MOVE`; remembered as `"[Partie] Tu as joué : <words>."`. If the move ends the game, `own_move_ends_game()` instead | `ChessApp.speak()` |
| `own_move_ends_game(board_before, move, chessmate_color)` | `chess.Board`, `chess.Move`, `chess.Color` | `Iterator[str]`: one sentence when Chessmate's move ends the game | `own_move()` |
| `time_out(board, loser, chessmate_color)` | `chess.Board`, `chess.Color`, `chess.Color` | `Iterator[str]`: one sentence on the loss on time; the game state says it too | `ChessApp.speak()` |
| `start_topic(board, chessmate_color, seconds)` | `chess.Board`, `chess.Color`, `float` | `Iterator[str]`: `"[Silence] "` + `IDLE`. Remembered as `"[Silence] Tu poses une petite question."` | `ChessApp.speak()` |
| `ask(question, board, chessmate_color, status="")` | `str`, `chess.Board`, `chess.Color`, `str` | `Iterator[str]`: the answer to what you typed (150 tokens max). If `wants_analysis(question)`: the prompt adds `"[Partie] "` + `ANALYST` and **[stockfish]** `ANALYSIS_INTRO` + `position_facts()` (an analysis error gives no facts, not an error), and on your turn `LEGAL_INTRO` + `french.legal_moves_text()` (the only moves it may suggest), 300 tokens max. **Not streamed**: `_checked_answer()` returns the whole answer as one piece. **Remembered** as the question only, not the facts | `ChessApp.speak()` |
| `_checked_answer(prompt, memory, board, chessmate_color, status, num_predict)` | `str`, `str`, `chess.Board`, `chess.Color`, `str`, `int` | `str`: writes the answer in full, then `legality.illegal_mentions()`. If a suggested move is impossible: `debug` line, one retry with the answer and `RETRY` (the reasons from `legality.why_illegal()`); still impossible: `legality.without_sentences()`, or `FALLBACK` if nothing is left. Remembers (`memory`, final answer) | `ask()` |
| `reset()` | — | `None` | empties the memory (new game) |
| `_say(prompt, memory, board, chessmate_color, status="", num_predict=None)` | `str`, `str`, `chess.Board`, `chess.Color`, `str`, `int \| None` | `Iterator[str]`: sends `system_text()` + memory + `prompt`, streams the reply, then stores (`memory`, reply) | the methods above |

All of them raise `LlmError` if Ollama fails; `ChessApp.speak()` shows it.

---

## 5d. `chess_game/legality.py` — are the suggested moves legal?

**Purpose:** the LLM writes moves in French words; this module finds them in its answer and checks them with python-chess (exact, instant). Used only for analysis answers (`Partner._checked_answer()`).

**What is not checked** (so no false alarms): a sentence with a negation, an impossibility or the past (`NOT_A_SUGGESTION`: "ne", "pas", "impossible", "bloqué", "aurait", "as joué"…); what comes after "puis", "ensuite", "après", "prépare", "pour pouvoir"… (`LATER`: a later step of a plan); a piece named on the square where it already stands ("ton fou en f1", a description). A move legal for **either** side passes (Chessmate may talk about its own options). Moves written without a square ("pousse ton pion") cannot be checked.

| Name | Parameters | Returns |
|---|---|---|
| `Mention` (dataclass) | `text`, `piece`, `to`, `origin`, `castle` | one suggested move: piece type, target square, optional origin ("de g1"), or castling (`"petit"`, `"grand"`, `""`) |
| `find_mentions(text)` | `str` | `list[tuple[str, Mention]]`: (sentence, move) for "<pièce> [de c1] … en/sur/vers <case>", "prend … en <case>", "(petit/grand) roque(r)" |
| `side_to_move(board, color)` | `chess.Board`, `chess.Color` | a copy with `color` to move (null move if needed) |
| `is_legal_for(board, color, mention)` | `chess.Board`, `chess.Color`, `Mention` | `bool`: some legal move of `color` matches |
| `describes_position(board, mention)` | `chess.Board`, `Mention` | `bool`: that piece already stands there |
| `illegal_mentions(text, board, player_color)` | `str`, `chess.Board`, `chess.Color` | `list[tuple[str, Mention]]`: the impossible suggestions |
| `castle_reason(board, color, kingside)` | `chess.Board`, `chess.Color`, `bool` | `str`: "le roi ou cette tour a déjà bougé", "il y a encore des pièces entre le roi et la tour (fou en f1)", or "le roi est en échec ou passerait par une case attaquée" |
| `why_illegal(board, player_color, mention)` | `chess.Board`, `chess.Color`, `Mention` | `str` for the retry prompt: the castling reason, or "aucun pion ne peut faire ce coup. Coups possibles de ce type de pièce : …" |
| `without_sentences(text, sentences)` | `str`, `list[str]` | `str`: the text without those sentences |

---

## 5e. `chess_game/voice.py` — push-to-talk

**Purpose:** the microphone for the push-to-talk button. The audio source runs all the time in a background thread, but the audio is kept only between `press()` and `release()`.

**Constants:** `BYTES_PER_S = 32000` (16 kHz, 16-bit mono).

### `class PushToTalk`
| Member | Type | Meaning |
|---|---|---|
| `__init__(source, max_s=30.0, log=print)` | `Source` (`RobotStream` or `LocalMic`), `float`, `Callable[[str], object]` | `max_s`: longest kept speech |
| `start()` | — → `None` | starts the daemon thread that reads `source.read()` |
| `connected(now=None)` | `float \| None` → `bool` | audio arrived in the last second (the robot's streamer is running) |
| `press()` | — → `None` | empties the buffer and starts keeping audio |
| `release()` | — → `bytes` | stops keeping audio and returns what was kept |
| `close()` | — → `None` | closes the source |

### Functions
| Function | Parameters | Returns |
|---|---|---|
| `seconds(pcm)` | `bytes` | `float`: length of the audio |
| `make_source(voice, log)` | `dict` (`[voice]`), `Callable` | `RobotStream(listen_host, listen_port)` for `"robot"`, else `LocalMic(input_device)` (from `chessmate_chat.audio`) |
| `make_transcriber(asr, log)` | `dict` (`[asr]` of `chat_config.toml`), `Callable` | `chessmate_chat.asr.Transcriber` (falls back to the CPU if CUDA fails) |

---

## 5c. `chess_game/clock.py` — the chess clock

**Purpose:** two countdowns, one running at a time, with an increment per move. Times are passed in (`time.monotonic()`), so it is tested without waiting.

**Constants:** `CONTROLS: dict[str, tuple[int, int] | None]` (name → (minutes, increment in s); `"Sans pendule"` → `None`): Sans pendule, 3 min + 2 s, 5 min, 10 min, 15 min + 10 s, 30 min. `DEFAULT_CONTROL = "10 min"`.

### `class ChessClock`
| Method | Parameters | Returns | Role |
|---|---|---|---|
| `__init__(minutes, increment_s=0.0)` | `float`, `float` | — | both sides start with `minutes`; nothing runs |
| `from_control(name)` (class method) | `str` (key of `CONTROLS`) | `ChessClock \| None` | `None` for "Sans pendule" |
| `start(color, now)` | `chess.Color`, `float` | `None` | stops the running clock, starts `color`'s |
| `stop(now)` | `float` | `None` | stops the running clock (game over) |
| `moved(color, now)` | `chess.Color`, `float` | `None` | `color` just moved: stop, add the increment, start the other side. The first move of the game is free |
| `left(color, now)` | `chess.Color`, `float` | `float`: seconds left (≥ 0) | `ChessApp.tick()`, `move_delay()`, `clock_sentence()` |
| `flagged(now)` | `float` | `chess.Color \| None`: who is out of time | `ChessApp.tick()` |

| Function | Parameters | Returns |
|---|---|---|
| `clock_text(seconds)` | `float` | `str` for the display: `"4:32"`, `"0:09.4"` under 10 s |
| `clock_words(seconds)` | `float` | `str` for the LLM: `"4 min 32 s"`, `"42 secondes"` |

---

## 6. `chess_game/french.py` — moves and positions in French words

**Purpose:** turns positions and moves into French text, without an engine or an LLM. The LLM then reads "cavalier de g1 en f3" next to the notation and never has to decode it. It also says **who played each move**: the moves Stockfish chooses for Chessmate are written as **"toi"** (Chessmate's own moves), the human's as **"le joueur"**. Same convention as Sacha's `context_builder.py` (branch `feature/chessmate_game_alienware`). Used by the prompts (`commentator.py`), **[stockfish]** by the facts (`facts.py`), and by the scoring.

**Constants:**

| Name | Type | Content |
|---|---|---|
| `PIECE` | `dict[chess.PieceType, str]` | pion, cavalier, fou, tour, dame, roi |
| `PIECE_PLURAL` | `dict[chess.PieceType, str]` | the plurals |
| `ARTICLE` | `dict[chess.PieceType, str]` | `"la"` for the dame and the tour (otherwise `"le"`) |
| `COLOR` | `dict[chess.Color, str]` | "Blancs", "Noirs" |
| `VALUE` | `dict[chess.PieceType, int]` | pion 1, cavalier and fou 3, tour 5, dame 9, roi 0 |
| `ORDER` | `tuple` | order of the piece list (roi → pion) |
| `OWNERSHIP_RULE` | `str` | added to every game context: "toi" = Chessmate, its moves are its own (talk in the first person); the player's "mon coup" / "ma dame" = the player's, "ton coup" / "ta tour" = Chessmate's; never mention Stockfish or an engine |

| Function | Parameters | Returns | Used by |
|---|---|---|---|
| `square(sq)` | `chess.Square` | `str`, e.g. `"f3"` | internal |
| `move_words(board, move)` | `chess.Board` (**before** the move), `chess.Move` | `str`, e.g. `"cavalier de g1 en f3"`, `"pion de e4 prend le pion en d5"`, `"cavalier de c6 prend la dame en d4"`, `"petit roque"` / `"grand roque"`, `"pion de e5 prend le pion en passant, en d6"`, `"…, promu en dame"`. Ends with `", échec"`, `", échec et mat"` or `", pat"` when relevant. Raises `ValueError` if no piece is on the start square | `position_context()`, `facts_text()` |
| `pieces_of(board, color)` | `chess.Board`, `chess.Color` | `str`: one side's pieces, `"roi e1, dame d1, tours a1 et h1, …"` | `pieces_text()`, `owned_pieces_text()` |
| `pieces_text(board)` | `chess.Board` | `str`, 2 lines: `"Blancs : roi e1, …"` and `"Noirs : …"` | tests |
| `legal_moves_text(board)` | `chess.Board` | `str`: every legal move of the side to move in words, separated by "; ", plus "Le roque n'est pas possible maintenant." when it isn't; `""` if none | `Partner.ask()` (advice) |
| `moves_text(board)` | `chess.Board` | `str`, numbered moves in standard (English) notation: `"1. e4 e5 2. Nf3"`. `"1... Kd7"` if the start position has Black to move; `""` if no moves | tests |
| `owner(color, chessmate_color)` | `chess.Color`, `chess.Color` | `str`: `"toi (Noirs)"` if `color` is Chessmate's, else `"le joueur (Blancs)"` | `owned_moves_text()` |
| `owned_pieces_text(board, chessmate_color)` | `chess.Board`, `chess.Color` | `str`, 2 lines: `"Tes pièces (Noirs) : …"` and `"Pièces du joueur (Blancs) : …"` | `position_context()`, `partner.game_context()` |
| `owned_moves_text(board, chessmate_color, last=20)` | `chess.Board` (with its move stack), `chess.Color`, `int` | `str`, one line per move with its owner, in words: `"1. le joueur (Blancs) : pion de e2 en e4"`, `"1... toi (Noirs) : pion de e7 en e5"`. Only the last `last` moves are detailed (a first line says how many are left out); `""` if no moves | `position_context()`, `partner.game_context()` |
| `last_moves_text(board, chessmate_color)` | `chess.Board`, `chess.Color` | `str`, 2 lines: `"Ton dernier coup : …."` and `"Dernier coup du joueur : …."` ("tu n'as pas encore joué" / "il n'a pas encore joué" if none) | `partner.game_context()` |
| `material(board)` | `chess.Board` | `tuple[int, int]`: (White points, Black points) | `material_words()` |
| `material_words(board, chessmate_color=None)` | `chess.Board`, `chess.Color \| None` | `str`: `"matériel égal"`, `"les Blancs ont un pion de plus"`; with `chessmate_color`: `"tu (Blancs) as un pion de plus"` / `"le joueur (Blancs) a un pion de plus"`, `"… l'équivalent d'une tour de plus"`, `"… 10 points de matériel de plus"` | **[stockfish]** `facts_text()` |
| `phase(board)` | `chess.Board` | `str`: `"finale"` if the pieces other than kings and pawns are worth ≤ 26 points in total (62 at the start), otherwise `"ouverture"` up to move 10, then `"milieu de partie"` | **[stockfish]** `facts_text()` |

---

## 7. `chess_game/analysis.py` — Stockfish's review of a move

**Purpose:** asks Stockfish how good a move was:
- the evaluation before and after;
- its quality, judged as on lichess by how much the player's winning chances dropped;
- the moves that were as good as the best one;
- the opponent's best reply.

**Used:**
- to compute the benchmark's correct answers (`truth.py`, on both branches);
- **[stockfish]** live in the game, to build the facts.

**Constants:**

| Name | Type | Meaning |
|---|---|---|
| `MATE_CP` | `int` | `10000`: a mate counts as ±10000 cp |
| `THRESHOLDS` | `tuple` | drop of winning chances, in percentage points: ≥ 15 gaffe, ≥ 10 erreur, ≥ 5 imprécision |
| `GOOD_MOVE_MARGIN` | `float` | `3.0`: a move within 3 points of the best one also counts as good |

| Function | Parameters | Returns | Used by |
|---|---|---|---|
| `win_percent(cp)` | `int` (cp, from one side's point of view) | `float`, 0–100: winning chances (lichess formula `50 + 50·(2/(1+e^(−0.00368208·cp)) − 1)`) | `review()`, `side_better()` |
| `score_cp(pov_score, color)` | `chess.engine.PovScore`, `chess.Color` | `int`: cp from `color`'s point of view, mates as ±10000 | `review()` |
| `mate_in(pov_score, color)` | `chess.engine.PovScore`, `chess.Color` | `int \| None`: moves to mate (> 0 `color` mates, < 0 `color` is mated), `None` if no mate | `review()` |
| `quality(loss, played_is_best)` | `float` (points lost), `bool` | `str`: `"meilleur"`, `"bon"`, `"imprécision"`, `"erreur"` or `"gaffe"` | `review()` |
| `side_better(white_cp)` | `int` (White's point of view) | `str`: `"blancs"` if White's chances ≥ 60 %, `"noirs"` if ≤ 40 %, otherwise `"egal"` | `review()` |

### `@dataclass MoveReview` — the result of a review
| Field | Type | Meaning |
|---|---|---|
| `player` | `str` | `"blancs"` / `"noirs"`: who played the move |
| `move_uci`, `move_san` | `str` | the move (`"g8f6"`, `"Nf6"`) |
| `eval_before`, `eval_after` | `int` | evaluation before / after the move, White's point of view, cp (mate = ±10000) |
| `mate_before`, `mate_after` | `int \| None` | mate distance, White's point of view; `mate_after = 0` if the move mates |
| `best_uci`, `best_san` | `str` | Stockfish's best move in the position before |
| `good_moves` | `list[str]` | standard notation of the moves within `GOOD_MOVE_MARGIN` of the best one (always includes the best) |
| `loss` | `float` | drop of the player's winning chances, rounded to 0.1 point |
| `quality` | `str` | see `quality()` |
| `reply_san` | `str` | the opponent's best reply after the move (`""` if the game is over) |
| `pv_after` | `list[str]` | first 4 moves of Stockfish's best line after the move |
| `better` | `str` | who is better after the move (`side_better(eval_after)`) |

`to_dict() -> dict` is used to store the review in `positions_truth.json`. `MoveReview(**dict)` rebuilds it (`bench.py`, tests).

### `class Analyzer`
#### `__init__(engine, depth=16, multipv=3)`
| Parameter | Type | Meaning |
|---|---|---|
| `engine` | `chess.engine.SimpleEngine` | the `.engine` of a `StockfishEngine` |
| `depth` | `int` | search depth: 18 for the correct answers, `[analysis] depth` (14) in the game |
| `multipv` | `int` | number of best moves looked at, to fill `good_moves` |

#### `review(board_before, move) -> MoveReview`
| Parameter | Type | Meaning |
|---|---|---|
| `board_before` | `chess.Board` | position before the move |
| `move` | `chess.Move` | the move to judge |

**How:**
1. It analyses the position before (with `multipv` lines) to get the best move, its evaluation and the good moves.
2. It plays the move and analyses again to get the evaluation after and the best reply. If the move ends the game: mate = ±10000 with `mate_after = 0`, draw = 0.
3. The loss is the player's winning chances after the best move minus after the played move (never below 0).
4. The move is `"meilleur"` if it is Stockfish's best, or one of the good moves while losing under 1 point.

**Returns:** a `MoveReview`. It goes to `truth.main()`, which writes it to the JSON, or **[stockfish]** to `Commentator.facts()`, which turns it into the LLM's facts.

`_san_line(board, moves) -> list[str]` (static, internal) converts a line of moves into standard notation.

---

## 8. `chess_game/facts.py` **[stockfish]** — the review as French facts

**Purpose:** writes a `MoveReview` as short French sentences, so the LLM only has to put them into words.

**Constant:** `QUALITY_WORDS: dict[str, str]`, the quality explained in words. For example: `"gaffe"` → "une gaffe (une grosse erreur qui change le cours de la partie)".

### `subject(color, me) -> tuple[str, str, str, str]`
The subject and the verbs "être", "pouvoir", "avoir" for a side: `("les Blancs", "sont", "peuvent", "ont")` when `me` is `None`; `("tu (Blancs)", "es", "peux", "as")` when `color` is Chessmate's (`me`); `("le joueur (Blancs)", "est", "peut", "a")` otherwise. **Used by:** `eval_words()`.

### `eval_words(white_cp, white_mate=None, me=None) -> str`
| Parameter | Type | Meaning |
|---|---|---|
| `white_cp` | `int` | evaluation, White's point of view (cp) |
| `white_mate` | `int \| None` | mate distance, White's point of view |
| `me` | `chess.Color \| None` | Chessmate's colour: the sides are then named "tu (…)" and "le joueur (…)" instead of "les Blancs" / "les Noirs" |

**Returns**, for example:
- `"la partie est équilibrée"` (under 0.5 pawn);
- `"les Blancs sont légèrement mieux (environ 0,8 pion d'avance)"` (under 1.5);
- `"… nettement mieux …"` (under 3);
- `"… en train de gagner …"`;
- `"les Noirs peuvent faire échec et mat en 2 coups"`;
- with `me`: `"tu (Noirs) peux faire échec et mat en 1 coup"`, `"le joueur (Blancs) est légèrement mieux (…)"`;
- `"la partie est finie par échec et mat"` (`white_mate == 0`).

**Used by:** `facts_text()`.

### `facts_text(review, board_before, move, reply=True) -> str`
| Parameter | Type | Meaning |
|---|---|---|
| `review` | `MoveReview` | from `Analyzer.review()` (game) or `positions_truth.json` (benchmark) |
| `board_before` | `chess.Board` | position before the move |
| `move` | `chess.Move` | the move |
| `reply` | `bool` | `False` leaves out Chessmate's best answer (it has already answered) |

**Returns:** 5 to 7 lines. The move reviewed is always **the player's**, so Chessmate is the other colour (`me = not board_before.turn`) and the sides are named "tu (…)" / "le joueur (…)":
- `Qualité du coup du joueur : …`
- `Avant son coup : …`
- `Après son coup : …`: "la partie est nulle par pat (tu ne peux plus bouger…)" if the move stalemates;
- `Le meilleur coup du joueur aurait été : …`: only when the move was not `meilleur`/`bon`;
- `Ta meilleure réponse possible maintenant (ne promets pas de la jouer) : …`: if the game goes on and `reply`. Chessmate's own best answer; at a low level the game may play another move, hence "ne promets pas";
- `Matériel après son coup : …`
- `Phase de jeu : …`

**Goes to:** `Commentator.facts()` (benchmark), `Partner.analyse()` and `Partner.position_facts()` (game).

### `deep_facts_text(review, board_before, move) -> str`
Same parameters. Extra lines when you ask for an analysis (`""` if nothing to add):
- `Le coup le plus précis aurait été : …` (a good move that was not Stockfish's first choice);
- `Autres bons coups qu'il avait : …` (or `Les bons coups étaient : …` if the move played was not one of them), from `good_moves`;
- `Suite probable (si chacun joue au mieux) : tu joues …, puis le joueur joue …`, from `pv_after`, each move with its owner.

**Goes to:** `Partner.position_facts()` when the last move is yours.

### `now_facts_text(review, board_before, move) -> str`
Same parameters, but the move reviewed is **Chessmate's** (`me = board_before.turn`). The position now:
- `Position maintenant : …` (`eval_words` after the move);
- `Le meilleur coup du joueur maintenant : …` (first move of `pv_after`);
- `Suite probable (si chacun joue au mieux) : le joueur joue …, puis tu joues …`;
- `Matériel : …`, `Phase de jeu : …`.

**Goes to:** `Partner.position_facts()` when Chessmate has answered your last move.

---

## 9. `chess_game/score.py` — automatic scoring

**Purpose:** compares the LLM's answers with Stockfish's correct answers. **Used by:** `bench.run_position()` only.

**Constants:**

| Name | Type | Meaning |
|---|---|---|
| `PIECE_WORDS` | `dict[str, chess.PieceType]` | French piece names ("reine" = dame) |
| `QUALITY_TO_QUIZ` | `dict[str, str]` | Stockfish's quality → the quiz's 4 answers (`meilleur` and `bon` both count as `"bon"`) |
| `BAD` | `tuple[str, str]` | `("erreur", "gaffe")` |
| `NOTATION` | `re.Pattern` | compact notation: `Nf3`, `Cf3`, `exd5`, `1.e4`, `O-O`, `0-0` |
| `PIECE_ON_SQUARE` | `re.Pattern` | "<piece> … en/sur/de/à <square>", e.g. "ton fou en c4" |
| `WARNING_WORDS` | `re.Pattern` | words showing the comment warns about a bad move (gaffe, erreur, dommage, attention, perd, piège, mat…) |
| `STRONG_NEGATIVE` | `re.Pattern` | words that call a move bad (to detect false alarms) |

| Function | Parameters | Returns | Notes |
|---|---|---|---|
| `norm(text)` | `Any` | `str`: lowercase, no accents, trimmed (`"Égal "` → `"egal"`) | compares quiz answers |
| `parse_move(board, text)` | `chess.Board`, `str` | `chess.Move \| None`: the suggested move in standard notation (or UCI), `None` if it is not legal there | `score_quiz()` |
| `score_quiz(truth, quiz, board_before)` | `dict` (a `MoveReview` as a dict), `dict \| None` (the quiz answer), `chess.Board` | `dict`, described below | one row of the benchmark |
| `wrong_pieces(text, board_before, board_after)` | `str`, `chess.Board`, `chess.Board` | `tuple[int, list[str]]`: (number of "piece on square" mentions, those where that piece is on that square neither before nor after the move) | `score_comment()` |
| `score_comment(text, board_before, move, truth)` | `str` (the comment), `chess.Board`, `chess.Move`, `dict` | `dict`, described below | one row of the benchmark |

**`score_quiz()` returns a `dict` with:**
- `json_ok: bool`;
- `advantage_ok: bool`;
- `quality_ok: bool`;
- `blunder_found: bool | None`: only for mistakes and blunders;
- `false_alarm: bool | None`: only for good moves;
- `move_legal: bool`;
- `move_ok: bool`: the suggested move is in `good_moves`;
- `suggested: str`.

**`score_comment()` returns a `dict` with:**
- `notation: list[str]`;
- `piece_mentions: int`;
- `wrong_pieces: list[str]`;
- `warned: bool | None`: for mistakes and blunders;
- `false_alarm: bool | None`: for good moves;
- `sentences: int`;
- `too_long: bool`: more than 2 sentences.

---

## 10. `chess_game/truth.py` — the correct answers

**Purpose:** computes Stockfish's answers for the test set once (`python -m chess_game.truth`), so the benchmark doesn't need Stockfish.

**Constants:** `POSITIONS`, `TRUTH` (`Path`): `positions.json` and `positions_truth.json`.

| Function | Parameters | Returns | Used by |
|---|---|---|---|
| `build(entry)` | `dict`: `{"moves": [...]}` with an optional `"fen"` | `tuple[chess.Board, chess.Move]`: the position before the **last** move (with its move stack), and that move. Raises `ValueError` if a move is illegal | `load()`, `main()`, tests |
| `load(path=TRUTH)` | `str \| Path` | `list[dict]`: the entries of `positions_truth.json`, each with `board: chess.Board` and `move: chess.Move` added | `bench.main()`, tests |
| `main(argv=None)` | `list[str] \| None`: `--positions`, `--out`, `--depth` (18), `--stockfish` | `None`. Starts Stockfish (4 threads, 256 MB), reviews every position with `Analyzer(depth, multipv=3)`, prints one line each, and writes `positions_truth.json` | run by hand after editing `positions.json` |

---

## 11. `chess_game/bench.py` — the benchmark

**Purpose:** for each model × mode × position, gets the comment and the quiz, scores them, measures the speed and the GPU memory, and writes a report. Run with `python -m chess_game.bench` (or `./run_chess.sh bench`).

**Constants:** `HERE: Path`, `GB: int` (bytes in a GB).

### `run_position(commentator, entry) -> dict`
| Parameter | Type | Meaning |
|---|---|---|
| `commentator` | `Commentator` | the model and mode under test |
| `entry` | `dict` | one entry of `truth.load()` |

**Returns** one row (`dict`):
- `id`, `theme`, `move` (`str`);
- `truth_quality`, `truth_better`, `best` (`str`): Stockfish's answers;
- `comment: str` and `error: str` (`""` if OK);
- `first_s`, `comment_s` (`float`): time to the first word, and to the whole comment;
- `comment_score: dict` (from `score_comment`);
- `quiz_s: float`;
- `quiz_raw: str`;
- `quiz: dict | None`;
- `quiz_score: dict` (from `score_quiz`).

An `LlmError` is recorded in the row instead of stopping the run.

### `summarize(rows) -> dict[str, str | int]`
Takes `rows: list[dict]` (one model and mode) and returns the totals as text, such as `"12/30"`, where only the positions the question applies to are counted. Keys:
- **quiz:** `json_ok`, `advantage_ok`, `quality_ok`, `blunder_found`, `quiz_false_alarm`, `move_legal`, `move_ok`;
- **comments:** `notation`, `wrong_pieces` (`"wrong/mentions"`), `warned`, `comment_false_alarm`, `too_long`;
- **other:** `errors: int`, and the mean times `first_s`, `comment_s`, `quiz_s` (`"1.23 s"`).

### `memory_text(loaded) -> str`
Takes `loaded: list[dict]` from `OllamaChat.loaded_models()` and returns e.g. `"ministral-3:8b 5.9 GB (100% GPU); mistral-small3.2:24b 15.2 GB (100% GPU) — total 21.1 GB"`. Below 100 % GPU, part of the model runs on the processor.

### `write_report(results, args, out_dir) -> pathlib.Path`
| Parameter | Type | Meaning |
|---|---|---|
| `results` | `list[dict]` | one per model × mode: `model`, `mode`, `n`, `rows`, `summary`, `loaded`, `also_load` |
| `args` | `argparse.Namespace` | for the positions file name |
| `out_dir` | `Path` | created if needed |

**Writes** `<date>-chess-bench.json` (everything) and `<date>-chess-bench.md`:
- the understanding table;
- the comments, speed and errors table;
- the GPU memory;
- per-position details, with an empty "Manual score (0-2)" column.

**Returns:** the path of the `.md`.

### `main(argv=None) -> int`
**Options:**
- `--config`;
- `--models a,b` (default: `[commentator] model`);
- `--modes` (default: all of `MODES`);
- `--positions`;
- `--limit N`;
- `--also-load MODEL`: keeps another model loaded, to test whether two models fit together;
- `--out`.

**For each model:**
1. `check_model()`.
2. Unloads every loaded model except this one and `--also-load`, for honest memory numbers.
3. Loads `--also-load`, then `warmup()` (load time printed).
4. For each mode, builds a `Commentator` (**[stockfish]** with `stored_review`, a lookup in the stored analysis) and runs every position, printing one line per position.
5. Reads `loaded_models()`.

A missing model is skipped with a message.

**Returns:** `0`, or `1` if nothing ran. The report path is printed.

---

## 12. `chessmate_chat/llm.py` — the Ollama client (shared with the voice chat)

Only the parts the chess pipeline uses. **New for chess:** `fmt` and `options` in `stream()`, `unload()`, `loaded_models()`. The voice chat's behaviour is unchanged.

### `class LlmError(RuntimeError)`
Every Ollama problem (unreachable, HTTP error, invalid data, stream cut) is raised as `LlmError`, with a readable message.

### `class OllamaChat`
#### `__init__(host="http://localhost:11434", model="mistral-small3.2:24b", options=None, keep_alive="30m", think=None, timeout=120.0)`
| Parameter | Type | Meaning |
|---|---|---|
| `host` | `str` | Ollama's address |
| `model` | `str` | Ollama tag |
| `options` | `dict \| None` | e.g. `{"temperature": 0.4, "num_predict": 120, "num_ctx": 4096}` |
| `keep_alive` | `str` | how long the model stays in GPU memory after use |
| `think` | `bool \| None` | `None` = not sent; `False` turns off the reasoning of "thinking" models |
| `timeout` | `float` | seconds |

**Attribute:** `last_stats: dict` (`eval_count`, `eval_duration`, `prompt_eval_count`), filled at the end of each stream.

| Method | Parameters | Returns | Used by (chess) |
|---|---|---|---|
| `installed_models()` | — | `list[str]`: pulled models | `check_model()` |
| `check_model()` | — | `None`; raises `LlmError` "Run: ollama pull …" if missing | `ChessApp.prepare_llm()`, `bench.main()` |
| `warmup()` | — | `None`: loads the model in GPU memory | same |
| `unload(model=None)` | `str \| None` (default: this model) | `None`: frees its GPU memory | `bench.main()` |
| `loaded_models()` | — | `list[dict]`: `{"name": str, "size": int, "size_vram": int}` in bytes (`/api/ps`) | `bench.main()` → `memory_text()` |
| `stream(messages, fmt=None, options=None)` | `list[dict]` (`{"role": "system"/"user"/"assistant", "content": str}`), `str \| None` (`"json"` = JSON answer), `dict \| None` (overrides this call only) | `Iterator[str]`: the reply, piece by piece | `Commentator.comment()`, `quiz()`, `Partner._say()` |

### `class Conversation`
#### `__init__(system_prompt, max_turns=6, timeout_s=300.0)`
| Parameter | Type | Meaning |
|---|---|---|
| `system_prompt` | `str` | the persona |
| `max_turns` | `int` | exchanges remembered |
| `timeout_s` | `float` | seconds of silence before forgetting; `Partner` uses 3600 |

| Method | Parameters | Returns | Notes |
|---|---|---|---|
| `messages(user_text, now=None)` | `str`, `float \| None` | `list[dict]`: system + history + the new question | `Partner._say()` |
| `add(user_text, reply, now=None)` | `str`, `str`, `float \| None` | `None` | remembers an exchange |
| `reset()` | — | `None` | forgets everything |

---

## 13. Data and settings files

| File | Content | Read by |
|---|---|---|
| `chess_config.toml` | the sections below | `commentator.load_config()` |
| `chess_game/positions.json` | `{"positions": [{"id": str, "theme": str, "moves": [str], "fen"?: str}]}`, 30 entries; the **last** move is the one to judge | `truth.main()` |
| `chess_game/positions_truth.json` | the same entries plus `fen_before: str` and `truth: dict` (a `MoveReview`), generated by `truth.py` — never edit it by hand | `truth.load()` → `bench.py`, tests |
| `chess_game/reports/*.md`, `*.json` | benchmark results | you |

**Sections of `chess_config.toml`:**
- `[ollama]`: host, keep_alive, timeout_s;
- `[partner]`: model, temperature, num_predict, num_ctx, `rules` (added to the persona);
- `[talk]`: the `TalkPolicy` numbers (chances, `min_gap_s`, `idle_min_s`, `idle_max_s`, `idle_chance`);
- `[commentator]`: the same, plus `system_prompt`;
- **[stockfish]** `[analysis]`: depth;
- `[game]`: level, clock, move_delay_s (starting values of the window).

## 14. Scripts

| Script | System | Does |
|---|---|---|
| `setup_alienware.sh` | Ubuntu | full install. For chess it adds `python3-tk`, `stockfish` (apt) and `chess` (pip). Skips what is already there |
| `run_chess.sh [args]` / `run_chess.sh bench [args]` | Ubuntu | activates `~/chessmate_venv`, puts the pip CUDA libraries on `LD_LIBRARY_PATH` (for Whisper), then `python -m chess_game` or `python -m chess_game.bench` |

## 15. Tests

| File | Covers |
|---|---|
| `tests/test_chess.py` (14) | French descriptions, win chances and quality, the truth file, Stockfish review (real Stockfish, skipped if absent), `Game.play`, scoring, prompts and who played each move, the commentator against a fake Ollama, JSON parsing, `loaded_models`/options, the benchmark end to end |
| `tests/test_chess_stockfish.py` **[stockfish]** (6) | evaluation in words, facts for a blunder, a good move and a stalemate, the analysis run once for the comment and the quiz, live analysis with the real Stockfish, the benchmark in both modes |
| `tests/test_partner.py` (19) | events, the talk rules (rare remarks on your moves and its own, always at the end), analysis requests, `TalkPolicy`, the clock, the deep and "now" facts, one memory with an own-move remark, tone and clock changing live, analysis on demand with and without Stockfish (facts not remembered), advice from legal moves only, the legality check and the rewrite of an analysis, end by mate or time, a tone for every level |
| `tests/test_voice.py` (4) | push-to-talk keeps audio only while pressed, cuts long speech, "connected" only while audio arrives, the `[voice]` settings and `--voice` |
| `tests/conftest.py` | `FakeOllama`: a small HTTP server standing in for Ollama (`/api/tags`, `/api/ps`, `/api/chat`); `replies(payload)` chooses the answer from the request |

Run them with `python -m pytest tests` from `laptop_chat/`. They need no GPU, no Ollama and no microphone.
