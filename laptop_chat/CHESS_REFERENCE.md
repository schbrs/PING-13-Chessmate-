# Chess pipeline — code reference

Every file of the chess game with LLM comments: what it does, where it sits in the pipeline, and each function with its parameters (and types), what it returns, and where the result goes.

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
  ├─ starts Stockfish (opponent) ........................ game.StockfishEngine
  ├─ [stockfish] starts a 2nd Stockfish (analysis) ...... game.StockfishEngine + analysis.Analyzer
  ├─ builds the two LLM roles ........................... commentator.make_llm() → Commentator, GameChat
  └─ opens the window ................................... gui.ChessApp

You click a move ─► ChessApp.click_board()
  ├─ Game.play(move) ──► position before the move (chess.Board)
  ├─ request_comment(before, move) ──► LLM thread: comment_job()
  │     └─ Commentator.comment()
  │          ├─ context(): position_context()               (french.py: pieces, moves, move in words)
  │          │   └─ [stockfish] facts(): Analyzer.review() → facts.facts_text()
  │          └─ OllamaChat.stream() ──► pieces of text ──► llm_queue ──► Tk thread: write_talk() ──► panel + terminal
  └─ request_engine_move() ──► engine thread: StockfishEngine.best_move() ──► poll_engine() ──► Game.play()

You type a question ─► ChessApp.ask() ──► LLM thread: ask_job()
  └─ GameChat.ask() ──► OllamaChat.stream() ──► llm_queue ──► panel + terminal
