# chessmate_voice

**First goal: check that the Booster T1 understands spoken French.**
Microphone → voice detection (webrtcvad) → faster-whisper (`language="fr"`) → French text on `/chessmate/asr/text`.
There is no chess logic, no LLM and no speech output yet.

The full plan, the code explanations and the test protocol are in
[`BOOSTER_ANALYSIS.md` §10](../../../docs/robot/BOOSTER_ANALYSIS.md).

## Layout

| Path | Role |
|---|---|
| `chessmate_voice/vad.py` | Cuts the 16 kHz mic stream into phrases |
| `chessmate_voice/asr_node.py` | Mic → French text, publishes `/chessmate/asr/text` |
| `chessmate_voice/filters.py` | Drops Whisper's invented sentences ("Sous-titres… Amara.org") |
| `chessmate_voice/metrics.py` | Word error rate (WER) / character error rate (CER) |
| `config/voice.yaml`, `launch/voice.launch.py` | Parameters and launch |
| `test/` | Unit tests (no robot or microphone needed) |
| `tools/asr_quicktest.py` | Speak → see the transcription and its time (no ROS) |
| `tools/phrases_fr.csv` | 28 French test phrases |
| `tools/record_dataset.py`, `tools/eval_asr.py` | Record the test set on the robot; compute WER per speaker/condition |

## Unit tests (any PC)

```bash
pip install pytest
cd ros2_ws/src/chessmate_voice
python -m pytest test
```

## Install (robot, Ubuntu 22.04 / ROS 2 Humble)

```bash
sudo apt install -y libportaudio2 portaudio19-dev python3-dev python3-venv python3-colcon-common-extensions
python3 -m venv --system-site-packages ~/chessmate_venv
source ~/chessmate_venv/bin/activate
pip install "numpy<2" faster-whisper sounddevice webrtcvad-wheels
mkdir -p ~/chessmate/models
python3 -c "from faster_whisper import WhisperModel as M; [M(m, download_root='$HOME/chessmate/models') for m in ('base','small')]"
bash /opt/booster/RTCCli/bin/load_device.sh     # select the mic array / speaker in PulseAudio
```

## Test 1: quick test, no ROS

```bash
python3 tools/asr_quicktest.py small
```

## Test 2: live ROS 2 node

```bash
source /opt/ros/humble/setup.bash
source ~/chessmate_venv/bin/activate            # BEFORE colcon build (see setup.cfg)
cd <repo>/ros2_ws && colcon build --symlink-install --packages-select chessmate_voice
source install/setup.bash
ros2 launch chessmate_voice voice.launch.py
# other terminal (same source lines):
ros2 topic echo /chessmate/asr/text
```

## Test 3: measured accuracy

```bash
cd <repo>/ros2_ws/src/chessmate_voice
python3 tools/record_dataset.py tools/phrases_fr.csv ~/chessmate/dataset thomas quiet
python3 tools/record_dataset.py tools/phrases_fr.csv ~/chessmate/dataset thomas noisy
PYTHONPATH=. python3 tools/eval_asr.py tools/phrases_fr.csv ~/chessmate/dataset small
PYTHONPATH=. python3 tools/eval_asr.py tools/phrases_fr.csv ~/chessmate/dataset base
```

## Topics

| Topic | Type | Direction |
|---|---|---|
| `/chessmate/asr/text` | `std_msgs/String` (JSON) | out: `{"text","confidence","audio_s","asr_s","latency_s","final"}` (`final: false` = utterance cut at 8 s, sentence continues in the next message) |
| `/chessmate/asr/enable` | `std_msgs/Bool` | in, optional: `false` stops listening |
| `/chessmate/tts/speaking` | `std_msgs/Bool` | in, optional: muted while the robot speaks (for later, once TTS exists) |
