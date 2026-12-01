# chessmate_voice

French voice recognition for CHESSMATE on the Booster T1:
microphone → VAD (webrtcvad) → faster-whisper (`language="fr"`) → French chess parser → `/chessmate/intent`.

The design, the step-by-step plan, the topic contract and the CV06 test protocol are in
[`BOOSTER_ANALYSIS.md` §10](../../../BOOSTER_ANALYSIS.md).

## Layout

| Path | Role |
|---|---|
| `chessmate_voice/vad.py` | Cuts the 16 kHz mic stream into phrases |
| `chessmate_voice/vocab.py` | Whisper chess prompt + hallucination filter |
| `chessmate_voice/asr_node.py` | Mic → text, publishes `/chessmate/asr/text` |
| `chessmate_voice/french_chess.py` | Text → move / command / chat (pure Python, no ROS) |
| `chessmate_voice/intent_node.py` | ROS wrapper, publishes `/chessmate/intent` |
| `config/voice.yaml`, `launch/voice.launch.py` | Parameters and launch |
| `test/` | Unit tests (no robot or microphone needed) |
| `tools/` | `asr_quicktest.py`, `record_dataset.py`, `eval_asr.py` |

## Unit tests (any PC)

```bash
pip install python-chess pytest
cd ros2_ws/src/chessmate_voice
python -m pytest test
```

## Install, build and run (robot, Ubuntu 22.04 / ROS 2 Humble)

```bash
sudo apt install -y libportaudio2 portaudio19-dev python3-dev python3-venv python3-colcon-common-extensions
python3 -m venv --system-site-packages ~/chessmate_venv
source ~/chessmate_venv/bin/activate
pip install "numpy<2" faster-whisper sounddevice webrtcvad-wheels python-chess pytest
mkdir -p ~/chessmate/models
python3 -c "from faster_whisper import WhisperModel as M; [M(m, download_root='$HOME/chessmate/models') for m in ('base','small')]"

source /opt/ros/humble/setup.bash
source ~/chessmate_venv/bin/activate            # BEFORE colcon build (see setup.cfg)
cd <repo>/ros2_ws && colcon build --symlink-install --packages-select chessmate_voice
source install/setup.bash
bash /opt/booster/RTCCli/bin/load_device.sh     # select the mic array / speaker in PulseAudio
ros2 launch chessmate_voice voice.launch.py
```

Then, in another terminal: `ros2 topic echo /chessmate/intent` and say "cavalier f3".

## Topics

| Topic | Type | Direction |
|---|---|---|
| `/chessmate/asr/enable` | `std_msgs/Bool` | in: listen only during the human's turn |
| `/chessmate/tts/speaking` | `std_msgs/Bool` | in: muted while the robot speaks |
| `/chessmate/game/fen` | `std_msgs/String` (TRANSIENT_LOCAL) | in: current board |
| `/chessmate/asr/text` | `std_msgs/String` (JSON) | out: `{"text","confidence","audio_s","asr_s","latency_s"}` |
| `/chessmate/intent` | `std_msgs/String` (JSON) | out: `move` / `ambiguous` / `illegal` / `clarify` / `command` / `chat` |