```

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
| LLM thread (`ChessApp.llm_executor`, 1 worker) | `prepare_llm()`, `comment_job()`, `ask_job()`, and the Stockfish analysis **[stockfish]** | `llm_queue` (`queue.Queue`), drained every 50 ms by `drain_llm_queue()` |

Tkinter is only touched from the main thread. The other threads only put messages in the queue.

---

## 2. `chess_game/__main__.py` — start the game

**Purpose:** entry point of `python -m chess_game` (called by `run_chess.sh`). It reads the settings, starts Stockfish, builds the LLM roles and opens the window.

### `parse_args(argv=None) -> argparse.Namespace`
| Parameter | Type | Meaning |
|---|---|---|
| `argv` | `list[str] \| None` | command-line arguments; `None` = the real ones (`sys.argv`) |

**Returns:** a `Namespace`, used by `main()`, with:
- `config: str`: path of `chess_config.toml`;
- `commentator_model: str | None` and `conversation_model: str | None`: model overrides;
- `mode: str`: `"alone"` or `"stockfish"`; the default is the last of `MODES`, so `"stockfish"` on branch 2;
- `no_llm: bool`: play without comments.

### `main(argv=None) -> int`
| Parameter | Type | Meaning |
|---|---|---|
| `argv` | `list[str] \| None` | passed to `parse_args()` |

**What it does:**
1. Loads the config, applying the model overrides.
2. Creates a hidden `tk.Tk()` and starts the opponent, `StockfishEngine(find_stockfish())`. If Stockfish is missing, it shows an error box and returns `1`.
3. Unless `--no-llm`:
   - **[stockfish]** In mode `stockfish`, it starts a **second** `StockfishEngine` and an `Analyzer(..., depth=[analysis] depth)`. `Analyzer.review` becomes the `review` function given to the `Commentator`.
   - It builds `Commentator(make_llm(cfg, "commentator"), prompt, mode, review)` and `GameChat(make_llm(cfg, "conversation"))`.
4. Creates `ChessApp(root, engine, commentator, chat, level)` and runs `root.mainloop()`. **[stockfish]** When the window closes, it closes the analysis Stockfish.

**Returns:** the exit code, `0` (OK) or `1` (Stockfish not found), given to `sys.exit()`.

---

## 3. `chess_game/gui.py` — the window

**Purpose:** the game window.
- **From `motor`:** the board, the side panel and the move handling come from the team's prototype (branch `motor`).
- **New:** the "Chessmate" panel under the board (comments and questions), and the background LLM thread.

**Constants:** `BG`, `PANEL`, `LIGHT`, `DARK`, `SELECT`, `LAST_LIGHT`, `LAST_DARK`, `TEXT`, `MUTED`, `ACCENT` (`str`, hex colours).

### `class ChessApp`
#### `__init__(root, engine, commentator=None, chat=None, level="Débutant")`
| Parameter | Type | Meaning |
|---|---|---|
| `root` | `tk.Tk` | main window |
| `engine` | `game.StockfishEngine` | the opponent |
| `commentator` | `Commentator \| None` | `None` = no comments |
| `chat` | `GameChat \| None` | `None` = questions disabled |
| `level` | `str` | key of `game.LEVELS`; an unknown value falls back to `"Débutant"` |

**Main attributes:**

| Attribute | Type | Role |
|---|---|---|
| `game` | `Game` | the current game |
| `executor` | `ThreadPoolExecutor` (1 worker) | runs Stockfish's moves |
| `llm_executor` | `ThreadPoolExecutor` (1 worker) | runs every LLM job, one after another |
| `llm_queue` | `queue.Queue[tuple[str, str]]` | messages `(kind, text)` from the LLM thread to the window (kinds below) |
| `llm_ready` | `bool` | `True` once the models are checked and loaded |
| `comment_seq` | `int` | number of the latest comment request; older requests are dropped |
| `last_comment` | `str` | last comment, given to `GameChat` as context |
| `future` | `Future \| None` | Stockfish's move being computed |

**At startup:**
- it schedules `drain_llm_queue()`;
- if a role exists, it submits `prepare_llm()` to the LLM thread.

#### Board and moves (from `motor`, unchanged unless noted)
| Method | Parameters | Returns | Role |
|---|---|---|---|
| `build_ui()` | — | `None` | builds the widgets. **New:** the Chessmate panel (`talk_text: tk.Text`, `question: tk.StringVar`, button "Demander à Chessmate"; Enter also sends) |
| `square_at(col, row)` | `int`, `int` (0–7, screen grid) | `chess.Square` | screen cell → square, flipped when you play Black |
| `draw_board()` | — | `None` | redraws the board, legal targets and last move |
| `refresh()` | — | `None` | redraws, rebuilds the move list, updates the status and buttons |
| `click_board(event)` | `tk.Event` | `None` | selects a piece or plays a move. **New:** `before = self.game.play(move)`, then `request_comment(before, move)` before Stockfish's turn |
| `choose_promotion(moves)` | `list[chess.Move]` | `chess.Move \| None` | dialog to choose the promotion piece; `None` = cancelled |
| `new_game()` | — | `None` | new `Game` with the chosen colour and level. **New:** `comment_seq += 1` so pending comments of the old game are dropped |
| `claim_draw()` | — | `None` | claims a draw when allowed |
| `request_engine_move()` | — | `None` | if it is Stockfish's turn, submits `engine.best_move()` to `executor` and polls it |
| `poll_engine()` | — | `None` | every 70 ms: when the move is ready, `Game.play()` it and `refresh()`. On error, an error box and the "Réessayer le moteur" button |
| `retry_engine()` | — | `None` | restarts Stockfish after an error |

#### Chessmate (new)
| Method | Parameters | Returns | Runs in | Role |
|---|---|---|---|---|
| `prepare_llm()` | — | `None` | LLM thread | for each role: `llm.check_model()` then `llm.warmup()` (loads the model in GPU memory). Puts `("info", "Prêt. …")` or `("info", "Chessmate ne peut pas parler : …")` in the queue; sets `llm_ready` |
| `request_comment(before, move)` | `chess.Board` (position before), `chess.Move` | `None` | Tk thread | increments `comment_seq` and submits `comment_job(seq, before, move, chessmate_color)` |
| `comment_job(seq, before, move, chessmate_color)` | `int`, `chess.Board`, `chess.Move`, `chess.Color` | `None` | LLM thread | skips if `seq` is no longer the latest, or the LLM is not ready. Puts `("start", "Sur <move> : ")`, then one `("piece", text)` per piece of `Commentator.comment()`, then `("end", "1er mot x s, commentaire y s")`. Saves `last_comment`. Any exception (LLM or **[stockfish]** analysis) becomes `("info", "Erreur … : …")` |
| `ask()` | — (reads `question`) | `None` | Tk thread | empty question or no `chat`: nothing. Not ready: info message. Otherwise puts `("you", question)` and submits `ask_job()` with a copy of the board |
| `ask_job(question, board, color, last_comment)` | `str`, `chess.Board`, `chess.Color` (Chessmate's), `str` | `None` | LLM thread | streams `GameChat.ask()` into the queue like `comment_job`, ending with `("end", "réponse x s")` |
| `say_info(text)` | `str` | `None` | any | puts `("info", text)` |
| `drain_llm_queue()` | — | `None` | Tk thread, every 50 ms | empties `llm_queue` into `write_talk()` |
| `write_talk(kind, text)` | `str`, `str` | `None` | Tk thread | writes to the panel **and** prints to the terminal |
| `close()` | — | `None` | Tk thread | closes the window, stops the LLM thread without waiting, waits for Stockfish's move, closes Stockfish |

**Queue message kinds (`kind`):**
- `"start"`: begins a "Chessmate :" line;
- `"piece"`: a piece of text;
- `"end"`: timings in grey;
- `"you"`: your question;
- `"info"`: a grey `[…]` line.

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
| `play(move)` | `chess.Move` | `chess.Board`: **a copy of the position before the move**, with its move stack. Raises `ValueError` if the move is illegal | `ChessApp.click_board()`, which passes it to `request_comment()`; `ChessApp.poll_engine()` |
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

## 5. `chess_game/commentator.py` — the two LLM roles

**Purpose:** builds what the LLM is told, and asks for the comment, the quiz or an answer.
- **Commentator:** comments your moves, in mode `"alone"` or **[stockfish]** `"stockfish"`.
- **GameChat:** answers your questions, knowing the game.

**Constants:**

| Name | Type | Meaning |
|---|---|---|
| `DEFAULT_CONFIG` | `str` | path of `laptop_chat/chess_config.toml` |
| `MODES` | `tuple[str, ...]` | `("alone",)` on branch 1, `("alone", "stockfish")` on branch 2 |
| `DEFAULTS` | `dict[str, dict]` | default settings, overwritten by the TOML: `ollama`, `conversation`, `commentator`, `game`, **[stockfish]** `analysis` (`depth = 14`) |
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
| `role` | `str` | `"commentator"` or `"conversation"` |

**Returns:** an `OllamaChat` with the role's model, `temperature`, `num_predict`, `num_ctx`, and the `[ollama]` host, `keep_alive` and `timeout_s`. It goes into `Commentator` or `GameChat`.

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
| `comment(board_before, move, chessmate_color)` | same | `Iterator[str]`: the comment, piece by piece (`OllamaChat.stream`). Raises `LlmError`; **[stockfish]** can also raise a Stockfish error from `review` | `ChessApp.comment_job()` → panel; `bench.run_position()` → `score_comment()` |
| `quiz(board_before, move, chessmate_color)` | same | `tuple[dict \| None, str]`: (answer parsed by `parse_json()`, `None` if it is not JSON; raw text). Asked with `format="json"` and `temperature = 0` | `bench.run_position()` → `score_quiz()` (benchmark only) |

### `parse_json(raw) -> dict | None`
| Parameter | Type | Meaning |
|---|---|---|
| `raw` | `str` | the LLM's text |

**Returns:** the JSON object. If there is text around it, the first `{…}` is used. Returns `None` if there is no JSON object, or if it's a list. **Used by:** `Commentator.quiz()`.

### `class GameChat`
#### `__init__(llm, system_prompt=None)`
| Parameter | Type | Meaning |
|---|---|---|
| `llm` | `OllamaChat` | the conversation model |
| `system_prompt` | `str \| None` | `None` = the persona of `chat_config.toml` (`[llm] system_prompt`), the same as the voice chat |

**Attribute:** `conversation: Conversation`. It remembers the last 6 exchanges and forgets them after 30 min of silence.

| Method | Parameters | Returns | Where the result goes |
|---|---|---|---|
| `game_context(board, chessmate_color, last_comment="")` (static) | `chess.Board` (current position), `chess.Color`, `str` | `str`: which side Chessmate plays, `OWNERSHIP_RULE`, every move with its owner (`owned_moves_text`), "Ton dernier coup" / "Dernier coup du joueur" (`last_moves_text`), "Tes pièces" / "Pièces du joueur", whose turn it is ("C'est à toi de jouer." / "C'est au joueur de jouer." / "La partie est terminée."), the FEN, and Chessmate's last comment | added to the end of the system prompt in `ask()` |
| `ask(question, board, chessmate_color, last_comment="")` | `str`, `chess.Board`, `chess.Color`, `str` | `Iterator[str]`: the answer, piece by piece. Raises `LlmError`. When it is complete, the exchange is saved in `conversation` | `ChessApp.ask_job()` → panel |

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
| `moves_text(board)` | `chess.Board` | `str`, numbered moves in standard (English) notation: `"1. e4 e5 2. Nf3"`. `"1... Kd7"` if the start position has Black to move; `""` if no moves | tests |
| `owner(color, chessmate_color)` | `chess.Color`, `chess.Color` | `str`: `"toi (Noirs)"` if `color` is Chessmate's, else `"le joueur (Blancs)"` | `owned_moves_text()` |
| `owned_pieces_text(board, chessmate_color)` | `chess.Board`, `chess.Color` | `str`, 2 lines: `"Tes pièces (Noirs) : …"` and `"Pièces du joueur (Blancs) : …"` | `position_context()`, `GameChat.game_context()` |
| `owned_moves_text(board, chessmate_color, last=20)` | `chess.Board` (with its move stack), `chess.Color`, `int` | `str`, one line per move with its owner, in words: `"1. le joueur (Blancs) : pion de e2 en e4"`, `"1... toi (Noirs) : pion de e7 en e5"`. Only the last `last` moves are detailed (a first line says how many are left out); `""` if no moves | `position_context()`, `GameChat.game_context()` |
| `last_moves_text(board, chessmate_color)` | `chess.Board`, `chess.Color` | `str`, 2 lines: `"Ton dernier coup : …."` and `"Dernier coup du joueur : …."` ("tu n'as pas encore joué" / "il n'a pas encore joué" if none) | `GameChat.game_context()` |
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

### `facts_text(review, board_before, move) -> str`
| Parameter | Type | Meaning |
|---|---|---|
| `review` | `MoveReview` | from `Analyzer.review()` (game) or `positions_truth.json` (benchmark) |
| `board_before` | `chess.Board` | position before the move |
| `move` | `chess.Move` | the move |

**Returns:** 5 to 7 lines. The move reviewed is always **the player's**, so Chessmate is the other colour (`me = not board_before.turn`) and the sides are named "tu (…)" / "le joueur (…)":
- `Qualité du coup du joueur : …`
- `Avant son coup : …`
- `Après son coup : …`: "la partie est nulle par pat (tu ne peux plus bouger…)" if the move stalemates;
- `Le meilleur coup du joueur aurait été : …`: only when the move was not `meilleur`/`bon`;
- `Ta meilleure réponse possible maintenant (ne promets pas de la jouer) : …`: if the game goes on. Chessmate's own best answer; at a low level the game may play another move, hence "ne promets pas";
- `Matériel après son coup : …`
- `Phase de jeu : …`

**Goes to:** `Commentator.facts()`, which adds it to the LLM's prompt under `STOCKFISH_INTRO`.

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
| `stream(messages, fmt=None, options=None)` | `list[dict]` (`{"role": "system"/"user"/"assistant", "content": str}`), `str \| None` (`"json"` = JSON answer), `dict \| None` (overrides this call only) | `Iterator[str]`: the reply, piece by piece | `Commentator.comment()`, `quiz()`, `GameChat.ask()` |

### `class Conversation`
#### `__init__(system_prompt, max_turns=6, timeout_s=300.0)`
| Parameter | Type | Meaning |
|---|---|---|
| `system_prompt` | `str` | the persona |
| `max_turns` | `int` | exchanges remembered |
| `timeout_s` | `float` | seconds of silence before forgetting; `GameChat` uses 1800 |

| Method | Parameters | Returns | Notes |
|---|---|---|---|
| `messages(user_text, now=None)` | `str`, `float \| None` | `list[dict]`: system + history + the new question | `GameChat.ask()` |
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
- `[conversation]`: model, temperature, num_predict, num_ctx;
- `[commentator]`: the same, plus `system_prompt`;
- **[stockfish]** `[analysis]`: depth;
- `[game]`: level.

## 14. Scripts

| Script | System | Does |
|---|---|---|
| `setup_alienware.sh` | Ubuntu | full install. For chess it adds `python3-tk`, `stockfish` (apt) and `chess` (pip). Skips what is already there |
| `run_chess.sh [args]` / `run_chess.sh bench [args]` | Ubuntu | activates `~/chessmate_venv`, then `python -m chess_game` or `python -m chess_game.bench` |

## 15. Tests

| File | Covers |
|---|---|
| `tests/test_chess.py` (14) | French descriptions, win chances and quality, the truth file, Stockfish review (real Stockfish, skipped if absent), `Game.play`, scoring, prompts, the two roles against a fake Ollama, JSON parsing, `loaded_models`/options, the benchmark end to end |
| `tests/test_chess_stockfish.py` **[stockfish]** (6) | evaluation in words, facts for a blunder, a good move and a stalemate, the analysis run once for the comment and the quiz, live analysis with the real Stockfish, the benchmark in both modes |
| `tests/conftest.py` | `FakeOllama`: a small HTTP server standing in for Ollama (`/api/tags`, `/api/ps`, `/api/chat`); `replies(payload)` chooses the answer from the request |

Run them with `python -m pytest tests` from `laptop_chat/`. They need no GPU and no Ollama.
