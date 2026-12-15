# Tutorial: speak to the robot, read Chessmate's answer on the Alienware

At the end of this tutorial you speak French near the robot, and Chessmate's answer appears in a terminal on the Alienware. Whisper (speech → text) and Mistral Small 24B (the answer) both run on the laptop. The robot only sends its microphone sound.

```
ROBOT: booster computer (192.168.10.102)          ALIENWARE (Ubuntu 24.04, RTX 5090 24 GB)
microphone ──► mic_streamer.py ── network :5005 ──► run_chat.sh: Whisper → Mistral → terminal
```

Work through the parts in order. **Each step ends with a ✅ check: don't go on until it passes.**

| Part | Where | Time (rough) |
|---|---|---|
| 0. Before you start | — | 5 min |
| 1. Prepare the Alienware | Alienware | 30–60 min (downloads ~20 GB) |
| 2. Test without the robot | Alienware | 10 min |
| 3. Connect the robot and the Alienware | Both | 15–30 min |
| 4. Stream the robot's microphone | Robot | 10 min |
| 5. Full test: speak to the robot | Both | 10 min |
| 6. Every day after that | Both | 2 min |

---

## Part 0. Before you start

You need:
- the **Alienware** with **Ubuntu 24.04**, plugged into power, with internet access for the downloads;
- the **robot** switched on, battery charged, emergency stop released;
- an SSH access to the robot's **booster computer** (`192.168.10.102`), which is the computer with the microphone. Its user is `booster`.

> **Where is the code?** It's on the branch `feature/llm-mistral-small-laptop`. If that branch isn't on GitHub yet, ask whoever has it to push it, or copy the `laptop_chat/` folder onto the Alienware with a USB stick.

---

## Part 1. Prepare the Alienware

### Step 1.1 — NVIDIA driver

Open a terminal (Ctrl+Alt+T):
```bash
nvidia-smi
```
✅ You see a table with **"NVIDIA GeForce RTX 5090 Laptop GPU"** and about **24 GB** (`24…MiB`).

❌ `command not found` or an error: install the driver, reboot, and try again:
```bash
sudo ubuntu-drivers install
sudo reboot
```

### Step 1.2 — Get the code

```bash
sudo apt install -y git
cd ~
git clone https://github.com/schbrs/PING-13-Chessmate-.git
cd PING-13-Chessmate-
git switch feature/llm-mistral-small-laptop
cd laptop_chat
```
✅ `ls` shows `README.md  TUTORIAL.md  chat_config.toml  chessmate_chat  robot  run_chat.sh  setup_alienware.sh ...`

### Step 1.3 — Run the setup script

```bash
chmod +x setup_alienware.sh run_chat.sh
./setup_alienware.sh
```
It asks for your password (for `apt`), then installs everything. It takes a while: the LLM is about 15 GB and Whisper about 3 GB.

0. lists what is **already installed**. Those steps are skipped, so you can rerun the script safely, for example after an error. To reinstall the Python environment, delete `~/chessmate_venv` first.
1. checks the GPU;
2. installs `python3-venv` and the audio library;
3. creates the Python environment `~/chessmate_venv` with Whisper;
4. installs **Ollama** and downloads **`mistral-small3.2:24b`**;
5. downloads Whisper **`large-v3`**.

