# Playing against Chessmate (laptop_chat): Windows PC and Alienware

How to **play a game** in the `laptop_chat` game window: Stockfish chooses Chessmate's moves, the LLM gives it words, and you can talk to it in the text field. This guide is only about playing. What Chessmate does and why is in [CHESS.md](CHESS.md); the voice chat is in [README.md](README.md) and [TUTORIAL.md](TUTORIAL.md).

Branch: `feature/chessmate_game_alienware2` (our work + ALemasson974's `feature/chess-llm-stockfish`).

| | Personal PC (Windows) | Alienware (Ubuntu 24.04) |
|---|---|---|
| LLM | `ministral-3:3b`, on the CPU | `mistral-small3.2:24b` (the default in `chess_config.toml`), on the GPU |
| Time per remark | about 10–20 s | about 1–3 s |
| Answer quality | more invented details: the settings are made for the 24B | what the settings are made for |
| Start with | `python -B -m chess_game --model ministral-3:3b` | `./run_chess.sh` |

## 1. On the Windows PC

### One-time setup

All commands are for **PowerShell**.

1. **The branch:**
   ```powershell
   cd "C:\Users\Sacha BARBOSA\CHESSMATE\PING-13-Chessmate-"
   git switch feature/chessmate_game_alienware2
   git pull
   ```
2. **Python 3.11 or newer**, with tkinter and python-chess:
   ```powershell
   python --version                                   # 3.11+ (this PC: 3.13)
   python -c "import tomllib, tkinter, chess; print('OK', chess.__version__)"
   ```
   If `chess` is missing: `python -m pip install chess`.
3. **Stockfish for Windows**, taken from the `motor` branch into `$HOME\stockfish` (outside the repo). Skip this if `$HOME\stockfish\CHESSMATE\stockfish\stockfish-windows-x86-64-universal.exe` already exists:
   ```powershell
   New-Item -ItemType Directory -Force "$HOME\stockfish" | Out-Null
   git archive --output "$HOME\stockfish\stockfish.tar" motor CHESSMATE/stockfish/stockfish-windows-x86-64-universal.exe
   tar -xf "$HOME\stockfish\stockfish.tar" -C "$HOME\stockfish"
   Remove-Item "$HOME\stockfish\stockfish.tar"
   ```
   Don't pipe `git archive` into `tar`: Windows PowerShell corrupts the archive ("Damaged tar archive").
4. **Ollama and the model** (the Ollama app must be running):
   ```powershell
   ollama list                                        # ministral-3:3b must be listed
   ollama pull ministral-3:3b                         # only if it's missing
   ```

### Each time you play

```powershell
cd "C:\Users\Sacha BARBOSA\CHESSMATE\PING-13-Chessmate-\laptop_chat"
$env:STOCKFISH_PATH = "$HOME\stockfish\CHESSMATE\stockfish\stockfish-windows-x86-64-universal.exe"
$env:PYTHONIOENCODING = "utf-8"
python -B -m chess_game --model ministral-3:3b
```

- `--model ministral-3:3b` is **required** on this PC. Without it the game asks Ollama for `mistral-small3.2:24b` (~15 GB), which this PC can't run.
- The two `$env:` lines only last for this PowerShell window. To keep `STOCKFISH_PATH`: `setx STOCKFISH_PATH "$env:STOCKFISH_PATH"`, then open a new PowerShell.
- The first remark takes longer (the model loads), then about 10–20 s each.
- You can also try `--model ministral-3:8b`: better answers, but about a minute per answer on this CPU.

## 2. On the Alienware

### One-time setup

In a terminal opened **on the Alienware's screen** (`Ctrl+Alt+T`), not through SSH: the game is a window.

```bash
cd ~/repo_chessmate/PING-13-Chessmate-
git status                                   # no modified files, otherwise ask who worked here last
git fetch origin
git checkout feature/chessmate_game_alienware2
git pull
cd laptop_chat
chmod +x setup_alienware.sh run_chess.sh
./setup_alienware.sh
```

`setup_alienware.sh` asks for your password and installs what is missing: system packages (including Stockfish and tkinter), a Python environment, Ollama, `mistral-small3.2:24b` (~15 GB) and Whisper (~3 GB). It skips what is already installed, so you can run it again safely.

**If the voice node's environment `~/chessmate_venv` already exists** (made with [test_reco_llm.md](../docs/tests/test_reco_llm.md)): the setup script uses the same name by default. When that environment lacks the game's packages, the script runs `python3 -m venv` on it again, which turns off its `--system-site-packages` setting, and the ROS voice node can no longer find `rclpy`. To avoid it, give the game its own environment, in the setup and every time you play:
```bash
ls ~/chessmate_venv 2>/dev/null && echo "exists: use CHESSMATE_VENV"
CHESSMATE_VENV=~/laptop_chat_venv ./setup_alienware.sh
```

### Each time you play

```bash
cd ~/repo_chessmate/PING-13-Chessmate-/laptop_chat
./run_chess.sh
# or, with its own environment (see above):
CHESSMATE_VENV=~/laptop_chat_venv ./run_chess.sh
```

While playing, in another terminal: `ollama ps` must show `mistral-small3.2:24b` with `100% GPU`. Otherwise the answers are slow (see Troubleshooting).

## 3. Options (both machines)

On Windows, write `python -B -m chess_game` instead of `./run_chess.sh` (and keep `--model ministral-3:3b`).

| Command | Does |
|---|---|
| `./run_chess.sh` | play, Chessmate talks with the Stockfish facts (mode `stockfish`, the default) |
| `./run_chess.sh --no-llm` | play only, Chessmate stays silent (good to check the window) |
| `./run_chess.sh --mode alone` | Chessmate talks without the Stockfish facts (only the position): to compare |
| `./run_chess.sh --model ministral-3:8b` | another Ollama model |
| `./run_chess.sh bench --limit 5` | the benchmark on 5 test positions instead of a game (Alienware; see [CHESS.md](CHESS.md)) |

## 4. In the window

- **Sidebar:** *Difficulté* (Stockfish's strength **and** Chessmate's tone: Débutant patient … Expert competitive) and *Cadence* (no clock, or 3 to 30 minutes). Both apply to the **next game**.
- **Clocks** at the top right, if a time control is chosen. Out of time = game lost.
- **Text field under the board:** talk to Chessmate at any time. Everything is in one memory, so it remembers what it asked you.
- **The terminal** shows everything Chessmate says, with its timings, and why it stays quiet (`[Chessmate se tait après votre coup (bon)]`).

What Chessmate does on its own:
- it plays its move after about 5 s;
- it talks about a move only **sometimes**: 12 % of your ordinary moves, 50 % after a blunder, a mistake, a check, a big capture or a promotion, 10 % of its own moves, and never within 40 s of its last remark. The end of the game always gets a sentence;
- if nobody moves or speaks for 30–60 s, it may start a conversation (70 % of the time, once per silence);
- if you **ask for an analysis** (*"analyse la position"*, *"pourquoi c'était mauvais ?"*, *"je joue quoi ?"*, *"qui est mieux ?"*), it answers in 3–5 sentences from Stockfish's facts. The moves it suggests are checked with python-chess before they are shown, so the answer appears all at once.

## 5. Changing the parameters

Everything is in [chess_config.toml](chess_config.toml) (Chessmate's personality is in [chat_config.toml](chat_config.toml), `[llm] system_prompt`). Restart the game after a change. These files are shared by everyone on the branch: commit a change only if the team agrees.

| Section and key | Default | Effect |
|---|---|---|
| `[partner] model` | `mistral-small3.2:24b` | the LLM (on Windows, use `--model` instead of changing it) |
| `[partner] temperature` | 0.7 | lower = fewer inventions, less variety |
| `[partner] rules` | | the game rules added to the personality (when to talk, no notation, no advice unless asked…) |
| `[talk] move_chance` / `notable_chance` / `own_move_chance` | 0.12 / 0.5 / 0.1 | how often it talks after your ordinary moves / notable moves / its own moves |
| `[talk] min_gap_s` | 40 | minimum time between two remarks on moves |
| `[talk] idle_min_s` / `idle_max_s` / `idle_chance` | 30 / 60 / 0.7 | when and how often it starts a conversation while you think |
| `[game] level` / `clock` | Débutant / 10 min | starting values of the sidebar |
| `[game] move_delay_s` | 5 | how long Chessmate waits before playing |
| `[analysis] depth` | 14 | depth of the Stockfish analysis of your moves |

## 6. Things to check during a game

| # | Try | Expected |
|---|---|---|
| 1 | Play a few normal moves | Chessmate plays after about 5 s and doesn't talk after every move |
| 2 | Leave your queen where it can be taken | sometimes a remark (50 %), never a made-up move |
| 3 | *Qui est mieux ?* | matches the position (a clear blunder should be visible in the answer) |
| 4 | *Analyse la position* | 3–5 sentences; every suggested move is legal |
| 5 | *Tu joues quelle couleur ? Et moi ?* | right colours |
| 6 | *Tu aimes la musique ?* | an answer about music |
| 7 | Wait 30–60 s without moving or talking | sometimes it starts a conversation |
| 8 | Play with a 3-minute clock | clocks run; out of time = game lost |

## 7. Troubleshooting

| Problem | Fix |
|---|---|
| `STOCKFISH_PATH introuvable` / `Stockfish introuvable` | Windows: redo setup step 3 and the `$env:STOCKFISH_PATH` line. Alienware: `sudo apt install stockfish` |
| `No module named 'chess'` (Windows) | `python -m pip install chess` |
| `No module named 'tomllib'` | Python older than 3.11: install a newer Python |
| `No virtual environment at ~/chessmate_venv` (Alienware) | run `./setup_alienware.sh` |
| Chessmate never answers, the terminal shows an Ollama error | Ollama not running (Windows: start the app; Alienware: `sudo systemctl start ollama`), or the model isn't pulled (`ollama list`) |
| `model "mistral-small3.2:24b" not found` on Windows | you forgot `--model ministral-3:3b` |
| `_tkinter.TclError: no display name` (Alienware) | you're in SSH: open the terminal on the Alienware's screen |
| Slow answers on the Alienware | `ollama ps` must say `100% GPU`; if not: `nvidia-smi`, then `sudo systemctl restart ollama` |
| Accents garbled (Windows) | `$env:PYTHONIOENCODING = "utf-8"` before starting |
