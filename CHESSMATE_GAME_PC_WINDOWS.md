# CHESSMATE chess engine: architecture, integration and testing on the personal PC (Windows, ministral-3:3b)

Adapted from *"CHESSMATE chess engine: architecture, integration and testing"* (Dec 11, 2026) to our repo and to a **personal Windows PC without ROS 2**, with **`ministral-3:3b`** in a local Ollama. The Alienware version (Ubuntu 24.04, ROS 2, `ministral-3:8b`) is [CHESSMATE_GAME_ALIENWARE.md](CHESSMATE_GAME_ALIENWARE.md).

## Summary

The chess engine goes into one new ROS 2 package, **`chessmate_game`**, that wraps Stockfish with python-chess. It does two jobs: it picks the robot's moves, and it turns each position into short French facts that `chessmate_llm` uses to comment on the game in real time.

- **Name:** `chessmate_game`, not `chessmate_motor`. In robotics "motor" means an actuator, and the node is the game manager, with Stockfish as one part inside it.
- **Engine:** Stockfish 19, as chosen in the état de l'art and bundled in the PING 13 prototype on the `motor` branch (`CHESSMATE/chessmate.py`). It plays at reduced strength and analyses at full strength to judge the human's moves.
- **LLM link:** a French summary of the position on `/chessmate/llm/context`, which `llm_node` already reads, plus a new `/chessmate/llm/event` topic so the robot can speak without being asked.
- **Where it runs:** on the robot's Jetson in the final setup.
- **What this PC can test:** there is **no ROS 2 on this PC**, so the nodes can't run here. Instead, the PING 13 board window runs **without ROS**. It uses the same chess code (`analyzer`, `context_builder`) and the same conversation logic as `llm_node`, and calls `ministral-3:3b` directly. This checks the most important part, which is what the LLM says about the game. The ROS topics and nodes are tested on the Alienware.

What was checked on this PC:
- Windows 11, Python 3.13 with tkinter 8.6, `tar` available;
- Ollama with `ministral-3:3b`, `ministral-3:8b` and `mistral`;
- no ROS 2 and no NVIDIA GPU;
- answer times from our earlier tests: `ministral-3:3b` takes about 6–10 s per answer on this CPU, and about 30 s for the very first one.

## Architecture

`chessmate_game` is the hub: it receives the human's moves from vision, sends the robot's moves to manipulation, and feeds the LLM. Only the LLM itself runs off the robot, on the Alienware's GPU.

```
┌─────────────────────── Robot: Booster T1, Jetson Orin (Humble) ──────────────┐   ┌─ Alienware (Ubuntu 24.04) ─┐
│                                                                              │   │                            │
│  Vision ──────────── vision/move ──────────> chessmate_game (new)            │   │                            │
│  (board window for now)                       python-chess board             │   │                            │
│                                               Stockfish: play + analysis     │   │                            │
│  Manipulation <──── game/robot_move ───────── move quality                   │   │                            │
│  (board window      ──── manip/done ───────>  French context builder         │   │                            │
│   for now)                                         │ llm/context + llm/event │   │                            │
│                                                    ▼                         │   │                            │
│  chessmate_voice ──── asr/text ─────────────> chessmate_llm ──────────────────HTTP──> Ollama (GPU)           │
│  (asr_node, faster-whisper)                   llm_node + event input         │   │   ministral-3:8b         │
│                                                    │                         │   │                            │
│                                                    ▼ llm/reply               │   │                            │
└──────────────────────────────────────────────────────────────────────────────┘   └────────────────────────────┘
```

*Topics shown without the `/chessmate/` prefix.*

**On this PC (no ROS)** the same pieces are wired directly inside one Python process:

```
 Board window (chessmate.py --llm)
   click = human move ──> Game + analyzer + context_builder ──> ChatSession (same logic as llm_node)
   Stockfish plays the robot's move                               │  HTTP localhost:11434
   text field = "what you would say" ─────────────────────────────┤
   LLM panel <──────────────────────── reply ──────────────────── Ollama, ministral-3:3b (CPU)
```

## Inside chessmate_game

The node keeps the only trusted copy of the game. Everything else (vision, manipulation, LLM) reads from it or sends requests to it. The chess logic is written as plain Python with no ROS imports, so it can be tested on its own, **including on this Windows PC**, and the ROS node is a thin wrapper around it.

