# laptop_chat: talk to Chessmate in French, everything running on the Alienware laptop

You speak, Whisper writes down what you said, Mistral Small (24B) answers, and the answer appears in the terminal, word by word.
**All the models run on the Alienware laptop** (Ubuntu 24.04, RTX 5090 Laptop 24 GB). The robot only sends its microphone sound.

> **Setting it up for the first time?** Follow the step-by-step [TUTORIAL.md](TUTORIAL.md).
>
> **Chess game with LLM comments** (and its benchmark): see [CHESS.md](CHESS.md).

```
 ROBOT (booster computer .102)                 ALIENWARE LAPTOP (Ubuntu 24.04, RTX 5090 24 GB)
 ┌───────────────────────────┐   Wi-Fi or   ┌───────────────────────────────────────────────────────────┐
 │ microphone → PulseAudio   │   cable      │ chessmate_chat                                            │
 │ robot/mic_streamer.py ────┼─── TCP ─────►│  voice detection (webrtcvad) → Whisper large-v3 (GPU)     │
 │ (16 kHz mono, ~32 KB/s)   │   :5005      │  → Mistral Small 3.2 24B via Ollama (GPU, localhost)      │
 └───────────────────────────┘              │  → answer printed in the terminal                         │
                                            └───────────────────────────────────────────────────────────┘
```

No ROS is needed on the laptop. The robot runs ROS 2 Humble (Ubuntu 22.04) and only allows DDS on its internal network, so a plain TCP audio stream is simpler and more reliable.

## What fits in 24 GB

| Model | Role | Approx. VRAM |
|---|---|---|
| `mistral-small3.2:24b` (Ollama, 4-bit) | Answers | ~15 GB + context |
| Whisper `large-v3` (float16) | Speech → text | ~4 GB |
| **Total** | | **~19–20 GB of 24 GB** |

