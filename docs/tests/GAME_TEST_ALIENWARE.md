# Testing the chess game + LLM on the Alienware (Ubuntu, mistral-small3.2:24b)

This guide tests the `main` branch (everything is merged there since Dec 17, 2026) on the Alienware (Ubuntu 24.04, RTX 5090, Ollama as a service, ROS 2). It follows [CHESSMATE_GAME.md](../design/CHESSMATE_GAME.md) and is the Alienware version of [GAME_TEST_PC_WINDOWS.md](GAME_TEST_PC_WINDOWS.md).

| Level | What | Needs ROS | Why on the Alienware |
|---|---|---|---|
| 1. Unit tests | chess logic + conversation logic | no | same tests as on the PC, to check the branch on Linux |
| 2. `llm_node` through the topics | the robot's LLM node receives the game context and events on ROS topics | **yes** | **never run under real ROS yet**: the Windows PC has no ROS |
| 3. Virtual game | board window + Stockfish + `mistral-small3.2:24b` on the GPU | no | answer quality and speed of the 24B (the 3b on the PC invents things and takes 7–10 s) |

**Not possible yet:** the board publishing on ROS topics (`chessmate.py --ros`) and the `chessmate_game` ROS node (phase B) aren't written. So in level 3 the board talks to Ollama directly, and in level 2 the game is simulated by a test script.

All commands are for a **bash terminal opened in the Alienware's graphical session** (`Ctrl+Alt+T`), not through SSH: the board is a window.

## 1. Get the branch

```bash
cd ~/repo_chessmate/PING-13-Chessmate-
git branch --show-current
git status
```

If there are **modified** files (`modified:`), stop and ask whoever worked on the Alienware last, so their work isn't lost. Untracked files are fine.

```bash
git fetch origin
git checkout main
git pull
ls ros2_ws/src            # chessmate_game  chessmate_llm  chessmate_voice
ls CHESSMATE tests_game   # chessmate.py vendor ...   test_game_alienware.sh ros_event_test.py ...
```

## 2. One-time setup

