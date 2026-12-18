# Testing the voice + LLM ROS nodes on the Alienware

Guide to test the real robot software chain on the Alienware alone (no robot connected):

```
mic ──> chessmate_voice (asr_node, Whisper) ──/chessmate/asr/text──> chessmate_llm (llm_node) ──> Ollama (localhost)
                                                                            │
                                         /chessmate/llm/reply  <────────────┘   (read with ros2 topic echo)
```

Checked against the code of branch `feature/llm-chat-TESTS`; the quick start below is checked against `main` (Dec 18, 2026).

**Model:** the Alienware now uses **`mistral-small3.2:24b`** (Mistral Small 3.2, 24B, ~15 GB of GPU memory), the same model as the `laptop_chat` game. Older versions of this guide used `ministral-3:8b`; replace the name if you go back to it.

**Already set up once on this Alienware?** (the venv, the two settings files in your home folder, Ollama with `mistral-small3.2:24b`): go straight to the [quick start](#quick-start-the-environment-already-exists). Steps 0 to 7 below are the full first-time setup.

---

## Quick start: the environment already exists

Use this when the Python environment and the settings were created during an earlier test, and you only want to update the code, start the nodes and check that everything works. About 10 minutes. Each check says which full step to go back to if it fails.

> **Name of the environment.** This guide calls it `~/chessmate_venv`. If yours has another name (for example `~/chessmate_env`), use that name in every command below. To see which ones exist: `ls -d ~/*venv* ~/*env* 2>/dev/null`.

### Q1. Update the code

```bash
deactivate 2>/dev/null                       # leave any active (…) environment
cd ~/repo_chessmate/PING-13-Chessmate-
git status                                   # modified files? see below
git fetch origin
git checkout main
git pull
ls ros2_ws/src                               # chessmate_game  chessmate_llm  chessmate_voice
```
If `git status` shows modified files:
- **Only `ros2_ws/src/chessmate_llm/config/llm_params.yaml`**, because you changed the model **in the repo file**: put that change aside with `git stash` before `git checkout main` (`git stash pop` brings it back if you ever need it). The nodes use your copy in your home folder, where Q4 sets the model.
- **Other files:** stop and ask who worked on the Alienware last, so their work isn't lost.

### Q2. Check the environment (30 s)

```bash
source ~/chessmate_venv/bin/activate
source /opt/ros/$(ls /opt/ros | head -1)/setup.bash
python3 -c "import rclpy, faster_whisper, sounddevice, webrtcvad; print('OK')"
```
It must print `OK`.
- **`No module named 'rclpy'`:** the environment no longer sees ROS. `laptop_chat/setup_alienware.sh` uses the same default folder (`~/chessmate_venv`) and, when it reinstalls, recreates it **without** `--system-site-packages`. Turn that option back on without reinstalling anything:
  ```bash
  sed -i 's/^include-system-site-packages = false/include-system-site-packages = true/' ~/chessmate_venv/pyvenv.cfg
  ```
  Then run the check again. If it still fails, recreate the environment (step 2).
- **`No module named 'faster_whisper'`** (or `sounddevice`, `webrtcvad`): `pip install "numpy<2" faster-whisper sounddevice webrtcvad-wheels` in the active environment.

### Q3. Rebuild the packages (always, after a `git pull`)

The code of the nodes changed since the first test (`llm_node` now uses `chat_session.py` and listens to `/chessmate/llm/event`), so the old build is out of date. In the same terminal (environment active):
```bash
cd ~/repo_chessmate/PING-13-Chessmate-/ros2_ws
rm -rf build/chessmate_llm install/chessmate_llm   # forces a clean rebuild of the LLM package
colcon build --packages-select chessmate_voice chessmate_llm chessmate_game
source install/setup.bash
ros2 pkg executables chessmate_llm                 # -> llm_node, ollama_cli
ros2 pkg executables chessmate_voice               # -> asr_node
```
It must end with `Summary: 3 packages finished`. If not, read the first error (step 3.1).

### Q4. Refresh the LLM settings copy

`~/llm_params_alienware.yaml` was copied from an older `llm_params.yaml`: it lacks the new prompt rules and settings. It also holds **your model change**, and copying the repo file again would reset the model to the repo's `ministral-3:8b`. So: keep a backup, copy the new file, then set `mistral-small3.2:24b` again:
```bash
cp ~/llm_params_alienware.yaml ~/llm_params_alienware.yaml.bak          # your current copy, just in case
cp src/chessmate_llm/config/llm_params.yaml ~/llm_params_alienware.yaml
sed -i 's/^    model: .*/    model: "mistral-small3.2:24b"/' ~/llm_params_alienware.yaml
sed -i 's/^    timeout_s: .*/    timeout_s: 30.0/' ~/llm_params_alienware.yaml
grep -n "model:\|timeout_s:\|ollama_host:" ~/llm_params_alienware.yaml
```
Expected: `model: "mistral-small3.2:24b"`, `timeout_s: 30.0`, `ollama_host: ""`.
- **The exact model name** must be the one `ollama list` shows (Q5). If it differs, for example `mistral-small3.2:latest`, put that name in the `sed` line instead.
- **If you had changed other values** in your copy (temperature, prompt…), see them with `diff ~/llm_params_alienware.yaml.bak ~/llm_params_alienware.yaml` and apply them again.
- **Why 30 s instead of 15 s:** a 24B model takes longer to load and to answer. 15 s can time out on the first question.
The voice settings (`~/voice_alienware.yaml`) don't need to change. Check they're there: `grep -n "model:\|device:" ~/voice_alienware.yaml` (if the file is missing: step 3.4).

### Q5. Check Ollama

```bash
ollama list | grep mistral-small            # must print a line with mistral-small3.2:24b
echo "[$CHESSMATE_OLLAMA_HOST]"              # must print [] (empty), otherwise: unset CHESSMATE_OLLAMA_HOST
```
If `ollama list` fails: `sudo systemctl start ollama` (step 3.2). If the model is missing: `ollama pull mistral-small3.2:24b` (~15 GB).

**GPU memory:** `mistral-small3.2:24b` uses ~15 GB of the 24 GB. With Whisper on the GPU (option B of step 3.4, `large-v3-turbo`, ~2 GB) it still fits. Don't run the `laptop_chat` game or `python -m chessmate_chat` at the same time with another model, or one of them is pushed to the CPU and becomes very slow. While the nodes run, `ollama ps` must show `100% GPU`.

### Q6. Start the nodes

Open 4 terminals (`Ctrl+Shift+T` adds a tab). In **each** one, first run the source lines:
```bash
source /opt/ros/$(ls /opt/ros | head -1)/setup.bash
source ~/repo_chessmate/PING-13-Chessmate-/ros2_ws/install/setup.bash
```
In **terminal 3 only**, run `source ~/chessmate_venv/bin/activate` **before** those two lines.

| Terminal | Command | Expected |
|---|---|---|
| 1. LLM node | `ros2 launch chessmate_llm llm.launch.py params_file:=$HOME/llm_params_alienware.yaml` | `Prêt : /chessmate/asr/text + /chessmate/llm/event -> mistral-small3.2:24b@http://localhost:11434 -> /chessmate/llm/reply`, then `Modèle mistral-small3.2:24b chargé (… s)` (10–30 s the first time) |
| 2. Answers | `ros2 topic echo /chessmate/llm/reply` | waits |
| 3. Voice node | `ros2 run chessmate_voice asr_node --ros-args --params-file ~/voice_alienware.yaml` (option B: the `export LD_LIBRARY_PATH=…` line of step 3.4 first) | `Whisper '…' loaded in … s`, then `Listening (fr)...` |
| 4. Checks | the commands of Q7 | |

### Q7. Check that everything works

Run these in **terminal 4**, in order. Each one tests one more link of the chain:

1. **Both nodes are running:**
   ```bash
   ros2 node list                                   # /chessmate_asr and /chessmate_llm
   ros2 topic info /chessmate/asr/text -v           # Publisher count: 1 (chessmate_asr), Subscription count: 1 (chessmate_llm)
   ```
2. **The LLM answers a typed sentence** (no microphone involved):
   ```bash
   ros2 topic pub --once /chessmate/asr/text std_msgs/msg/String "{data: 'Bonjour Chessmate, tu vas bien ?'}"
   ```
   Terminal 1: `Entendu : "Bonjour Chessmate, tu vas bien ?"`, then `Réponse (… s) : "…"`. Terminal 2: the same answer.
3. **The voice reaches the LLM:** close any other program that uses the microphone (`voice_chat.py`, `python -m chessmate_chat`), then say *"C'est quoi le roque ?"* and stay silent for 1 s. Expected, in order:
   - terminal 3: `[… s] C'est quoi le roque ?  (conf 0.…)`;
   - terminal 1: `Entendu : "C'est quoi le roque ?"`, then the answer;
   - terminal 2: the answer.
4. **Reset works:**
   ```bash
   ros2 service call /chessmate_llm/reset_history std_srvs/srv/Trigger    # success: True
   ```
5. *(Optional)* **The game events** (the new `/chessmate/llm/event` input): run the automatic test with the LLM node still running in terminal 1:
   ```bash
   cd ~/repo_chessmate/PING-13-Chessmate-
   python3 -B tests_game/ros_event_test.py
   ```
   Stay silent while it runs: the voice node is still listening and would add your words to the test. It must end with `6/6 vérifications OK`. Details: [GAME_TEST_ALIENWARE.md](GAME_TEST_ALIENWARE.md), level 2.

**If 1 to 4 pass, the whole chain works** (microphone → Whisper → `asr_node` → `llm_node` → Ollama → reply). Then note your results as in step 7, and stop everything with `Ctrl+C` in each terminal. If one check fails, find the symptom in [Troubleshooting](#troubleshooting).

---

## 0. Corrections compared with the first guide

The first guide (PDF "Chessmate voice test with ROS nodes") is right about the overall plan, the LLM node, the topics and the order of the tests. Its author couldn't read `chessmate_voice`, and that's where it goes wrong:

| # | First guide said | Problem in our code | Corrected here |
|---|---|---|---|
| 1 | "`deactivate` the venv, ROS must use the system Python"; if `faster_whisper` is missing, `pip install --user` | `chessmate_voice` is **designed to run from a venv**: its `setup.cfg` sets the node's shebang to `/usr/bin/env python3` so that it runs with the venv that is active (README: *"Activate ~/chessmate_venv BEFORE colcon build"*). The system Python doesn't have `faster_whisper`, `sounddevice` or `webrtcvad`, and `pip install --user` on the system Python is refused on Ubuntu 24.04. | Step 2: a venv **created with `--system-site-packages`** (so it sees ROS's `rclpy`), activated before building and before starting the voice node. |
| 2 | Start the voice node with its launch file | `voice.launch.py` always loads `config/voice.yaml`, which is made for the **robot**: `model_dir: /home/booster/chessmate/models` doesn't exist on the Alienware, so the node fails to load Whisper. The launch file has no argument to give another settings file. | Step 4: start it with `ros2 run ... --ros-args --params-file ~/voice_alienware.yaml` and our own copy of the settings. |
| 3 | `ModuleNotFoundError: 'faster_whisper'` and the missing package list were unknown | The node needs `faster-whisper`, `sounddevice`, `webrtcvad-wheels`, `numpy<2` (from `package.xml` / README). `voice_chat.py` doesn't use `webrtcvad`, so `~/voice_env` probably doesn't have it. | Step 2 installs exactly these packages. |
| 4 | Implied that the voice node works like `voice_chat.py` | Different behavior: the node listens **all the time** (no Enter key), cuts a sentence after **0.6 s of silence**, uses Whisper **`small` on the CPU** by default (yesterday: `large-v3-turbo` on the GPU) and has no chess vocabulary hint. | Step 3 explains the difference and lets you choose CPU or GPU, and adds the same vocabulary hint as `voice_chat.py`. |

Smaller points:
- The LLM timeout in `llm_params.yaml` is **60 s** (not 90 s).
- The `sed` commands in the PDF were split over two lines by the page width; each one must be on one line (as below).
- Everything else was verified as right:
  - the branch has both packages;
  - the `chessmate_llm` executables are `llm_node` and `ollama_cli`;
  - `llm.launch.py` takes `params_file:=`;
  - an empty `ollama_host` falls back to `http://localhost:11434`;
  - the LLM node reads the voice JSON `{"text": ..., "confidence": ...}` and also accepts plain text from `ros2 topic pub`;
  - the service `/chessmate_llm/reset_history` exists;
  - `tests_llm/phrases_test.txt` exists.

---

## 1. Put the Alienware on the right branch

1. Open a terminal (`Ctrl+Alt+T`). If the prompt starts with `(voice_env)` or another `(…)`, type `deactivate` for now.
2. Go to the repo and look at its state:
   ```bash
   cd ~/repo_chessmate/PING-13-Chessmate-
   git branch --show-current
   git status
   ```
   - An **untracked** file such as `tests_llm/voice_chat.py` is fine: the checkout keeps it.
   - If there are **modified** files (`modified:`) and you're not on `main`: stop and ask whoever worked on the Alienware last, to avoid losing their work.
3. Switch to the branch:
   ```bash
   git fetch origin
   git checkout main
   git pull
   ls ros2_ws/src
   ```
   You must see `chessmate_llm` and `chessmate_voice`.
4. Find your ROS version:
   ```bash
   ls /opt/ros
   ```
   `humble` (Ubuntu 22.04) or `jazzy` (Ubuntu 24.04). The commands below say `humble`: replace it if needed.

---

## 2. Create the Python environment for the voice node (once)

ROS's own Python packages (`rclpy`…) are in the system Python; Whisper and the mic packages go in a venv that can **also see the system packages**.

1. System packages (probably already installed since `voice_chat.py` works):
   ```bash
   sudo apt install -y libportaudio2 python3-venv python3-colcon-common-extensions
   ```
2. Create and fill the venv (the name `~/chessmate_venv` is the one used in the `chessmate_voice` README):
   ```bash
   python3 -m venv --system-site-packages ~/chessmate_venv
   source ~/chessmate_venv/bin/activate
   pip install "numpy<2" faster-whisper sounddevice webrtcvad-wheels
   ```
3. Check that this venv sees both ROS and Whisper:
   ```bash
   source /opt/ros/humble/setup.bash
   python3 -c "import rclpy, faster_whisper, sounddevice, webrtcvad; print('OK')"
   ```
   It must print `OK`. `No module named 'rclpy'` means the venv was created without `--system-site-packages`: delete it (`rm -rf ~/chessmate_venv`) and redo point 2.
4. *(Optional, only for Whisper on the GPU, see step 3)*:
   ```bash
   pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
   ```

> Why not reuse `~/voice_env`? It works for `voice_chat.py`, but it was probably not created with `--system-site-packages` (so no `rclpy`) and it lacks `webrtcvad`. A separate venv avoids breaking `voice_chat.py`, which stays useful as a quick hardware check.

---

## 3. Build the two packages and prepare the settings

### 3.1 Build

In the same terminal (**venv active**):
```bash
source ~/chessmate_venv/bin/activate          # if not already active
source /opt/ros/humble/setup.bash
cd ~/repo_chessmate/PING-13-Chessmate-/ros2_ws
colcon build --packages-select chessmate_voice chessmate_llm
source install/setup.bash
```
It must end with `Summary: 2 packages finished`. Check:
```bash
ros2 pkg executables chessmate_llm      # -> chessmate_llm llm_node / chessmate_llm ollama_cli
ros2 pkg executables chessmate_voice    # -> chessmate_voice asr_node
```

### 3.2 Ollama

```bash
ollama list
curl http://localhost:11434/api/tags
```
`mistral-small3.2:24b` must appear in both. If not: `sudo systemctl start ollama` and/or `ollama pull mistral-small3.2:24b`.

### 3.3 LLM settings (your copy, the repo file is not touched)

```bash
cp src/chessmate_llm/config/llm_params.yaml ~/llm_params_alienware.yaml
sed -i 's/^    model: .*/    model: "mistral-small3.2:24b"/' ~/llm_params_alienware.yaml
sed -i 's/^    timeout_s: .*/    timeout_s: 30.0/' ~/llm_params_alienware.yaml
grep -n "model:\|timeout_s:\|ollama_host:" ~/llm_params_alienware.yaml
```
Expected: `model: "mistral-small3.2:24b"`, `timeout_s: 30.0`, `ollama_host: ""`. An empty `ollama_host` means `$CHESSMATE_OLLAMA_HOST` if set, otherwise `http://localhost:11434`. That's right here, as long as you haven't exported `CHESSMATE_OLLAMA_HOST` to another address (`echo $CHESSMATE_OLLAMA_HOST` must print an empty line).

### 3.4 Voice settings (your copy, replaces the robot's `voice.yaml`)

The robot's `voice.yaml` points to `/home/booster/chessmate/models`, which doesn't exist here. Create your own file. Choose **A** (simplest, always works) or **B** (same Whisper as yesterday, needs the GPU libraries of step 2.4).

**A. Whisper `small` on the CPU** (what the robot will use):
```bash
cat > ~/voice_alienware.yaml <<'EOF'
chessmate_asr:
  ros__parameters:
    model: small
    device: cpu
    compute_type: int8
    model_dir: ""                 # "" = Hugging Face cache (~/.cache/huggingface), downloaded on 1st start
    language: fr
    initial_prompt: "Une partie d'échecs avec Chessmate : roque, cavalier, fou, tour, dame, roi, pion, échec et mat, pat, en passant, promotion."
    beam_size: 5
    input_device: ""              # "" = default mic of Ubuntu
    vad_aggressiveness: 2         # 3 if the room is noisy
    end_silence_ms: 600           # 800 if the end of your sentences is cut
    min_utterance_ms: 400
    max_no_speech_prob: 0.6
    post_tts_holdoff_s: 0.4
EOF
```

**B. Whisper `large-v3-turbo` on the GPU** (like `voice_chat.py`): same file, but replace the first three parameters:
```bash
sed -i 's/^    model: .*/    model: large-v3-turbo/; s/^    device: .*/    device: cuda/; s/^    compute_type: .*/    compute_type: float16/' ~/voice_alienware.yaml
grep -n "model:\|device:\|compute_type:" ~/voice_alienware.yaml
```
Unlike `voice_chat.py`, the ROS node doesn't load the GPU libraries by itself. In the terminal that starts it (step 5), first run:
```bash
export LD_LIBRARY_PATH=$(python3 -c 'import os, nvidia.cublas.lib, nvidia.cudnn.lib; print(os.path.dirname(nvidia.cublas.lib.__file__) + ":" + os.path.dirname(nvidia.cudnn.lib.__file__))'):$LD_LIBRARY_PATH
```
If the node then says it can't load `libcublas` / `libcudnn`, go back to option A.

> The `initial_prompt` line gives Whisper the same chess vocabulary as `voice_chat.py`, so the two tests are comparable. The robot's `voice.yaml` has it empty.

---

## 4. The source lines of each terminal

Every new terminal starts without ROS. Below, **"the source lines"** means:
```bash
source /opt/ros/humble/setup.bash
source ~/repo_chessmate/PING-13-Chessmate-/ros2_ws/install/setup.bash
```
and for the **voice node terminal only**, before those two:
```bash
source ~/chessmate_venv/bin/activate
```

---

## 5. Test the LLM node alone with a typed sentence

**Terminal 1: LLM node** (source lines, then):
```bash
ros2 launch chessmate_llm llm.launch.py params_file:=$HOME/llm_params_alienware.yaml
```
Expected log:
- `Prêt : /chessmate/asr/text + /chessmate/llm/event -> mistral-small3.2:24b@http://localhost:11434 -> /chessmate/llm/reply` (older versions don't show the `+ /chessmate/llm/event` part)
- 10–30 s later (loading 15 GB): `Modèle mistral-small3.2:24b chargé (… s)`

Leave it open.

**Terminal 2: answers** (`Ctrl+Shift+T`, source lines, then):
```bash
ros2 topic echo /chessmate/llm/reply
```

**Terminal 3: fake voice** (source lines, then, on one line):
```bash
ros2 topic pub --once /chessmate/asr/text std_msgs/msg/String "{data: 'Bonjour Chessmate, on fait une partie ?'}"
```
Test the voice node's JSON format too:
```bash
ros2 topic pub --once /chessmate/asr/text std_msgs/msg/String '{data: "{\"text\": \"C est quoi le roque ?\", \"confidence\": 0.9}"}'
```
Expected:
- in **terminal 1**: `Entendu : "Bonjour Chessmate, on fait une partie ?"`, then `Réponse (… s) : "…"`. For the second message it must show `Entendu : "C est quoi le roque ?"`, the text only, without the JSON.
- in **terminal 2**: `data: …` with the answer.

**Don't go on until this works**: it proves the LLM side.

---

## 6. Start the voice node and speak

**Terminal 3: voice node.** Stop what's running there (`Ctrl+C`), then:
```bash
source ~/chessmate_venv/bin/activate
source /opt/ros/humble/setup.bash
source ~/repo_chessmate/PING-13-Chessmate-/ros2_ws/install/setup.bash
# option B only: the export LD_LIBRARY_PATH=... line from step 3.4
ros2 run chessmate_voice asr_node --ros-args --params-file ~/voice_alienware.yaml
```
- The first start downloads the Whisper model: `small` is about 0.5 GB, `large-v3-turbo` about 1.6 GB. That needs internet and can take a few minutes.
- Expected log: `Whisper 'small' loaded in … s`, then `Listening (fr)...`.

Before speaking, close `voice_chat.py` if it's still open: it would hold the mic.

**Terminal 4: checks** (source lines, then):
```bash
ros2 node list
ros2 topic info /chessmate/asr/text -v
```
- `ros2 node list` must show `/chessmate_asr` and `/chessmate_llm`.
- `ros2 topic info` must show:
  - `Type: std_msgs/msg/String`;
  - `Publisher count: 1` (node `chessmate_asr`);
  - `Subscription count: 1` (node `chessmate_llm`). It can be 2 while `ros2 topic echo` is listening too.

Then watch what the voice node publishes:
```bash
ros2 topic echo /chessmate/asr/text
```

**Speak French** at a normal distance from the mic, e.g. *"C'est quoi le roque ?"*, then **stay silent**. There's no key to press: the sentence is sent after 0.6 s of silence. Follow it along the chain:
1. **Terminal 3** (voice): `[… s] C'est quoi le roque ?  (conf 0.87)`, with the Whisper time and confidence.
2. **Terminal 4**: `data: '{"text": "C''est quoi le roque ?", "confidence": 0.87, "audio_s": …, "asr_s": …, "latency_s": …, "final": true}'`. This JSON is the expected format.
3. **Terminal 1** (LLM): `Entendu : "C'est quoi le roque ?"`, then `Réponse (… s) : "…"`.
4. **Terminal 2**: the answer. This is the end-to-end result.

Good to know:
- Speak in **one go, under 8 s**. Longer speech is cut into two messages and the LLM answers each part separately. The voice node marks the first part `"final": false`, but this version of `chessmate_llm` doesn't merge the parts.
- The node listens all the time: background talk or noise can trigger a transcription. Whisper's usual invented phrases ("Sous-titres réalisés par…") are filtered out.

---

## 7. What to note, and how to stop

- For 5 to 10 sentences from `tests_llm/phrases_test.txt`, note:
  - what you said;
  - what Whisper understood (terminal 3, with `asr_s`);
  - the answer and its time (terminal 1);
  - the total time from the end of your sentence to the answer, which is roughly `latency_s` (terminal 4) plus the reply time (terminal 1).

  Compare with yesterday's `voice_chat.py` results.
- New conversation without restarting (any sourced terminal):
  ```bash
  ros2 service call /chessmate_llm/reset_history std_srvs/srv/Trigger
  ```
- Pause the listening without stopping the voice node, for example while you write notes (`false` = deaf, `true` = listening again):
  ```bash
  ros2 topic pub --once /chessmate/asr/enable std_msgs/msg/Bool "{data: false}"
  ```
- Stop: `Ctrl+C` in each terminal. Nothing in the repo is changed: `build/`, `install/` and `log/` are git-ignored. The two settings copies and the venv are in your home folder.

---

## Troubleshooting

Find the **first** terminal where something goes wrong, then:

| Symptom | Likely cause | Fix |
|---|---|---|
| `Package 'chessmate_llm' not found` | Source lines not run in this terminal, or build failed | Source lines; redo step 3.1 and read the first error |
| `ModuleNotFoundError: No module named 'faster_whisper'` (or `sounddevice`, `webrtcvad`) when the voice node starts | venv not active in this terminal | `source ~/chessmate_venv/bin/activate`, then the source lines, then start again |
| `No module named 'rclpy'` with the venv active | venv created without `--system-site-packages`, or recreated by `laptop_chat/setup_alienware.sh` | Turn the option back on in `pyvenv.cfg` (quick start Q2), or recreate it (step 2.2) |
| `OSError: PortAudio library not found` | Missing system library | `sudo apt install libportaudio2` |
| `PermissionError: '/home/booster'` or Whisper model not found | Node started with the robot's `voice.yaml` (via `voice.launch.py`) | Start with `ros2 run … --params-file ~/voice_alienware.yaml` (step 6) |
| `libcublas…` / `libcudnn…` / `CUDA` error at voice start | Option B without the GPU libraries | `export LD_LIBRARY_PATH=…` from step 3.4, or use option A |
| `Error querying device` / `Invalid sample rate` | Default mic can't record at 16 kHz | Set `input_device: "pulse"` in `~/voice_alienware.yaml` and restart the voice node |
| Voice node runs but nothing appears in terminal 4 when you speak | Wrong or muted mic | Ubuntu Settings > Sound > Input: choose the mic and check the level moves; close `voice_chat.py` |
| End of sentences cut, or one sentence becomes two | Pause too short | `end_silence_ms: 800` in `~/voice_alienware.yaml` |
| Noise triggers transcriptions | VAD too sensitive | `vad_aggressiveness: 3` |
| Transcription in terminal 4 but nothing in terminal 1 | Topic mismatch | `ros2 topic info /chessmate/asr/text -v`; both nodes use `/chessmate/asr/text` by default |
| Terminal 1 shows `Entendu` but no reply on terminal 2 | `ros2 topic echo` started before sourcing, or different `ROS_DOMAIN_ID` | Source lines; `echo $ROS_DOMAIN_ID` must be the same everywhere |
| Terminal 1: `Ollama injoignable … Connection refused` | Ollama service stopped, or `CHESSMATE_OLLAMA_HOST` points elsewhere | `systemctl status ollama`, `sudo systemctl start ollama`; `unset CHESSMATE_OLLAMA_HOST` |
| Terminal 1: `HTTP 404 … model not found` | Model name doesn't match | `ollama list`, copy the exact name into `~/llm_params_alienware.yaml` |
| Terminal 1: `timed out` then the error sentence | Model still loading, or running on CPU | Try again; `ollama ps` must show `100% GPU` |
| Text received but ignored | Fewer than 2 characters, or `confidence` below `min_confidence` | Speak a full sentence; `min_confidence: 0.0` in your YAML |
| Answers in English or too long | Model doesn't follow the prompt | Note it for the scoring; tune `system_prompt` later |

---

## Next: the real Phase 2

Once this chain works on the Alienware, Phase 2 moves the two nodes to the robot. The only LLM change is the Ollama address: `export CHESSMATE_OLLAMA_HOST=http://<Alienware IP>:11434` (or `ollama_host:` in the YAML). It also needs Ollama exposed on the network:
- set `OLLAMA_HOST=0.0.0.0` in the Ollama service with `sudo systemctl edit ollama`;
- open port 11434 in the firewall.

Sections 1 and 2 of `chessmate_llm/README_FR.md` describe this for Windows, which doesn't apply to the Alienware's Ubuntu. On the robot, the voice node uses its own `voice.yaml` (`/home/booster/chessmate/models`) and `voice.launch.py` as they are.