Check the exact model tag on [ollama.com/library](https://ollama.com/library) before pulling. Any Mistral model in the 20–30B range can be set in `chat_config.toml` (`[llm] model`), e.g. `magistral` with `think = "false"`.

## 1. One-time setup (on the Alienware)

```bash
git clone https://github.com/schbrs/PING-13-Chessmate-.git && cd PING-13-Chessmate-
git switch feature/llm-mistral-small-laptop
cd laptop_chat
chmod +x setup_alienware.sh run_chat.sh
./setup_alienware.sh                  # or: ./setup_alienware.sh <other-ollama-model>
```
The script:
0. lists what is already installed; those steps are skipped, so it is safe to rerun;
1. checks the NVIDIA driver (`nvidia-smi`);
2. installs `python3-venv` and PortAudio;
3. creates `~/chessmate_venv` with faster-whisper and the CUDA libraries;
4. installs Ollama and pulls the model;
5. downloads Whisper `large-v3`.

Keep the laptop **plugged in**: on battery, the GPU slows down a lot.

## 2. Test in three steps

**Step A: the LLM alone (type instead of speaking)**
```bash
./run_chat.sh --source text
```
Commands: `/reset` clears the conversation memory, `/quit` exits.

**Step B: speak to the laptop's own microphone**
```bash
./run_chat.sh --list-devices          # find the microphone if the default one is wrong
./run_chat.sh                         # or: ./run_chat.sh --input-device 3
```

**Step C: speak to the robot (robot microphone → laptop)**

On the laptop:
```bash
./run_chat.sh --source robot          # waits for the robot on port 5005
```
On the robot (booster computer, 192.168.10.102, where the microphone is):
```bash
scp robot/mic_streamer.py booster@<robot-ip>:~/      # once, from the laptop
bash /opt/booster/RTCCli/bin/load_device.sh          # on the robot: select the mic array
python3 ~/mic_streamer.py --host <laptop-IP>         # e.g. 10.42.0.1 with the laptop hotspot
```
Do not start Hi Chat on the robot at the same time, or it will answer too.

What you see in the terminal:
```
[info] LLM : mistral-small3.2:24b via http://localhost:11434
[info] Modèle chargé sur le GPU (6.3 s)
[info] Whisper 'large-v3' ready on cuda/float16 (4.1 s)
[info] Source audio : robot microphone over TCP (listening on 0.0.0.0:5005)
[info] Robot connected from 10.42.0.23
[info] Je t'écoute : parle en français (Ctrl+C pour quitter).

Vous : C'est quoi le roque ?
       parole 1.6 s, Whisper 0.21 s, confiance 0.91
Chessmate : C'est un coup spécial où le roi et la tour bougent ensemble pour mettre ton roi à l'abri.
       LLM : 1er mot 0.35 s, réponse complète 1.20 s | fin de ta phrase -> 1er mot : 0.60 s
```
(The timings above are an illustration, not measurements.)

## 3. Network between the robot and the laptop

The robot must reach the laptop on TCP port **5005**. Only ~32 KB/s of audio crosses the network.
- **Laptop hotspot (Wi-Fi):** `sudo nmcli dev wifi hotspot ifname <wifi> con-name Chessmate ssid Chessmate band bg password "<password>"`. The laptop is then `10.42.0.1`. Only works if the robot computer with the microphone (.102) has Wi-Fi; check with `nmcli dev status` on the robot.
- **Cable into the robot's internal network:** give the laptop a free address such as `192.168.10.200/24`.
- **Firewall:** if `sudo ufw status` is active, run `sudo ufw allow from 10.42.0.0/24 to any port 5005 proto tcp` (adapt the network).

Ollama stays on `localhost`: nothing else needs to be opened.

## Files

| File | Role |
|---|---|
| `chessmate_chat/app.py` | Main loop: listen → Whisper → LLM → terminal; text mode |
| `chessmate_chat/audio.py` | Audio sources: laptop mic (`LocalMic`), robot over TCP (`RobotStream`) |
| `chessmate_chat/vad.py` | Cuts the audio into sentences (same logic as `chessmate_voice`) |
| `chessmate_chat/asr.py` | Whisper on the GPU, automatic CPU fallback, filter for invented sentences |
| `chessmate_chat/llm.py` | Ollama client with streamed answers, conversation memory, rejoining long sentences |
| `chessmate_chat/config.py` | Reads `chat_config.toml`, command-line options |
| `chat_config.toml` | **All the settings**: models, voice detection, persona (based on the `chessmate_llm` prompt, but free to talk about any subject) |
| `robot/mic_streamer.py` | Runs on the robot: sends the microphone to the laptop (standard library + `parec`) |
| `setup_alienware.sh`, `run_chat.sh` | Install / start on the laptop |
| `tests/` | 20 unit tests, run without GPU, microphone or Ollama: `python -m pytest tests` |

## Design choices

- **Streamed answers:** text appears as soon as Mistral produces it, instead of after the whole answer. The same pieces will later go to the speech synthesis.
- **Clean turns:** what is said while Chessmate answers is ignored (`listen_while_answering = false`).
- **Long sentences:** a sentence over 15 s is cut by the voice detection, then joined back before reaching the LLM, so there's one answer per sentence.
- **Failures don't stop the program:** if Ollama fails, the error sentence and the reason are printed and listening continues. A malformed Ollama reply is handled too, unlike in the current ROS node.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `model '…' is not installed in Ollama` | `ollama pull <model>` (the message lists the installed ones) |
| `Ollama unreachable` | `systemctl status ollama`, then `sudo systemctl restart ollama` |
| `Whisper could not start on cuda … Falling back to the CPU` | The RTX 5090 is recent: update faster-whisper (`pip install -U faster-whisper ctranslate2`) and the NVIDIA driver. It still works on the CPU, just slower |
| `ollama ps` doesn't show `100% GPU` | Not enough VRAM: smaller context (`num_ctx`), or a smaller model |
| Nothing is heard | `--list-devices` / `--input-device`; on the robot, `load_device.sh`, then `pactl list short sources` and `--device` |
| `Waiting for the robot's mic_streamer` never ends | Wrong IP on the robot, firewall (`ufw`), or the robot and laptop aren't on the same network: test with `ping` |
| Answers in English or too long | Strengthen `system_prompt`, lower `num_predict` |

## Not tested yet

The unit tests and a text-mode run against a fake Ollama pass. Nothing here has run yet on the Alienware, with a real Ollama, on the RTX 5090, or with the robot's microphone. In particular, faster-whisper's support for the RTX 50 series must be checked in Step B; the CPU fallback covers it in the meantime.

## Next steps

1. Measure the delays with Step C (end of speech → first word) and compare `mistral-small3.2:24b` with the smaller models from `tests_llm/`.
2. Send the answer back to the robot for French speech synthesis (Piper), and mute the microphone while it speaks.
3. Add the game state (from the chess engine) to the prompt, like `/chessmate/llm/context` in `chessmate_llm`.