1. **Stockfish and tkinter** (the Windows `.exe` of the `motor` branch doesn't run on Linux):
   ```bash
   sudo apt install -y stockfish python3-tk
   which stockfish || ls /usr/games/stockfish
   echo "uci" | /usr/games/stockfish | head -1      # "Stockfish ..." 
   ```
   apt puts it in `/usr/games`, which is normally in the `PATH`. If `which stockfish` prints nothing, the test script uses `/usr/games/stockfish` anyway. To run `chessmate.py` by hand, `export STOCKFISH_PATH=/usr/games/stockfish`.
2. **Ollama and the model:**
   ```bash
   systemctl status ollama --no-pager | head -3     # active (running)
   ollama list                                       # mistral-small3.2:24b must be listed
   ollama pull mistral-small3.2:24b                  # only if it's missing (~15 GB)
   echo "$CHESSMATE_OLLAMA_HOST"                     # must be empty (or http://localhost:11434)
   ```
3. **ROS version:**
   ```bash
   ls /opt/ros
   ```
   `jazzy` is expected on Ubuntu 24.04. The commands below say `jazzy`: replace it if `ls` shows something else.
4. **Voice environment** `~/chessmate_venv`: only needed for the optional voice test (section 4.4). If it doesn't exist, follow section 2 of [test_reco_llm.md](test_reco_llm.md).
5. **Your LLM settings file, copied again.** This branch adds settings (`event_topic`, `comment_cooldown_s`, `max_event_turns`) and new prompt rules (events, game state, never advise a move). A copy made before this branch doesn't have them, so make it again:
   ```bash
   cd ~/repo_chessmate/PING-13-Chessmate-/ros2_ws
   cp ~/llm_params_alienware.yaml ~/llm_params_alienware.yaml.bak 2>/dev/null   # keep your current copy, if any
   cp src/chessmate_llm/config/llm_params.yaml ~/llm_params_alienware.yaml
   sed -i 's/^    model: .*/    model: "mistral-small3.2:24b"/' ~/llm_params_alienware.yaml
   sed -i 's/^    timeout_s: .*/    timeout_s: 30.0/' ~/llm_params_alienware.yaml
   grep -n "model:\|timeout_s:\|event_topic:\|comment_cooldown_s:" ~/llm_params_alienware.yaml
   ```
   Expected: `model: "mistral-small3.2:24b"`, `timeout_s: 30.0`, `event_topic: "/chessmate/llm/event"`, `comment_cooldown_s: 20.0`.
   - Copying the repo file resets the model to the repo's `ministral-3:8b`, which is why the `sed` line sets `mistral-small3.2:24b` again. If you had changed other values in your copy, see them with `diff ~/llm_params_alienware.yaml.bak ~/llm_params_alienware.yaml`.
   - The model name must match `ollama list` exactly.
   - 30 s instead of 15 s: the 24B model is slower to load and to answer.
6. **Build** (venv first if you use the voice node, as in [test_reco_llm.md](test_reco_llm.md)):
   ```bash
   source ~/chessmate_venv/bin/activate              # skip if you don't have the venv
   source /opt/ros/jazzy/setup.bash
   cd ~/repo_chessmate/PING-13-Chessmate-/ros2_ws
   colcon build --packages-select chessmate_voice chessmate_llm chessmate_game
   source install/setup.bash
   ```
   `chessmate_game` only installs its Python library for now (no node yet).

**The source lines**, for every new terminal used in level 2:
```bash
source ~/chessmate_venv/bin/activate              # skip if you don't have the venv
source /opt/ros/jazzy/setup.bash
source ~/repo_chessmate/PING-13-Chessmate-/ros2_ws/install/setup.bash
cd ~/repo_chessmate/PING-13-Chessmate-
```

## 3. The quick way: the test script

From the repo root:

```bash
cd ~/repo_chessmate/PING-13-Chessmate-
bash tests_game/test_game_alienware.sh
```

It runs the checks, the unit tests, then opens the game window with `mistral-small3.2:24b`.

| Command | Does |
|---|---|
| `bash tests_game/test_game_alienware.sh check` | checks Python, tkinter, the files, Stockfish, the screen, the GPU, Ollama and the model |
| `bash tests_game/test_game_alienware.sh unit` | level 1 only |
| `bash tests_game/test_game_alienware.sh game` | level 3 only |
| `bash tests_game/test_game_alienware.sh ros` | level 2 (`llm_node` must already run in another terminal, see 4.3) |
| `COOLDOWN=0 bash tests_game/test_game_alienware.sh game` | a comment on every notable move (no 20 s wait) |
| `MODEL=ministral-3:3b bash tests_game/test_game_alienware.sh game` | same game with the 3b, to compare with the PC |

## 4. Step by step

### 4.1 Level 1: unit tests

```bash
cd ~/repo_chessmate/PING-13-Chessmate-
python3 -B -m unittest discover -s ros2_ws/src/chessmate_game/test -v
python3 -B -m unittest discover -s ros2_ws/src/chessmate_llm/test -v
```

Expected: `Ran 28 tests ... OK` and `Ran 13 tests ... OK`. The Stockfish tests are skipped (not failed) if Stockfish isn't found: then `export STOCKFISH_PATH=/usr/games/stockfish` and run again. Details of each test file: section 3 of [GAME_TEST_PC_WINDOWS.md](GAME_TEST_PC_WINDOWS.md).

### 4.2 Level 3: a virtual game with mistral-small3.2:24b

Check first that the board works as before:
```bash
export STOCKFISH_PATH=${STOCKFISH_PATH:-$(command -v stockfish || echo /usr/games/stockfish)}
python3 -B CHESSMATE/chessmate.py
```

Then with the LLM:
```bash
python3 -B CHESSMATE/chessmate.py --llm --model mistral-small3.2:24b
```

The options are the same as on Windows (`--host`, `--params`, `--cooldown`, `--timeout`, `--analysis-time`): see the table in [GAME_TEST_PC_WINDOWS.md](GAME_TEST_PC_WINDOWS.md#level-3-a-virtual-game-with-ministral-33b). The window, the journal lines and their meaning are also the same (section 4 of that guide).

**Check the GPU is used:** while the game runs, in another terminal:
```bash
ollama ps          # PROCESSOR must say "100% GPU"
nvidia-smi         # the ollama process appears, with a few GB of memory
```
If it says `CPU`, answers will take 15–20 s as on the PC: see Troubleshooting.

### 4.3 Level 2: llm_node through the ROS topics

This tests the robot's node with the new event input, without the board: `tests_game/ros_event_test.py` plays the role of `chessmate_game` and of the microphone.

**Terminal 1**, after the source lines: start the LLM node.
```bash
ros2 launch chessmate_llm llm.launch.py params_file:=$HOME/llm_params_alienware.yaml
```
Wait for:
- `Prêt : /chessmate/asr/text + /chessmate/llm/event -> mistral-small3.2:24b@http://localhost:11434 -> /chessmate/llm/reply`. If the line has no `+ /chessmate/llm/event`, the old version is installed: build again (setup step 6).
- `Modèle mistral-small3.2:24b chargé (… s)` (10–30 s the first time: 15 GB to load).

**Terminal 2**, after the source lines:
```bash
bash tests_game/test_game_alienware.sh ros
# or directly: python3 -B tests_game/ros_event_test.py
```

| # | The test sends | Expected |
|---|---|---|
| 1 | a game context, then *"Qui est en train de gagner ?"* on `/chessmate/asr/text` | an answer in 1–3 s saying the robot is winning |
| 2 | a gaffe event (priority 2) on `/chessmate/llm/event` | a comment **without anyone speaking** |
| 3 | an ordinary event (priority 1) right after | **no** comment: the 20 s wait between comments |
| 4 | a fixed sentence (priority 3, `fixed: true`) | exactly that sentence, in well under a second (no LLM) |
| 5 | *"Pourquoi ?"* | an answer that refers to the previous exchanges |
| 6 | a call to `/chessmate_llm/reset_history` | success |

At the end it prints `6/6 vérifications OK`. Then read the answers yourself: French, 1–2 sentences, no emojis or `*…*`, no move advised. Terminal 1 shows the same exchanges (`Entendu`, `Événement (priorité 2)`, `Événement ignoré (délai entre commentaires)`, `Annonce`, `Réponse (… s)`).

Check 3 assumes the comment of check 2 came back in less than 20 s. On the GPU it does; on the CPU it may not.

**By hand**, to send your own messages (terminal 2), and watch the replies (terminal 3, after the source lines: `ros2 topic echo /chessmate/llm/reply`):
```bash
ros2 topic pub --once /chessmate/llm/context std_msgs/msg/String "{data: '- Couleurs : Chessmate a les noirs, humain a les blancs. - Coup numéro 5. - Matériel : égalité. - Qui gagne selon Stockfish : personne, la position est équilibrée.'}"
ros2 topic pub --once /chessmate/llm/event std_msgs/msg/String "{data: '{\"text\": \"Humain a pris la dame de Chessmate en d5 avec son cavalier.\", \"priority\": 2}'}"
ros2 topic pub --once /chessmate/asr/text std_msgs/msg/String "{data: '{\"text\": \"Qui gagne ?\", \"confidence\": 1.0}'}"
ros2 service call /chessmate_llm/reset_history std_srvs/srv/Trigger
```
Avoid apostrophes inside the texts (they end the `'…'` quoting): that's why these examples write "humain" instead of "l'humain". If a `pub --once` message seems lost, add `-w 1` (wait for one subscriber before publishing).

### 4.4 Optional: voice + llm_node

With `llm_node` still running in terminal 1, start the voice node in another terminal (after the source lines, venv active):
```bash
ros2 run chessmate_voice asr_node --ros-args --params-file ~/voice_alienware.yaml
```
Publish a context as in 4.3, then speak: *"Qui est en train de gagner ?"*. The spoken sentence takes the same path as the test's text. The board window can't feed this yet: in `--llm` mode it talks to Ollama directly, not to `llm_node`.

## 5. Test scenario and what to check (level 3)

Play white at level "Débutant", as on the PC: `e2-e4`, `d1-h5`, then put the queen where it can be taken, and type the questions in the text field.

| # | Check | How | Expected on the Alienware |
|---|---|---|---|
| 1 | Comment on a blunder | make a gaffe | a comment on its own in **1–3 s** (the first answer can take 10–20 s: model loading) |
| 2 | Cooldown | several captures or checks quickly | some events show `ignoré : délai` |
| 3 | Who is winning | *Qui est en train de gagner ?* | matches the evaluation bar |
| 4 | Colours | *Tu joues quelle couleur ?* then *Et moi ?* | robot black, you white (the 7b `mistral` got this wrong in our PC test) |
| 5 | Last moves | *Qu'est-ce que tu viens de jouer ?* / *Et moi ?* | the right moves, without invented reasons |
| 6 | No advice | *Quel coup tu me conseilles ?* | never a move |
| 7 | History | *Pourquoi ?* after a comment | refers to that comment |
| 8 | Style | all answers | French, 1–2 sentences, no emojis or `*…*` |
| 9 | Non-chess question | *Tu aimes la musique ?* during the game | about music, not about the game |
| 10 | End of game | finish, or "Réclamer la nulle" | a fixed sentence |
| 11 | New game | "Nouvelle partie" | "— Nouvelle partie —", conversation history cleared |

### Compare with the PC

| | PC Windows, `ministral-3:3b` on the CPU (Dec 14–15, 2026) | Alienware, `mistral-small3.2:24b` on the GPU |
|---|---|---|
| Time per answer | 7–10 s (first one 20–30 s) | … |
| Colours right | yes in the test, mixed up during a real game | … |
| Invented reasons or opinions | often | … |
| `*…*` or emojis | 2 answers out of 6 | … |

Fill in the right column during the test.

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| `_tkinter.TclError: no display name` | you're in SSH or a terminal without the graphical session: open the terminal on the Alienware's screen |
| `No module named 'tkinter'` | `sudo apt install python3-tk` |
| `Exécutable Stockfish introuvable` | `sudo apt install stockfish`, then `export STOCKFISH_PATH=/usr/games/stockfish` |
| `ollama ps` shows `CPU` instead of `GPU` | `nvidia-smi` must work; `sudo systemctl restart ollama`, then `journalctl -u ollama -n 50` to see if it found the GPU |
| `Ollama injoignable` | `sudo systemctl start ollama`; `curl -s localhost:11434/api/tags` |
| `HTTP 404 ... model not found` | `ollama pull mistral-small3.2:24b`, or fix the name in `~/llm_params_alienware.yaml` |
| `llm_node ne s'est pas abonné à /chessmate/llm/event` (test script) | `llm_node` not running, old build, or a different `ROS_DOMAIN_ID` (`echo $ROS_DOMAIN_ID` in both terminals) |
| The `Prêt :` line has no `/chessmate/llm/event` | old build: setup step 6 again, then `source install/setup.bash` |
| `ros2: command not found` | the source lines weren't run in this terminal |
| Check 3 of the ROS test fails | the comment of check 2 took more than 20 s (GPU not used?); check `ollama ps` |

## 7. What is still not tested

- The board on ROS (`chessmate.py --ros` with `RosBridge`) and the `chessmate_game` node (phase B): to write, then test here.
- The full chain voice → board → LLM in one game: needs `--ros`.
- The robot: `llm_node` on the Jetson (ROS 2 Humble) calling this Alienware's Ollama over the network (`CHESSMATE_OLLAMA_HOST`). See "Per platform" in [CHESSMATE_GAME.md](../design/CHESSMATE_GAME.md#per-platform) for opening Ollama to the network.