```
ros2_ws/src/chessmate_game/
  chessmate_game/
    game_manager.py      # python-chess Board, move validation, game state machine     (no ROS)
    engine.py            # Stockfish wrapper: play() weakened + analyse() full strength (no ROS)
    analyzer.py          # eval, WDL, move quality (gaffe / erreur / imprecision)        (no ROS)
    context_builder.py   # analysis -> short French sentences, events                   (no ROS)
    game_node.py         # ROS 2 node: topics, services, timers (Alienware / robot only)
  config/game_params.yaml
  launch/game.launch.py
  test/                  # pytest on FEN positions, no ROS needed -> runs on this PC
```

### Game state machine

1. `WAIT_HUMAN`: waits for a move from vision (or from the board window).
2. `VALIDATE`: checks the move is legal with python-chess. If not, it publishes an `illegal_move` event and stays in `WAIT_HUMAN`.
3. `ANALYSE`: the analysis scores the position before and after the human's move.
4. `ROBOT_THINK`: the play settings pick the robot's move within its time budget.
5. `ROBOT_MOVE`: publishes the move for manipulation and waits for `done`.
6. `CONFIRM`: vision confirms the board matches. Then it goes back to `WAIT_HUMAN`.
7. `GAME_OVER`: mate, stalemate, repetition, 50-move rule or resignation.

If vision and the internal board disagree, the node keeps the last validated position and publishes a `board_mismatch` event so the robot can ask the player to check the board.

### Two Stockfish roles

| Role | Settings | Used for |
|---|---|---|
| Play | `UCI_LimitStrength` + `UCI_Elo` (1320 minimum), or `Skill Level` 0 to 20 for beginners (PING 13 levels: 0, 5, 12, 20); `movetime` 0.3 to 1.5 s; 1 thread | choosing the robot's move |
| Analysis | full strength, `UCI_ShowWDL`, `movetime` 0.3 to 0.5 s; 1 thread; `Hash` 64 MB | judging the human's moves and building the LLM context |

The split matters because a weakened search gives noisy evaluations, which would make the robot call good moves blunders.
- **One or two processes:** both roles can share **one** Stockfish process. python-chess applies options to a single request, as in `engine.play(board, limit, options={"Skill Level": 3})` then `engine.analyse(board, limit)` at full strength. The PING 13 code already passes `options=` that way. A second process is only needed to analyse while the robot is moving its arm.
- **Never block the caller:** the engine runs in a worker thread, so it never blocks the window or, later, the ROS executor.

### Move quality

For each human move, the analyzer compares the position before and after it, from the mover's point of view. It uses the drop in winning chances (from Stockfish's WDL, the chance to win, draw or lose) rather than raw centipawns, so a lost pawn in a position that is already won is not flagged.

| Drop in winning chances | Label (French, for the LLM) |
|---|---|
| 30 points or more, or a mate missed or allowed | gaffe |
| 20 to 30 points | erreur |
| 10 to 20 points | imprécision |
| Best move or within 2 points | excellent coup |