✅ It ends with `Terminé.` followed by the commands to start the chat and the chess game (the script's messages are in French).

❌ `pull model manifest: file does not exist` at step 4: the model name has changed. Look for "mistral-small" on [ollama.com/library](https://ollama.com/library), then run `./setup_alienware.sh <the-right-name>`, and put the same name in `chat_config.toml` (`[llm] model = "..."`).

### Step 1.4 — Check the LLM runs on the GPU

```bash
ollama run mistral-small3.2:24b "Explique-moi le roque en une phrase."
ollama ps
```
✅ You get a French sentence, and `ollama ps` shows **`100% GPU`** in the PROCESSOR column.

❌ Shows `CPU` or a CPU/GPU split: the model doesn't fit in the graphics memory. Close other GPU programs, make sure the laptop is plugged in, and try again.

---

## Part 2. Test without the robot

### Step 2.1 — The LLM alone (typing)

```bash
cd ~/PING-13-Chessmate-/laptop_chat
./run_chat.sh --source text
```
Type `C'est quoi le roque ?` and press Enter.

✅ You see:
```
[info] LLM : mistral-small3.2:24b via http://localhost:11434
[info] Modèle chargé sur le GPU (… s)
...
Vous : C'est quoi le roque ?
Chessmate : <one short sentence in French>
       LLM : 1er mot … s, réponse complète … s
```
Try a follow-up question (`Pourquoi ?`): Chessmate should remember the previous answer. `/reset` clears its memory, and `/quit` exits.

### Step 2.2 — Speak to the Alienware's own microphone

```bash
./run_chat.sh
```
Wait for `Whisper 'large-v3' ready on cuda/float16`, then `Je t'écoute`. Say a sentence, then pause.

✅ Your sentence appears after `Vous :`, then Chessmate's answer. The grey line under your sentence shows the Whisper time, which should be well under a second on the GPU.

❌ Nothing happens when you speak:
```bash
./run_chat.sh --list-devices          # find your microphone's number
./run_chat.sh --input-device 4        # use that number
```
❌ `Whisper could not start on cuda … Falling back to the CPU`: the program keeps working, only slower. Try updating Whisper's GPU engine, then retest:
```bash
source ~/chessmate_venv/bin/activate
pip install -U faster-whisper ctranslate2
```

Press **Ctrl+C** to quit.

---

## Part 3. Connect the robot and the Alienware

The robot's **booster computer (.102)** must be able to reach the Alienware on **port 5005**. Pick **one** option.

### Step 3.1 — Does the booster computer have Wi-Fi?

On the booster computer (`ssh booster@<robot-IP>`):
```bash
nmcli dev status
```
- A line of type **`wifi`** → you can use **Option A (Alienware hotspot)**.
- No `wifi` line → use **Option B (cable)**.

Write down the network the robot uses now, so you can go back to it later:
```bash
nmcli -t -f NAME,DEVICE con show --active
```

### Option A — The Alienware creates a Wi-Fi network

On the **Alienware**:
```bash
nmcli dev status                      # note the Wi-Fi interface name, e.g. wlp0s20f3
sudo nmcli dev wifi hotspot ifname <wifi-interface> con-name Chessmate ssid Chessmate band bg password "<choose a password>"
ip -4 addr show <wifi-interface>      # the laptop's address: 10.42.0.1
```
- While its Wi-Fi is the hotspot, the Alienware can't use another Wi-Fi network for internet. Use an Ethernet cable if it needs internet at the same time.
- `band bg` means 2.4 GHz. Almost every device sees it.

On the **booster computer**:

> ⚠️ If your SSH session to the robot goes over its current Wi-Fi, it will be cut when you switch networks. Do this from the robot's screen or a cable, or be ready to reconnect at the robot's new address.

```bash
nmcli dev wifi list                   # "Chessmate" should appear
sudo nmcli dev wifi connect "Chessmate" password "<the password>"
ping -c 5 10.42.0.1
```
✅ The ping gets 5 replies with 0% packet loss. **The laptop address to use is `10.42.0.1`.**

### Option B — Cable into the robot's internal network

1. Plug an Ethernet cable from the Alienware into a free port of the robot's internal network, if there is one.
2. On the **Alienware**, check `192.168.10.200` is free, then use it:
```bash
ping -c 2 192.168.10.200              # must NOT answer (address free)
nmcli dev status                      # note the Ethernet interface name, e.g. enp5s0
sudo nmcli con add type ethernet ifname <eth-interface> con-name robot-lan ipv4.method manual ipv4.addresses 192.168.10.200/24
sudo nmcli con up robot-lan
ping -c 5 192.168.10.102
```
✅ The ping gets 5 replies. **The laptop address to use is `192.168.10.200`.**

### Step 3.2 — Firewall on the Alienware

```bash
sudo ufw status
```
- `inactive` → nothing to do.
- `active` → open port 5005 to the robot's network only:
```bash
sudo ufw allow from 10.42.0.0/24 to any port 5005 proto tcp        # Option A
sudo ufw allow from 192.168.10.0/24 to any port 5005 proto tcp     # Option B
```

---

## Part 4. Stream the robot's microphone

### Step 4.1 — Copy the streamer to the robot

From the **Alienware**:
```bash
scp ~/PING-13-Chessmate-/laptop_chat/robot/mic_streamer.py booster@<robot-IP>:~/
```

### Step 4.2 — Prepare the booster computer

On the **booster computer**:
```bash
which parec                                  # must print a path
bash /opt/booster/RTCCli/bin/load_device.sh  # selects the robot's microphone array
pactl list short sources                     # a "NationalChip" (or "iflytek") source should be listed
```
❌ `which parec` prints nothing: `sudo apt install -y pulseaudio-utils`.

**Do not start Hi Chat** (controller LT+RT+X) during the test, otherwise Booster's assistant will also answer.

### Step 4.3 — Quick microphone check (optional, 10 s)

```bash
parec --format=s16le --rate=16000 --channels=1 --file-format=wav /tmp/mic.wav   # speak, then Ctrl+C
paplay /tmp/mic.wav
```
✅ You hear your voice on the robot's speaker.

---

## Part 5. Full test: speak to the robot

### Step 5.1 — Start the Alienware side first

```bash
cd ~/PING-13-Chessmate-/laptop_chat
./run_chat.sh --source robot
```
✅ It ends with `Waiting for the robot's mic_streamer on 0.0.0.0:5005 ...`

### Step 5.2 — Start the robot side

On the **booster computer** (use the address from Part 3: `10.42.0.1` or `192.168.10.200`):
```bash
python3 ~/mic_streamer.py --host 10.42.0.1
```
✅ The robot prints `Connected to 10.42.0.1:5005, streaming the microphone`, and the Alienware prints `Robot connected from …` then `Je t'écoute`.

❌ `Connection problem … Retrying in 2 s`: check that the Alienware program is running (Step 5.1), the IP from Part 3, `ping`, and the firewall (Step 3.2).

### Step 5.3 — Talk

Stand about 1 m in front of the robot. Say `Bonjour Chessmate, on fait une partie ?`, then pause.

✅ The Alienware shows:
```
Vous : Bonjour Chessmate, on fait une partie ?
       parole 2.1 s, Whisper 0.3 s, confiance 0.88
Chessmate : <answer in French>
       LLM : 1er mot … s, réponse complète … s | fin de ta phrase -> 1er mot : … s
```
🎉 That's the goal: you speak to the robot, and its answer is shown in the Alienware's terminal.

### Step 5.4 — Note the results

Say the 10 sentences below and fill in the table. It goes into the test report (CV06/CV08). The times are on the grey lines.

| # | Sentence said | Understood correctly? | "fin de ta phrase → 1er mot" (s) | Answer OK (French, short, relevant)? |
|---|---|---|---|---|
| 1 | Bonjour Chessmate, on fait une partie ? | | | |
| 2 | C'est quoi le roque ? | | | |
| 3 | Pourquoi ? | | | |
| 4 | Comment se déplace le cavalier ? | | | |
| 5 | Qu'est-ce qu'un pat ? | | | |
| 6 | Tu crois que j'ai bien joué ? | | | |
| 7 | Quelle est la capitale de l'Australie ? | | | |
| 8 | Raconte-moi une blague. | | | |
| 9 | J'ai un peu peur de perdre. | | | |
| 10 | Merci, au revoir ! | | | |

Do it twice: in a quiet room, then with people talking nearby.

---

## Part 6. Every day after that

1. Alienware: plugged in. If you used Option A: `sudo nmcli con up Chessmate`.
2. Alienware: `cd ~/PING-13-Chessmate-/laptop_chat && ./run_chat.sh --source robot`
3. Robot (booster computer): `bash /opt/booster/RTCCli/bin/load_device.sh && python3 ~/mic_streamer.py --host <laptop address>`
4. Speak.

To get new code from the team: `cd ~/PING-13-Chessmate- && git pull`.

To put the robot back on its usual network (the name noted in Step 3.1):
```bash
sudo nmcli con up "<previous network name>"
```
To stop the hotspot on the Alienware: `sudo nmcli con down Chessmate`.

---

## If something goes wrong

| Symptom | Where | What to do |
|---|---|---|
| `model '…' is not installed in Ollama` | Alienware | `ollama pull <model>`: the message lists the installed models |
| `Ollama unreachable` | Alienware | `sudo systemctl restart ollama`, then retry |
| `ollama ps` doesn't show `100% GPU` | Alienware | Laptop on power; close other GPU programs; lower `num_ctx` in `chat_config.toml` |
| `Whisper could not start on cuda` | Alienware | Works on CPU anyway (slower). `pip install -U faster-whisper ctranslate2` in the venv |
| Sentences cut in the middle | Alienware | `chat_config.toml` → `[vad] end_silence_ms = 900` |
| Noise or background talk triggers answers | Alienware | `[vad] aggressiveness = 3` |
| Words misunderstood (chess terms) | Alienware | `[asr] initial_prompt = "Partie d'échecs. Cavalier, fou, tour, dame, roque, pat."` |
| Answers too long or in English | Alienware | Strengthen `system_prompt`, lower `num_predict` |
| `Waiting for the robot's mic_streamer` never ends | Both | Streamer running? Right IP? `ping`; firewall (Step 3.2) |
| `parec stopped` | Robot | `pactl list short sources`, then `--device <source name>` |
| Booster's assistant also answers | Robot | Hi Chat is on: stop it from the app or controller |

Settings are all in [`chat_config.toml`](chat_config.toml). After changing it, stop the program (Ctrl+C) and start it again. More details are in [`README.md`](README.md).