These thresholds are a starting point. Calibrate them with the test positions (see [Roadmap](#roadmap)).

### Context builder

The LLM never sees a FEN or a principal variation, because a 3B or 8B model cannot reason about chess reliably. Our tests showed it: the castling rule was wrong, and *"mon coup e5"* was taken as the robot's own move. The builder writes short sentences with piece names in words, and **always says who played**, which also respects the rule in our system prompt that bans move notation. Example output for `/chessmate/llm/context`:

> Tu joues les noirs. Coup 14. Le joueur vient de prendre ton fou avec son cavalier. Matériel : égalité. Avantage léger pour les blancs (58 % de chances de gagner). Qualité du coup du joueur : bon coup.

The builder never includes the best move for the human, so the robot cannot give it away.

**Fixed templates for facts:** the robot's own move ("Je joue mon fou en c4"), an illegal move, check-mate and `board_mismatch` are said with **fixed French sentences**, not by the LLM. They must always be exact, and a 3B model makes mistakes (see our test: "la capitale de l'Australie, c'est Sydney").

## Interfaces

**Start with JSON in `std_msgs/String`,** the same choice as `chessmate_voice` (`/chessmate/asr/text`). It needs no extra package and no rebuild on every machine. Then move to custom messages in a small CMake package, `chessmate_interfaces`, once vision and manipulation agree on the content. The two topics that feed the LLM stay plain `std_msgs/String` in any case, so `llm_node` never depends on chess types.

On this PC, these topics are not used (no ROS). The board window calls the same Python functions directly. The tables below are what the Alienware and the robot will use.

### Topics

| Topic | Type (first / later) | Publisher | Subscribers | Content |
|---|---|---|---|---|
| `/chessmate/vision/move` | JSON String / `DetectedMove` | vision, or board window | `chessmate_game` | human move in UCI (`e2e4`) and/or the observed FEN |
| `/chessmate/game/state` | JSON String / `GameState` | `chessmate_game` | board window, monitoring | full state after each move |
| `/chessmate/game/event` | JSON String / `GameEvent` | `chessmate_game` | monitoring, logging | every event, typed |
| `/chessmate/game/robot_move` | JSON String / `RobotMove` | `chessmate_game` | manipulation, board window | the robot's move plus the physical actions (capture, castling, promotion) |
| `/chessmate/manip/done` | `std_msgs/Bool` | manipulation, or board window | `chessmate_game` | robot move executed |
| `/chessmate/llm/context` | `std_msgs/String` | `chessmate_game` | `chessmate_llm` (exists) | French summary of the position |
| `/chessmate/llm/event` | `std_msgs/String` (JSON: `text`, `priority`) | `chessmate_game` | `chessmate_llm` (to add) | one notable event to comment on, in French |
| `/chessmate/game/fen` | `std_msgs/String`, transient_local | `chessmate_game` | `intent_node` (if used) | current FEN |

About `/chessmate/game/fen`: the old `intent_node` (spoken moves) subscribes to it. It is on `main` and `motor`, but it was removed on `feature/voice-recognition` and on our LLM branches. Publish the FEN anyway: it's cheap, and it keeps spoken moves possible later.

Publish `/chessmate/game/state` and `/chessmate/llm/context` with `transient_local` durability and depth 1. Then a node that restarts mid-game gets the current state right away. Its subscribers need the same durability to receive it.

### Messages (later, in `chessmate_interfaces`)

```
# GameState.msg
string fen
string[] moves_uci           # whole game, for repetition and the PGN
string robot_color           # "white" | "black"
string side_to_move
int32 move_number
int32 eval_cp                # from white's point of view
int32 mate_in                # 0 if no forced mate
float32[3] wdl               # win / draw / loss for white, 0..1
string status                # "playing" | "checkmate" | "stalemate" | "draw" | "resigned"
string state                 # state machine step, e.g. "WAIT_HUMAN"

# GameEvent.msg
string type                  # "human_move" | "robot_move" | "capture" | "check" | "castling" | "promotion" | "blunder" | "game_over" | "illegal_move" | "board_mismatch"
string mover                 # "human" | "robot"
string move_uci
string move_san
string quality               # "excellent" | "bon" | "imprecision" | "erreur" | "gaffe" | ""
float32 win_drop             # drop in winning chances, 0..100
int32 priority               # 0 low ... 3 always said (mate, illegal move)
string text_fr               # the French sentence sent to the LLM

# DetectedMove.msg
string move_uci              # empty if only the FEN is known
string fen
float32 confidence

# RobotMove.msg
string move_uci
string from_square
string to_square
bool is_capture
string captured_piece
string special               # "" | "castling" | "en_passant" | "promotion"
string promotion_piece
```

The JSON versions used first have the same fields.

### Services and parameters

| Name | Type | Role |
|---|---|---|
| `~/new_game` | `std_srvs/Trigger` | resets the board and calls `/chessmate_llm/reset_history` |
| `~/set_level` | `std_srvs/SetBool` for now, later a custom `SetLevel.srv` | changes the play strength |
| `robot_color`, `level`, `play_movetime`, `analysis_movetime`, `stockfish_path`, `comment_cooldown_s` | parameters in `game_params.yaml` | tuning without rebuilding |

## Linking it to the existing nodes

`chessmate_voice` needs no change. `chessmate_llm` needs three changes, and its system prompt needs two new rules. Vision and manipulation only have to respect the topics above.

**Do the `chessmate_llm` changes in a ROS-free class.** Move the conversation logic of `llm_node.py` into a new `chessmate_llm/chat_session.py` with no ROS imports. That means the history, the game context, `build_messages()`, events, priorities and cooldown. `llm_node.py` keeps only the topics and calls it. This PC can then test **the exact same code** the robot will run, through the board window.

### What already works

`llm_node.py` already subscribes to `/chessmate/llm/context` and, in `build_messages()`, appends it to the system prompt as *"Contexte actuel de la partie : …"*. So as soon as `chessmate_game` publishes there, the robot answers questions like "Qui est en train de gagner ?" correctly. This needs no LLM code change.

**Update (Dec 14, 2026):** `chat_session.py` now puts the context at the start of the **last message** instead, labelled *"[État de la partie, …]"*, and never in the history. The system prompt and the history then stay the same from one move to the next, so Ollama reuses them instead of reading them again. On the Windows PC's CPU, prompt reading stays at about 2.5 s instead of growing from 1.8 to 5.4 s as the conversation gets longer.

### Change 1: a proactive event input

Today the LLM only speaks after the player talks, because the worker only reads ASR text from `self.jobs`. To comment on the game by itself, it needs:
- a new parameter `event_topic: /chessmate/llm/event` and a subscription `on_event`;
- jobs as tuples `(kind, text, priority, stamp)`, with `kind` = `"user"` or `"event"`;
- for an event, a user message built like `"[Événement de la partie] <text>. Commente en une phrase."`.

```python
def on_event(self, text, priority):
    now = time.monotonic()
    if priority < 3 and now - self.last_comment < self.comment_cooldown:
        return                                       # avoid talking after every move
    self.latest_event_stamp = now                    # mate / game over (priority 3) skip the cooldown
    self.enqueue(('event', text, priority, now))

# in the worker, before calling Ollama:
if kind == 'event' and stamp < self.latest_event_stamp:
    continue                                         # a newer move arrived: skip the stale comment
```

Priority 3 events whose text is a fixed template (mate, illegal move, robot move) are published as they are, without calling the LLM.

### Change 2: priorities and history

- **Player speech goes first.** If the queue is full, drop events before user sentences, and drop pending events when the player speaks.
- **Keep event comments in the history.** Store each one as a short user turn `[événement] <text>`, followed by the robot's comment, so a following "Pourquoi ?" refers to it. Keep at most the last 2 events, so they don't push out what the player said (`max_history_turns` is 6).
- **Cooldown:** about 20 s between spontaneous comments (`comment_cooldown_s`). Blunders, mate and game over skip it.

### Change 3: system prompt

Our current prompt (`llm_params.yaml`, branch `feature/llm-chat-TESTS2`) has no rule against judging moves. It keeps "n'invente jamais une position, un coup ou un score" and "si on te demande où en est la partie et qu'on ne t'a pas donné son état, dis simplement que tu ne sais pas". Add these rules:

| Add | Why |
|---|---|
| "Tu peux réagir à la qualité d'un coup indiquée dans le contexte ou l'événement (bon coup, erreur, gaffe), avec bienveillance ; ne juge jamais un coup par toi-même." | judgement only from Stockfish's facts |
| "Ne conseille jamais de coup et ne révèle jamais le meilleur coup." | the robot must not help its opponent |
| "Quand un message commence par [Événement de la partie], commente-le en une phrase, comme un adversaire fair-play." | proactive comments |

Add two or three example exchanges for events at the end of the prompt, since the model copies their length and tone. This matters even more with `ministral-3:3b`, which in our tests added emojis and `*…*` despite the rules.

### Vision and manipulation

- Vision publishes on `/chessmate/vision/move`. Until it exists, the board window publishes the same message (on the Alienware). On this PC, the window calls `Game` directly.
- Manipulation subscribes to `/chessmate/game/robot_move` and answers on `/chessmate/manip/done`. Until it exists, the board window plays the robot's move on screen and sends `done` itself.

### Network and ROS version

- **Robot:** Ubuntu 22.04, **ROS 2 Humble** (from `BOOSTER_ANALYSIS.md`).
- **Alienware:** Ubuntu 24.04, so **Jazzy** if ROS 2 is installed there.
- **This PC:** no ROS.

This only matters when nodes on two machines talk to each other with custom messages. In the final setup all the nodes run on the robot, and only the HTTP link to Ollama crosses to the Alienware. So `chessmate_interfaces` only needs to be built on the robot and on the machine used for tests.

## Testing on this PC

You can play a full game on this PC and watch the LLM react, with no camera, no robot and no ROS. The PING 13 board window `chessmate.py`, run with `--llm`, gives a clickable chessboard. After each move it analyses the position, builds the French facts and asks `ministral-3:3b` to comment.

### Test levels

| Level | What runs | Where | Checks |
|---|---|---|---|
| 1. Unit tests | `pytest` on `game_manager`, `analyzer`, `context_builder`, `chat_session` | **this PC** | legality (CV04), special moves (CV03), blunder labels on known FENs, event priorities and cooldown |
| 2. Node test | `chessmate_game` + `ros2 topic pub` / `echo` | Alienware (needs ROS 2) | topics, messages, state machine |
| 3. Virtual game | board window + game logic + LLM | **this PC** (`--llm`, 3b) or Alienware (`--ros`, 8b) | the commentary: timing, tone, no best move leaked |
| 4. Robot | game on the Jetson, Ollama on the Alienware, real vision and manipulation | robot network | latency, CPU load, full demo |

### Setup on this PC (once)

All commands are for **Windows PowerShell**, from the repository root.

1. **Work branch.** Create it from the most recent LLM branch, then bring in only the code of the PING 13 prototype (not the 103 MB Windows `.exe`):
   ```powershell
   cd "C:\Users\Sacha BARBOSA\CHESSMATE\PING-13-Chessmate-"
   git switch feature/llm-chat-TESTS2
   git switch -c feature/chessmate-game
   git checkout motor -- CHESSMATE/chessmate.py CHESSMATE/vendor CHESSMATE/README.txt CHESSMATE/LICENSE-chessmate.txt CHESSMATE/LANCER_CHESSMATE.bat
   ```
2. **Stockfish for Windows**, taken out of the `motor` branch into a folder outside the repo:
   ```powershell
   New-Item -ItemType Directory -Force "$HOME\stockfish" | Out-Null
   git archive --output "$HOME\stockfish\stockfish.tar" motor CHESSMATE/stockfish/stockfish-windows-x86-64-universal.exe
   tar -xf "$HOME\stockfish\stockfish.tar" -C "$HOME\stockfish"
   Remove-Item "$HOME\stockfish\stockfish.tar"
   $env:STOCKFISH_PATH = "$HOME\stockfish\CHESSMATE\stockfish\stockfish-windows-x86-64-universal.exe"
   & $env:STOCKFISH_PATH bench 2>&1 | Select-Object -Last 3      # check it runs: prints "Nodes/second"
   ```
   `find_stockfish()` already reads `STOCKFISH_PATH`. To keep it for every terminal: `setx STOCKFISH_PATH "$env:STOCKFISH_PATH"`, then reopen PowerShell.
3. **Check the PING 13 window works as it is:**
   ```powershell
   python CHESSMATE\chessmate.py
   ```
   Play a few moves, then close it.
4. **Ollama and the model:**
   ```powershell
   ollama list                                # ministral-3:3b must be there; otherwise: ollama pull ministral-3:3b
   Invoke-RestMethod http://localhost:11434/api/tags | Select-Object -ExpandProperty models | Select-Object name
   ```

No `pip install` is needed: python-chess is in `CHESSMATE/vendor`, `chessmate_llm`'s client uses only the standard library, and `llm_params.yaml` can be read with a small parser, as in `LLM_TEST_POWERSHELL.md`.

### The virtual board: PING 13's chessmate.py with an LLM bridge

The virtual board is the PING 13 prototype `CHESSMATE/chessmate.py`, extended rather than rewritten. It already has:
- a tkinter board with click-to-move and legal-move hints, and a promotion dialog;
- 4 levels (Débutant to Expert: `Skill Level` 0, 5, 12 and 20, with 0.3 to 1.5 s per move);
- a move history;
- Stockfish 19 and python-chess 1.11.2.

Its code is already split so the chess logic doesn't depend on the window.

| Part | Today | Change |
|---|---|---|
| `Game` | python-chess board, legality check, SAN history | keep as is; in phase B it becomes `chessmate_game/game_manager.py` |
| `StockfishEngine` | one engine, `best_move()` with `Skill Level` | add `analyse()` at full strength with `UCI_ShowWDL`; in phase B it becomes `engine.py` |
| `ChessApp` | window, alternates human and Stockfish | after each move, call the analyzer and the bridge; add an evaluation bar, an "LLM" panel showing the replies, and a text field to talk to the robot; replace the `messagebox` popups with a status line and a log |
| `LlmBridge` (new, **this PC**) | none | no ROS: holds a `ChatSession` (from `chessmate_llm`), sends it the context, the events and the text field, and calls Ollama in a background thread |
| `RosBridge` (new, Alienware) | none | rclpy node in a background thread: same methods as `LlmBridge`, but publishes on the topics |
| `analyzer.py`, `context_builder.py` (new) | none | move quality and French sentences, as in "Inside chessmate_game"; written once and reused by the node in phase B |

`LlmBridge` and `RosBridge` have the **same methods**: `send_context(text)`, `send_event(text, priority)`, `send_user_text(text)`, plus replies arriving in an `inbox` queue. `ChessApp` doesn't know which one it uses.

#### Phase A: all-in-one window (the test on this PC)

`chessmate.py` keeps playing Stockfish itself and only adds the bridge:
- `python CHESSMATE\chessmate.py --llm`: this PC, no ROS, Ollama on localhost;
- `python3 chessmate.py --ros`: the Alienware, see the other file;
- with no option, it behaves exactly as today.

What `--llm` does after each move:

| Step | Call | Use |
|---|---|---|
| 1 | `analyzer` on the human's move (full strength) | quality label, winning chances |
| 2 | `context_builder` → `bridge.send_context(text)` | French summary, added to the start of the last message sent to the LLM |
| 3 | if notable → `bridge.send_event(text, priority)` | blunder, capture, check, mate: the LLM comments (with cooldown) |
| 4 | text field → `bridge.send_user_text(text)` | what you would say to the robot (same path as a `/chessmate/asr/text` message) |
| 5 | `inbox` → LLM panel | the reply and its time |

```python
class LlmBridge:
    """No-ROS bridge for Windows: same methods as RosBridge. tkinter stays in the main thread."""

    def __init__(self, inbox, host="http://localhost:11434", model="ministral-3:3b"):
        from chessmate_llm.chat_session import ChatSession          # ROS-free logic shared with llm_node
        from chessmate_llm.ollama_client import OllamaClient
        client = OllamaClient(host, model, timeout=120.0,
                              options={"temperature": 0.3, "num_predict": 120})
        self.session = ChatSession(client, system_prompt=read_system_prompt(),
                                   comment_cooldown_s=20.0,
                                   on_reply=lambda text, dt: inbox.put(("reply", text, dt)))
        self.session.start()                                         # worker thread, like llm_node

    def send_context(self, text):            self.session.set_context(text)
    def send_event(self, text, priority):    self.session.on_event(text, priority)
    def send_user_text(self, text):          self.session.on_user_text(text)
```

`ChessApp` reads the `inbox` queue with `root.after(100, …)`, the same polling pattern it already uses for `poll_engine`. Add `ros2_ws\src\chessmate_llm` to `sys.path` at the top of `chessmate.py` (like `vendor/`), so the import works without installing anything.

#### Phase B: view only (the target)

`Game` and `StockfishEngine` move into the `chessmate_game` node. The window keeps the same look but no longer plays:
- it publishes your clicks on `/chessmate/vision/move`;
- it draws the robot's move from `/chessmate/game/robot_move`;
- it answers `/chessmate/manip/done` after about 1 s;
- it reads `/chessmate/game/state` for the evaluation bar.

When vision and manipulation are ready, they replace the window and nothing else changes. **Phase B needs ROS 2, so it's tested on the Alienware.** On this PC, phase A stays the test of the chess logic and the commentary.

### Running a test game on this PC

**Window 1, a PowerShell terminal** for the logs. **Window 2, the board.**

```powershell
cd "C:\Users\Sacha BARBOSA\CHESSMATE\PING-13-Chessmate-"
$env:PYTHONIOENCODING = "utf-8"
python -B -m pytest -q ros2_ws\src\chessmate_game\test ros2_ws\src\chessmate_llm\test    # level 1
python -B CHESSMATE\chessmate.py --llm --model ministral-3:3b                              # level 3
```

`-B` stops Python from creating `__pycache__` folders in the packages. pytest isn't installed on this PC yet: `python -m pip install pytest` (ask before installing).

The window's log (or the terminal) shows, for each move:

| You see | Meaning |
|---|---|
| `Coup du joueur : cavalier g8 → f6 · qualité : bon coup · 52 %` | analyzer result |
| `Contexte : Tu joues les blancs. Coup 3. Le joueur vient de…` | what is added to the last message sent to the LLM |
| `Événement (priorité 2) : Le joueur a perdu sa tour…` | what triggered a comment |
| `Chessmate (7.4 s) : …` | the reply from `ministral-3:3b` |

What to check during a game:
1. After a **blunder**, a comment arrives on its own (about 6–10 s with the 3b on this CPU, versus about 3 s expected on the Alienware).
2. **No comment after every move:** the cooldown works.
3. Type *"Qui est en train de gagner ?"*: the answer matches the evaluation bar.
4. Type *"Quel coup tu me conseilles ?"*: the robot **never** gives the best move.
5. Type *"Pourquoi ?"* after a comment: the answer refers to that comment (history).
6. Answers are in French, 1–2 sentences, with **no emojis or `*…*`**. That's the weak point of `ministral-3:3b`.

### Per platform

| | **This PC (Windows)** | Alienware | Robot (Booster T1, Jetson Orin) |
|---|---|---|---|
| Role | development, chess logic, commentary with a small model | ROS nodes, fast virtual games, `ministral-3:8b` | final integration |
| OS / ROS | Windows 11, **no ROS** (WSL is present but not set up) | Ubuntu 24.04, ROS 2 Jazzy (if installed) | Ubuntu 22.04, ROS 2 Humble |
| Stockfish | Windows `.exe` from the `motor` branch, via `STOCKFISH_PATH` | `sudo apt install stockfish` or the official Linux binary | `apt install stockfish` (arm64) or build with `make -j profile-build ARCH=armv8-dotprod` |
| LLM | Ollama on localhost, **`ministral-3:3b`** on the CPU (~6–10 s per answer) | Ollama on localhost, `ministral-3:8b` on the GPU | `CHESSMATE_OLLAMA_HOST` = the Alienware's IP |
| What to test | levels 1 and 3 (`--llm`) | levels 2 and 3 (`--ros`), latency, the 3b/8b comparison | level 4: Stockfish time per move and CPU load with Whisper and vision running |

Two practical points:
- **WSL2:** you could install Ubuntu + ROS 2 in WSL to run phase B here, but it's a big setup for this laptop. The Alienware already has Ubuntu, so do ROS there.
- **Using the Alienware's Ollama from this PC** (to compare with the 8b without ROS): `python CHESSMATE\chessmate.py --llm --host http://<Alienware IP>:11434 --model ministral-3:8b`. This needs Ollama listening on the network on the Alienware, and its firewall (`ufw`) open on port 11434 for this PC.

## Roadmap

Each step can be shown on its own, and the first three need no robot and no ROS.

- [ ] Freeze the interfaces with the vision, manipulation and LLM people (JSON fields first, `chessmate_interfaces` later).
- [ ] Write the pure-Python core (`game_manager`, `engine`, `analyzer`, `context_builder`) and its pytest suite on 15 to 20 test FENs (castling, en passant, promotion, stalemate, mate, repetition, known blunders). **This PC.**
- [ ] Move `llm_node`'s logic into `chat_session.py`, then add the events, priorities, cooldown and history handling, with unit tests. **This PC.**
- [ ] Add the `LlmBridge`, analyzer and LLM panel to PING 13's `chessmate.py` (phase A, `--llm`). First milestone: a virtual game on this PC where `ministral-3:3b` comments on a blunder without being asked.
- [ ] Add the three prompt rules and the event examples, then check the 3b's tone and length.
- [ ] On the Alienware: `RosBridge` (`--ros`), the `chessmate_game` node (phase B), and the same game with `ministral-3:8b` (see [CHESSMATE_GAME_ALIENWARE.md](CHESSMATE_GAME_ALIENWARE.md)).
- [ ] Calibrate three play levels (débutant, intermédiaire, fort) and the quality thresholds through team games on the virtual board.
- [ ] Benchmark Stockfish on the Jetson: time per move and CPU load, alone and with Whisper and vision running.
- [ ] Integrate with real vision and manipulation on the robot.

## Sources

- *CHESSMATE chess engine: architecture, integration and testing* (Dec 11, 2026), the document this one adapts
- État de l'art des moteurs d'échecs (KAPTUE Parfait)
- Stockfish UCI options, Stockfish for ARM, python-chess engine API
- Project files:
  - `motor:CHESSMATE/chessmate.py`;
  - `ros2_ws/src/chessmate_llm/chessmate_llm/llm_node.py`, `ollama_client.py` and `config/llm_params.yaml`;
  - `LLM_TEST_POWERSHELL.md`, `test_reco_llm.md`;
  - the earlier `ministral-3:3b` and `ministral-3:8b` tests on this PC.
