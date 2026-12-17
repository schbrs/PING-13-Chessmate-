# BOOSTER_ANALYSIS — Voice / ASR / LLM / TTS stack of the Booster T1

> Analysis of the `/opt/booster` backup (`backup_booster/`) pulled from the robot's perception board.
> Goal: understand what already exists for voice interaction and how to reuse or replace it so that the
> T1 can **play chess and talk in French** (CdC CHESSMATE, Fonctions 4 & 5, CV06–CV09).
>
> Method: config files and scripts were read directly. The closed C++ binaries (`booster_rtc_cli`,
> `booster_lui`, `multi_voice_agent`, `booster-audio`, `libduerwen_wakeup_DOA.so`) were analysed by
> extracting their embedded strings. Statements marked **(inferred)** come from those strings and
> must be confirmed on the robot. Statements marked **(to test)** are hypotheses.

---

## 0. TL;DR

1. **There are two cloud voice pipelines on the robot, not one.**
   - `booster_rtc_cli` = Volcengine RTC "voice chat" (ASR + Doubao LLM + TTS in one cloud session). This is what *Hi Chat* uses and what the earlier technical dossier tested.
   - `booster_lui` = a **separate, decoupled ASR and TTS service** (Volcengine openspeech WebSocket APIs). The ASR publishes on `/lui_asr_chunk` and TTS can be called with arbitrary text. **No LLM in this path.**
2. The French failure is a **cloud configuration** problem, not a hardware one. The LUI ASR request is hard-coded with `model_name: "bigmodel"` and **no `language` field**, so it defaults to Chinese/English. We cannot change this inside the closed binaries.
3. The **audio hardware layer is reusable**. `booster-audio` provides echo-cancelled (AEC) microphone audio, the direction of arrival (DOA) of a voice, and a PCM playback API, all over ROS 2/DDS. We can plug **our own French ASR → LLM → TTS** on top of it.
4. The RTC pipeline already has an **"LLM → robot action" mechanism**. The LLM writes `【[{"cmd":"nod"}]】` in its reply, the RTC client parses it, runs the action and hides the bracket from speech. We should copy this pattern for chess (`chess_move`, `resign`…).
5. **Recommended architecture:** keep Booster's audio service and motion API, and replace ASR/LLM/TTS with our own ROS 2 nodes (local Whisper-FR + Piper-FR, or cloud equivalents). Use `python-chess` + Stockfish for the game and an LLM only for dialogue and commentary. Section 6 gives the details.
6. **§10 is the first test: make the robot understand spoken French** (speech → French text, no chess yet). It covers the plan, how the code works and a measured test protocol. The code is in `ros2_ws/src/chessmate_voice/`.

---

## 0.1 ⭐ Most important files in the backup

The paths are relative to `backup_booster/booster/`, which mirrors `/opt/booster/` on the robot.
The backup folder is in `.gitignore`. **Never commit it.**

**Must know (voice team):**

| ⭐ | File | Why it matters | What to do with it |
|---|---|---|---|
| ⭐⭐⭐ | `RTCCli/custom_settings.toml` (+ `default_settings.toml`) | The **only officially editable** voice config: `system_prompt`, `welcome_message`, `locale`. Read by `booster_rtc_cli` and `multi_voice_agent` | Quick French chess persona (§6.5). Back it up before editing |
| ⭐⭐⭐ | `BoosterRos2/install/booster_rpc_bridge/share/booster_rpc_bridge/launch/rpc_bridge_launch_perception_t1.py` | Lists the ROS 2 services we can call: `booster_rtc_service`, `booster_lui_service`, `booster_light_service`, `booster_vision_service` | Entry point for driving Booster's AI/ASR/TTS/LEDs from code (§4.2) |
| ⭐⭐⭐ | `BoosterRos2Interface/install/booster_interface/share/booster_interface/` → `msg/Subtitle.msg`, `srv/RpcService.srv`, `msg/BoosterApiReqMsg.msg` | Message formats for `/ai_subtitle` and for every RPC call (`api_id` + JSON `body`) | Import them in our nodes (`from booster_interface.msg import Subtitle`) |
| ⭐⭐⭐ | `RTCCli/bin/load_device.sh` | Shows how the mic ("NationalChip"/"iflytek") and speaker ("C-Media") are selected with `pactl` | Run it before our ASR node so PulseAudio's default source is the mic array (§10) |
| ⭐⭐⭐ | `BoosterRos2/fastdds_profile.xml` | DDS **only allows 127.0.0.1, 192.168.10.101, 192.168.10.102** | Explains why a laptop on Wi-Fi sees no topics. Run our nodes on the robot |
| ⭐⭐ | `BoosterAudio/bin/booster-audio` | Audio service: echo cancellation (AEC), voice direction (DOA), PCM playback, capture streams (`rt/booster/audio/*`) | Improvement in §10.8: clean mic audio, and later interrupting the robot while it speaks |
| ⭐⭐ | `BoosterLui/bin/booster_lui` (+ `start_client.sh`) | Separate ASR + TTS service (Volcengine), publishes `/lui_asr_chunk`, no LLM, no French | Reference / plan B (§3) |
| ⭐⭐ | `booster_agent_data/data/agents/extract/com.boosterobotics.ai_chat/agent.json` + `agent/multi_voice_agent/...` | Hi Chat: persona prompts, the `【[{"cmd":…}]】` action table, StartChat fields | Reuse the action-tag convention (§2.4, §6.4) |
| ⭐⭐ | `RTCCli/bin/booster_rtc_cli` | Hi Chat cloud client, subtitle parser, action executor | Understand §2. Do not modify |

**Useful for the other teams:**

| ⭐ | File | Why it matters |
|---|---|---|
| ⭐⭐ | `BoosterRos2Interface/.../msg/HandCommand.msg`, `HandParam.msg` | Hand control format (angle/force/speed per finger) for **manipulation (Fonction 3)** |
| ⭐⭐ | `robot_info.txt`, `perception_info.yaml`, `version.txt` | Robot model, camera (RealSense D455), firmware version. **Check the hand type** |
| ⭐ | `BoosterFaceDetection/src/detection/yolo_detection.py` + its venv | Booster's own Python YOLO node on the camera (not analysed in detail): a template for the **vision team** |
| ⭐ | `BoosterAgent/agents/*.agent`, `.../agent.json`, `shortcut_list.json` | How to package our system as a launchable Booster agent later |
| ⭐ | `Upgrade/download.toml`, `UpdateEngine/` | Firmware updates can overwrite `/opt/booster` configs |

**Sensitive, never share:** `RTCCli/bin/config.json` (RTC app id + token) and `robot_info.txt` (serial number).

---

## 1. System inventory (from the backup)

| Item | Value |
|---|---|
| Software version | `v1.6.2.2-release.global-02145-2026-06-03` (installed 2026-06-23). History: v1.2.1.7 → v1.5.0.9 → v1.6.2.2 |
| Model | Booster T1 (`robot_info.txt`). **Check the "Hand Type"**: the binaries know `T1 Customized-DexHand` / `T1 Customized-Gripper`, and this matters for Fonction 3 |
| OS / ROS | Ubuntu 22.04, aarch64 (Jetson), **ROS 2 Humble** (scripts switch to `kilted` on 24.04), Python 3.10 |
| Camera | RealSense D455 (`perception_info.yaml`) |
| Region | `locale = "global"`, cloud host `https://sigovs.booster.tech` (`frame_work/web-config.toml`) |
| Internal network | Motion board `192.168.10.101`, perception board `192.168.10.102` |
| Mic / speaker | Mic array = "NationalChip" (or "iflytek" on older units), speaker = USB "C-Media" (`RTCCli/bin/load_device.sh`) |

### Relevant directories

| Path | What it is |
|---|---|
| `RTCCli/` | `booster_rtc_cli` + `libVolcEngineRTC.so` + `libbytenn.so`, plus `default_settings.toml` / `custom_settings.toml` (persona prompts) |
| `BoosterLui/` | `booster_lui`: standalone **ASR + TTS** WebSocket client (Volcengine openspeech) |
| `BoosterAudio/` | `booster-audio` (ALSA/Pulse backend, AEC, DOA) + `libduerwen_wakeup_DOA.so` (Baidu wake word + DOA) |
| `booster_agent_data/.../com.boosterobotics.ai_chat` | *Hi Chat* agent = `multi_voice_agent` (personas, action table, builds the StartChat request) |
| `booster_agent_data/.../com.boosterobotics.default` | Default agent |
| `BoosterAgent/agents/*.agent` | Packaged agents: ai_chat, dance_demo, default, lion_dance, soccer, teaching. **Agents are installable packages, so we can ship our own "chessmate" agent** |
| `BoosterRos2Interface/` | ROS 2 message/service definitions (`booster_interface`) |
| `BoosterRos2/` | `booster_rpc_bridge` (ROS 2 service ↔ DDS RPC bridge), `fastdds_profile*.xml` |
| `BoosterFaceDetection/` | Python venv + `yolo_detection.py` (person/face YOLO). A usable template for a Python perception node |
| `DaemonPerception/`, `ServerPerception/` | Camera bridge and perception daemon |
| `booster_opt.tar.gz` (4.5 GB) | Archive of the same tree |

---

## 2. Pipeline A: `booster_rtc_cli` (Hi Chat / Volcengine RTC)

### 2.1 How it works (inferred)

```
Mic array ─► booster-audio (AEC "BoosterAEC") ─► booster_rtc_cli ─► Volcengine RTC room "booster_room"
                                                     ▲                    │  cloud: ASR → Doubao LLM → TTS
multi_voice_agent ── RPC (AiApiTopic) ───────────────┘                    ▼
  (persona, voice, prompt)                       audio back ─► booster-audio ─► speaker
                                                 subtitles  ─► rt/ai_subtitle (ROS 2 /ai_subtitle)
```

- On start, `booster_rtc_cli` gets a token from `https://rtcapi.boosterobotics.com/rtc_chat/token`, joins the RTC room and asks Booster's backend (`/rtc_chat/start`) to **invite the AI agent into the room**. ASR, LLM and TTS therefore run in **Booster's/ByteDance's cloud**, configured by Booster's server.
- Other backend endpoints found: `/rtc_chat/update`, `/rtc_chat/send_msg`, `/rtc_chat/speak_msg`, `/rtc_chat/bind_code`.
- The agent's subtitles arrive as binary room messages and are republished on **`/ai_subtitle`** (`booster_interface/msg/Subtitle`). User text is counted separately ("User text size"). The env var **`BOOSTER_RTC_DEBUG_SUBTITLE_LOG`** enables subtitle debug logs.
- `RTCCli/bin/config.json` holds an RTC `app_id`/`token`. It is sensitive, so **do not commit `backup_booster/`** (see §8).

### 2.2 Configuration that the binaries actually read

- `booster_rtc_cli` and `multi_voice_agent` both read `/opt/booster/RTCCli/custom_settings.toml` and fall back to `default_settings.toml`. The keys looked up are **`system_prompt`** and **`welcome_message`** (the defaults file uses `system_prompt_T1` / `system_prompt_K1`). The current custom file (French prompt) uses the correct key.
- The StartChat RPC request (`HandleStartChatReq` / `StartDeveloperAiChat`) accepts these JSON fields:

  | Field | Meaning (inferred) |
  |---|---|
  | `agent_id`, `prompt_name` | Which persona |
  | `system_prompt`, `welcome_msg` | LLM prompt and greeting |
  | `tts_config.voice_type`, `tts_config.ignore_bracket_text` | TTS voice; don't speak text inside 【】 |
  | `asr_config`, `llm_config` | Passed to the backend (`asr_cfg`, `full_system_prompt`…) |
  | `interrupt_mode`, `interrupt_speech_duration`, `interrupt_keywords` | **Barge-in** (user can interrupt the robot) |
  | `enable_face_tracking` | Head follows the speaker's face |

- The "Developer AI chat" path (`StartDeveloperAiChat`, log line `From developer =`) means **a developer can start a voice chat with their own prompt and voice from code**, without the Hi Chat app. It is exposed as the ROS 2 service **`booster_rtc_service`** (see §4.2).

### 2.3 TTS voices found in the binaries

`zh_male_wennuanahu_moon_bigtts` (default), `zh_female_roumeinvyou_emo_v2_mars_bigtts`, `zh_female_yingyujiaoyu_mars_bigtts`, `zh_male_naiqimengwa_mars_bigtts`, `en_female_product_darcie_moon_bigtts`, `ICL_en_male_cc_alastor_tob`, `ICL_en_male_oogie2_tob`, `ICL_zh_male_xiaosasuixing_tob`.
Persona IDs: `pure_baby`, `gentle_sister`, `angry_bull`, `english_tutor`, `cute_pet`, `alien_pet`.
**There is no French voice.** This explains the "English/Chinese accent" result in the technical dossier.

### 2.4 Built-in "LLM → action" mechanism (worth reusing)

The Hi Chat persona prompts (embedded in `multi_voice_agent`) tell the LLM:

> Actions must be wrapped as a JSON array inside 【】: **【[{"cmd": "xxx"}]】** followed by text reply.
> Only one action per request. Unsupported action → "I can't do that yet".

`booster_rtc_cli` (`subtitle_parser.cc` → `RobotManager::execCmd`) recognises these `cmd` values:

```
turn_left turn_right turn_left_circle turn_right_circle move_forward move_backward move_left move_right
shake_head nod look_up look_down look_left look_right wave_hand handshake greet
play_happy_sound play_sad_sound play_scared_sound play_angry_sound play_interested_sound play_singing_sound
new_year_dance nezha_dance towards_future_dance mj_dance arabic_dance boxing_dance roundhouse_dance stop_dance
enable_auto_greet disable_auto_greet send_msg bind_account
(+ in the agent's table: soccer_kick, soccer_chase_ball, start_teaching, stop_teaching, replay_teaching, get_up)
```

Any other `cmd` is logged as `Unknown command`. **We cannot add `chess_move` to this binary**, but we can reproduce the same convention in our own pipeline (§6.4).

### 2.5 Why French fails here

- The ASR language and TTS voice are chosen by **Booster's backend** (`asr_cfg`, `timbre_voice_type`) and are not exposed in `custom_settings.toml`. The prompt only changes the LLM output, which is why "LLM answers in French" works but "ASR understands French" does not.
- The personas hard-code "You can only speak English" and the wake word engine is Chinese only (`HuwenChineseWakeup*`).
- **Possible test:** call `StartDeveloperAiChat` with an `asr_config` / `tts_config` that requests French. The backend will probably ignore or reject it, but the test is cheap. Do not count on it.

---

## 3. Pipeline B: `booster_lui` (decoupled ASR + TTS)

This pipeline is the most interesting finding, because it **separates ASR and TTS from the LLM**.

| | ASR | TTS |
|---|---|---|
| Endpoint | `wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_async` | `wss://openspeech.bytedance.com/api/v3/tts/bidirection` |
| Resource | `volc.bigasr.sauc.duration` | `seed-tts-2.0` ("BidirectionalTTS") |
| Auth | Headers `X-Api-App-Key`, `X-Api-Access-Key`, `X-Api-Resource-Id`, `X-Api-Connect-Id`; temporary key fetched from Booster (`/rtc_chat/app_tmp_token`) | same |
| Request fields | `user`, `audio{format, channel, sample_rate…}`, `request{model_name:"bigmodel", enable_itn, enable_punc, enable_nonstream, result_type:"single"}` and **no `language`** | `speaker` (= `voice_type`), `audio_params{sample_rate, enable_timestamp}`, `additions{disable_markdown_filter}` |
| Output | `/lui_asr_chunk` (`booster_interface/msg/AsrChunk`) | robot speaker, through `booster-audio` |
| Control | ROS 2 service **`booster_lui_service`** (DDS topic `LuiApiTopic`): StartAsr / StopAsr / StartTts / **SendTtsText** / StopTts | |

Notes:
- The ASR audio input is the **AEC-processed ("naec") capture stream** from `booster-audio`, with a fallback to the raw mic. This is the same clean audio we want for our own ASR.
- **(to test)** The Volcengine "bigmodel" ASR family is documented with a `language` parameter in some variants (e.g. `fr-FR`). `booster_lui` never sends it. With **our own Volcengine account**, we could call the same endpoint with `audio.language = "fr-FR"` and check whether the streaming model accepts it. Do not reuse Booster's temporary keys outside their software.
- **(to test)** A Seed-TTS voice with French support may exist in the Volcengine console. If one does, `SendTtsText` with that `voice_type` would give French speech through the robot's normal audio path.

---

## 4. Reusable building blocks for our own stack

### 4.1 `booster-audio`: microphone, speaker, AEC, DOA

Its DDS RPC topics (seen as `rt/booster/audio/...`; the `rt/` prefix is how ROS 2 topics are named in DDS):

```
register_client
init_player / start_player / pause_player / stop_player / reset_player / destroy_player / set_volume / get_player_info
send_pcm_data                          ← push our own TTS audio (PCM) to the speaker
init_recorder / start_recorder / stop_recorder / ...
init_capture_stream / start_capture_stream / stop_capture_stream / get_capture_stream_info
                                       ← stream mic frames (raw and/or AEC "naec") to a data topic
get_doa_angle                          ← direction of the speaker (turn the head towards the player)
set_system_volume / get_system_volume / set_system_mute / get_system_mute
```

Capture stream parameters (inferred): `sample_rate_hz`, `channels`, `bits_per_sample`, `enable_raw_pcm`, `enable_naec_pcm`, `data_topic_name`. Frames are published as `booster_msgs/audio/AudioCaptureFrameTopic`.

**Why this matters:** echo cancellation lets the robot **listen while it is speaking**, so the player can interrupt it. A plain USB-mic + ALSA approach gives no AEC.
**Simpler fallback:** the mic and speaker are also normal PulseAudio devices (`pactl` in `load_device.sh`), so `arecord`/`sounddevice`/`aplay` work for a first prototype. This path has no AEC, so mute the mic while the robot is speaking.

### 4.2 ROS 2 RPC services (from `booster_rpc_bridge` launch files)

`rpc_bridge_launch_perception_t1.py` exposes the DDS RPC channels as ROS 2 services of type `booster_interface/srv/RpcService`:

| ROS 2 service | DDS topic prefix | Use |
|---|---|---|
| `booster_rtc_service` | `AiApiTopic` | Start/stop the AI chat, speak, face tracking |
| `booster_lui_service` | `LuiApiTopic` | ASR / TTS (pipeline B) |
| `booster_light_service` | `LightControlApiTopic` | LEDs (show "listening / thinking / my turn") |
| `booster_vision_service` (client) | `VisionApiTopic` | Vision / face tracking control |

```
# booster_interface/srv/RpcService
booster_interface/BoosterApiReqMsg msg   # int64 api_id ; string body (JSON)
---
booster_interface/BoosterApiRespMsg msg  # int64 status ; string body (JSON)
```

The numeric `api_id` values are compiled constants and do not appear as strings. Take them from the public **Booster Robotics SDK** headers (AI / LUI / Loco client API enums) that match firmware v1.6.

### 4.3 Useful topics

| Topic | Type | Use for chess |
|---|---|---|
| `/ai_subtitle` | `Subtitle {magic_number, text, language, user_id, seq, definite, paragraph, round_id}` | Read what the RTC LLM says (if we keep pipeline A) |
| `/lui_asr_chunk` | `AsrChunk` (run `ros2 interface show booster_interface/msg/AsrChunk`) | Read the user's speech from pipeline B |
| `/booster_hand`, `/booster_hand_data`, `/booster_hand_touch_data` | `HandCommand {hand_param[] (angle, force, speed, seq), force_mode, hand_index, hand_type}` | **Fonction 3**: hand open/close and touch feedback |
| `/low_state`, `/joint_ctrl`, `/robot_states`, `/fall_down` | | Arm control and safety |
| `/button_event`, `/remote_controller_state` | | Push-to-talk / "I played" button |
| `/light_control` | | Status LEDs |
| `/yolo_detection_server/person_face_results` | `PersonFaceMsgs` | Know where the player is |

### 4.4 DDS network caveat

`fastdds_profile.xml` **whitelists only `127.0.0.1`, `192.168.10.101`, `192.168.10.102`** and disables the built-in transports. A laptop on the school Wi-Fi will **not** see the robot's topics. Either run our nodes **on the robot** (perception board), or join the internal subnet and use a matching Fast DDS profile.

### 4.5 Agent framework

Agents are packages (`*.agent`) with an `agent.json` (`id`, `ros2.package_name`, `launch_file`, `shortcut` such as `LT+RT+X`, `agent_api_level: 131`). The agent manager starts and stops them. Later on, our chess system could be packaged as a **`com.ping.chessmate` agent** that the controller or app can launch, like Hi Chat. For development, a plain `ros2 launch` is simpler.

---

## 5. Options for French voice: comparison

| Option | ASR FR | TTS FR | LLM | Network | Effort | Verdict |
|---|---|---|---|---|---|---|
| **A.** Keep Hi Chat (prompt only) | ✗ (zh/en) | ✗ accent | Doubao (OK in FR) | Cloud | None | Already tested, fails CV06/CV07 |
| **B.** Hi Chat with `StartDeveloperAiChat` + FR `asr_config` | ? backend-controlled | ? | Doubao | Cloud | Low | Cheap test, low odds |
| **C.** Own Volcengine account, same APIs as LUI with `language=fr-FR` | ? (to test) | ? (to test) | Our choice | Cloud (China/global) | Medium | Plan B only |
| **D. Own pipeline on booster-audio** (recommended) | ✓ Whisper / Vosk / cloud | ✓ Piper / cloud | Our choice | Local or cloud | Medium | **Full control: French, chess context, actions** |

### Suggested component choices for option D

| Block | Local (works offline at school) | Cloud (higher quality, needs internet) |
|---|---|---|
| VAD | Silero VAD, webrtcvad | — |
| Wake / trigger | Push-to-talk on controller button (`/button_event`), or listen only during the human's turn; custom wake word with openWakeWord ("Hé Chessmate") | — |
| ASR (FR) | `faster-whisper` (`small`/`medium`, `language="fr"`) on the Orin GPU; **Vosk FR with a restricted grammar** for move commands (very robust) | Azure / Google STT, Deepgram, Mistral Voxtral |
| LLM | Ollama + a 7–8B model with good French (e.g. Mistral 7B, Qwen 2.5 7B, Llama 3.1 8B) on Jetson Orin 32 GB | Mistral API, OpenAI, Claude (Anthropic API) |
| TTS (FR) | **Piper** (`fr_FR-siwis-medium`, `fr_FR-upmc-medium`): fast on ARM CPU | Azure `fr-FR-DeniseNeural`, Google, ElevenLabs |
| Playback | `booster-audio` `send_pcm_data`, or `aplay` on the C-Media sink | same |

---

## 6. Proposed architecture for CHESSMATE (voice side)

```
             ┌──────────────────────── ROS 2 (on robot, perception board) ───────────────────────┐
 Mic ─► booster-audio (AEC) ─► [audio_capture_node] ─► [vad_asr_fr_node] ─► /chessmate/user_text
                                                                                   │
                                                                                   ▼
                                                        [dialogue_router_node]  (French)
                                          ┌──────── rule-based move/command parser ────────┐
                                          │  "cavalier f3", "j'ai joué e4", "annule", ...  │
                                          ▼                                                ▼
                               [chess_game_node] python-chess + Stockfish         [llm_node] chat/commentary
                                 /chessmate/game_state (FEN, last move, eval)  ◄── reads game state (read-only)
                                          │ robot move (UCI)                           │ text + 【actions】
                                          ▼                                            ▼
                            [manipulation_node] (Fonction 3)                [tts_fr_node] Piper → booster-audio
                                                                            [gesture_node] nod/shake/wave via Loco API
             └───────────────────────────────────────────────────────────────────────────────────┘
```

Key design rules (they follow the CdC, Fonction 5):
1. **The chess engine decides the moves, never the LLM.** The LLM receives the game state as read-only context.
2. **Two channels.** Game commands are parsed deterministically first. Everything else goes to the LLM. This keeps "game information" and "conversation" separate, as the CdC requires.
3. **Same action-tag convention as Booster:** `【[{"cmd":"nod"}]】`. It is already proven with their LLM, and our router strips it before TTS.

### 6.1 Example: listen to the existing topics (first exploration)

```python
# explore_voice_topics.py — run ON the robot after:
#   source /opt/ros/humble/setup.bash
#   source /opt/booster/BoosterRos2Interface/install/setup.bash
#   export FASTRTPS_DEFAULT_PROFILES_FILE=/opt/booster/BoosterRos2/fastdds_profile.xml
import rclpy
from rclpy.node import Node
from booster_interface.msg import Subtitle
try:
    from booster_interface.msg import AsrChunk   # present on recent firmware
except ImportError:
    AsrChunk = None

class Spy(Node):
    def __init__(self):
        super().__init__("chessmate_voice_spy")
        self.create_subscription(Subtitle, "/ai_subtitle", self.on_sub, 10)
        if AsrChunk:
            self.create_subscription(AsrChunk, "/lui_asr_chunk", self.on_asr, 10)

    def on_sub(self, m):
        who = "ROBOT" if m.user_id == "BoosterRobot" else "USER"
        if m.definite:                      # ignore partial transcripts
            self.get_logger().info(f"[{who}] round={m.round_id} {m.text!r}")

    def on_asr(self, m):
        self.get_logger().info(f"[ASR] {m}")

rclpy.init(); rclpy.spin(Spy())
```

Commands to run on the robot during the first session:
```bash
ros2 service list | grep -E "booster_(rtc|lui|light|vision)_service"
ros2 interface show booster_interface/msg/AsrChunk
ros2 topic list | grep -iE "audio|asr|subtitle|hand|light|button"
BOOSTER_RTC_DEBUG_SUBTITLE_LOG=1   # set in the booster-rtc-cli service env to get subtitle logs
journalctl -u booster-rtc-cli -f   # (service name from the dossier) watch the StartChat logs: prompt, voice type, interrupt mode
```

### 6.2 Example: start a developer AI chat from code (option B test)

```python
# Body fields come from the strings of booster_rtc_cli (HandleStartChatReq).
# API_ID_START_AI_CHAT: take it from the Booster SDK AI-API enum (not recoverable from strings).
import json, rclpy
from rclpy.node import Node
from booster_interface.srv import RpcService

API_ID_START_AI_CHAT = ...  # <- from SDK header

body = {
    "interrupt_mode": True,
    "enable_face_tracking": False,             # we want the head looking at the board
    "welcome_msg": "Bonjour ! On fait une partie d'échecs ?",
    "system_prompt": open("prompts/chessmate_fr.txt", encoding="utf-8").read(),
    # value types guessed from names (ignored_bracket_text_index_array → list of bracket kinds); check logs
    "tts_config": {"voice_type": "zh_male_wennuanahu_moon_bigtts", "ignore_bracket_text": [1]},
    "asr_config": {"language": "fr-FR"},       # experimental: probably ignored by backend
}

rclpy.init(); n = Node("start_chat")
cli = n.create_client(RpcService, "booster_rtc_service"); cli.wait_for_service()
req = RpcService.Request(); req.msg.api_id = API_ID_START_AI_CHAT; req.msg.body = json.dumps(body)
fut = cli.call_async(req); rclpy.spin_until_future_complete(n, fut)
print(fut.result().msg.status, fut.result().msg.body)
```

### 6.3 Example: deterministic French move parser (runs before the LLM)

```python
import re, chess

PIECES = {"roi": "K", "dame": "Q", "reine": "Q", "tour": "R", "fou": "B", "cavalier": "N", "pion": ""}
SQUARE = r"([a-h])\s*([1-8])"
# Whisper often writes letters phonetically: normalise the common cases
PHONETIC = {"bé": "b", "cé": "c", "dé": "d", "eu": "e", "ef": "f", "gé": "g", "ache": "h"}

def normalise(t: str) -> str:
    t = t.lower()
    for k, v in PHONETIC.items():
        t = re.sub(rf"\b{k}\b", v, t)
    return t

def parse_move_fr(text: str, board: chess.Board) -> chess.Move | None:
    t = normalise(text)
    if "petit roque" in t: return board.parse_san("O-O")
    if "grand roque" in t: return board.parse_san("O-O-O")
    piece = next((PIECES[w] for w in PIECES if re.search(rf"\b{w}\b", t)), None)
    squares = re.findall(SQUARE, t)
    if not squares:
        return None
    to_sq = chess.parse_square("".join(squares[-1]))
    from_sq = chess.parse_square("".join(squares[0])) if len(squares) >= 2 else None
    promo = next((chess.Piece.from_symbol(PIECES[w]).piece_type
                  for w in ("dame", "tour", "fou", "cavalier") if "promotion" in t and w in t), None)
    candidates = [m for m in board.legal_moves
                  if m.to_square == to_sq
                  and (from_sq is None or m.from_square == from_sq)
                  and (piece is None or board.piece_at(m.from_square).symbol().upper() == (piece or "P"))
                  and (promo is None or m.promotion == promo)]
    return candidates[0] if len(candidates) == 1 else None   # ambiguous → ask the player

INTENTS = {
    r"\b(abandonne|j'abandonne)\b": "resign",
    r"\b(nulle|partie nulle)\b": "offer_draw",
    r"\b(annule|reviens en arrière)\b": "undo",
    r"\b(à toi|ton tour|c'est à toi|j'ai joué)\b": "your_turn",
    r"\b(nouvelle partie|on recommence)\b": "new_game",
    r"\b(meilleur coup|conseil|aide-moi)\b": "hint",
}
```
In practice, the vision system (Fonction 1) will detect the human's move. The voice parser serves as **confirmation or fallback** ("j'ai joué cavalier f3") and handles meta-commands.

### 6.4 Example: French LLM prompt with game context and action tags

```text
Tu es CHESSMATE, un robot humanoïde Booster T1 qui joue aux échecs contre un humain.
Tu parles UNIQUEMENT en français, avec des phrases courtes (2 phrases max, c'est lu à voix haute).
Tu ne choisis JAMAIS les coups : le moteur d'échecs le fait. Tu commentes et tu expliques simplement.

ÉTAT DE LA PARTIE (fourni par le moteur, ne pas inventer) :
- FEN : {fen}
- Derniers coups : {last_moves_san}
- Coup du robot : {robot_move_san} — raison moteur : {pv_san}
- Évaluation : {eval_cp} centipions (positif = avantage robot)
- Événement : {event}   # echec | mat | pat | promotion | roque | capture | coup_illegal | aucun

ACTIONS : tu peux ajouter UNE action au début de ta réponse, au format 【[{"cmd":"<action>"}]】.
Actions autorisées : nod, shake_head, wave_hand, play_happy_sound, play_sad_sound, play_interested_sound, look_down.
Exemple : 【[{"cmd":"nod"}]】Joli coup, ton cavalier est bien placé !
```
The router extracts `【…】` with `re.findall(r"【(\[.*?\])】", reply)`, runs the gestures through the Loco/SDK API, and sends the remaining text to TTS.

### 6.5 Quick win while the full pipeline is built

Update `/opt/booster/RTCCli/custom_settings.toml` (back it up first, as the dossier explains) with a chess persona. The LLM side already works in French, so this gives a demo of French *text* answers on `/ai_subtitle` today:

```toml
system_prompt = """
Tu es CHESSMATE, un robot Booster T1 qui joue aux échecs. Réponds TOUJOURS en français, en 2 phrases maximum.
Si on te demande une action, utilise le format 【[{"cmd":"nod"}]】 avant ta réponse.
"""
welcome_message = "Bonjour, je suis Chessmate. Prêt pour une partie d'échecs ?"
locale = "global"
```

---

## 7. Use the robot's body during the game (cheap wins for CV08/CV09)

| Game event | Robot reaction (existing capability) |
|---|---|
| Player's turn starts | Head `look_down` towards the board; LEDs "listening" (`booster_light_service`) |
| Player speaks | `get_doa_angle` → turn head towards the player |
| Legal move recognised | `nod` |
| Illegal move | `shake_head` + "Ce coup n'est pas légal…" |
| Robot gives check / is winning | `play_interested_sound` / `play_happy_sound` |
| Robot loses | `play_sad_sound` |
| End of game | `wave_hand` / `handshake` |

Turn **face tracking off** (`enable_face_tracking: false`, or StopFaceTracking through the vision service) during manipulation, so the head does not move away from the board.

---

## 8. Risks and points of attention

- **Secrets in the backup:** `RTCCli/bin/config.json` contains an RTC app id and token, and `robot_info.txt` contains the serial number. `backup_booster/` (and the 4.5 GB tarball) is now listed in `.gitignore`. Never force-add it (`git add -f`).
- **Don't modify closed binaries or reuse Booster's cloud credentials** outside their software. Use our own API keys for any cloud service.
- **Firmware updates** (`UpdateEngine`, `Upgrade/*.run`) can overwrite `custom_settings.toml` and change the APIs. Keep our code in our own packages and keep a copy of our config in git.
- **Audio device conflicts:** `booster-audio`, `booster_rtc_cli` and `booster_lui` all want the mic. Stop Hi Chat (and the LUI ASR) while our pipeline runs, or go through `booster-audio`'s capture-stream API, which supports several clients.
- **Network:** the school network may block `openspeech.bytedance.com` / Volcengine RTC, and DDS only works on the internal subnet. A **local** ASR/TTS stack removes the network dependency (CdC §4 "conditions réseau de l'école").
- **Latency budget** (target < 2 s from end of speech to start of the answer): VAD end ~300 ms, whisper-small FR on Orin ~0.5–1 s, short LLM answer, Piper < 300 ms. Stream TTS sentence by sentence.

---

## 9. Next steps (ordered)

1. On the robot: run the commands in §6.1. Confirm `booster_*_service` exists, read the `AsrChunk` definition, and watch the `booster-rtc-cli` logs while Hi Chat runs.
2. Get the **Booster SDK** matching v1.6 and record the `api_id` values for AI chat, LUI (ASR/TTS), Loco (head/hand gestures) and audio.
3. Implement French voice recognition by following **§10** step by step. Then add Piper FR → `aplay` for the voice output (CV07).
4. Write `chess_game_node` (python-chess + Stockfish, UCI) and the French move/intent parser (§6.3). Unit-test it with transcripts from step 3.
5. Add the LLM node with game-state injection and action tags (§6.4).
6. Optional: run test B (§6.2, French `asr_config`) and test C (own Volcengine key with `language=fr-FR`) to decide whether a cloud path is worth keeping.
7. Later: switch audio I/O to `booster-audio` capture streams + `send_pcm_data` for AEC and barge-in, and package everything as a Booster agent.

---

## 10. First test: make the robot understand spoken French

### 10.1 Goal and scope

**Goal:** prove that the Booster T1 can turn spoken French into correct French text, and measure how well.
That is the first brick of CV06. The technical dossier showed that the built-in Hi Chat pipeline fails here: it transcribes French as Chinese.

**In scope:** microphone → voice detection → French speech recognition → text on a ROS 2 topic, plus a test protocol with numbers.
**Not in scope yet:** chess move parsing, LLM, speech output (TTS), gestures. They come after this test (§10.9).

The code is the package [`ros2_ws/src/chessmate_voice/`](../../ros2_ws/src/chessmate_voice/). Its README has the commands in short form.

### 10.2 How it works

```
 mic array ──PulseAudio──► [chessmate_asr node]
 (default source set         sounddevice: 16 kHz mono, 30 ms frames
  by load_device.sh)            │
                                ▼
                             VadSegmenter (webrtcvad): keeps only the parts where someone speaks,
                                │                      one chunk per phrase
                                ▼
                             faster-whisper, language="fr"  (runs on the robot, offline)
                                │
                                ▼
                             filters: drop noise / invented sentences
                                │
                                ▼
                        /chessmate/asr/text   {"text": "quel âge as-tu", "confidence": 0.86,
                                               "audio_s": 1.7, "asr_s": 0.9, "latency_s": 1.0}
```

| Choice | Why |
|---|---|
| **faster-whisper, local** | Good French out of the box, free, works without internet (school network), runs on the Jetson CPU. Booster's cloud ASR cannot do French (§2.5) |
| **One phrase at a time** (voice detection, then transcription) | Whisper is more accurate on a complete phrase than word by word, and the code stays simple |
| **webrtcvad** for voice detection | Tiny, no PyTorch needed. Silero VAD can replace it if noise is a problem (§10.8) |
| **Plain PulseAudio microphone** | Easiest way to start. Booster's echo-cancelled audio (§4.1) can replace it later |
| **No vocabulary hint by default** | We want to measure Whisper's *general* French. The `initial_prompt` parameter exists for later, e.g. for chess words |
| **WER (word error rate) test set** | Gives a number for CV06 instead of "it seems to work" |

### 10.3 The plan

| Step | Where | What you do | Done when |
|---|---|---|---|
| 1. Microphone | Robot | Record and play back your voice | `/tmp/test.wav` is clear |
| 2. Quick test | Robot | Install, run `asr_quicktest.py` with `base` and `small` | You see your French phrases transcribed and how long it takes |
| 3. Live ROS 2 node | Robot | Build the package, launch it, `ros2 topic echo` | Phrases you say appear on `/chessmate/asr/text` |
| 4. Record the test set | Robot | `record_dataset.py`: 28 phrases × several speakers × quiet/noisy | All wav files recorded |
| 5. Measure | Robot | `eval_asr.py` for each model | WER table in the test report; model chosen |

### 10.4 Steps 1 and 2: microphone and quick test

```bash
ssh booster@<robot-ip>
bash /opt/booster/RTCCli/bin/load_device.sh        # PulseAudio default source = mic array, sink = speaker
pactl list short sources                           # you should see a NationalChip (or iflytek) source
parecord --channels=1 --rate=16000 --format=s16le --file-format=wav /tmp/test.wav   # speak, then Ctrl+C
paplay /tmp/test.wav

# Install (once)
sudo apt install -y libportaudio2 portaudio19-dev python3-dev python3-venv python3-colcon-common-extensions
python3 -m venv --system-site-packages ~/chessmate_venv     # keeps access to the ROS python libs
source ~/chessmate_venv/bin/activate
pip install "numpy<2" faster-whisper sounddevice webrtcvad-wheels
mkdir -p ~/chessmate/models
python3 -c "from faster_whisper import WhisperModel as M; [M(m, download_root='$HOME/chessmate/models') for m in ('base','small')]"

# Quick test (no ROS): press Enter, speak French for 5 s, read the result
python3 <repo>/ros2_ws/src/chessmate_voice/tools/asr_quicktest.py base
python3 <repo>/ros2_ws/src/chessmate_voice/tools/asr_quicktest.py small
```
Notes:
- Do not start Hi Chat (LT+RT+X) during the tests: it would also answer.
- `"numpy<2"` keeps the venv compatible with the ROS Humble Python packages.
- The pip build of CTranslate2 (the engine behind faster-whisper) is CPU-only on the Jetson, so the code uses `device="cpu", compute_type="int8"`.
- Put the Jetson in its max-performance power mode for speed tests (`sudo nvpmodel -q`, `sudo jetson_clocks`).
- **The speed on the robot has not been measured yet.** This step is where we find out. Keep the smallest model that understands you well with an ASR time under ~1.5 s per phrase.

### 10.5 Step 3: live ROS 2 node

```bash
source /opt/ros/humble/setup.bash
source ~/chessmate_venv/bin/activate          # BEFORE colcon build (see setup.cfg below)
cd <repo>/ros2_ws && colcon build --symlink-install --packages-select chessmate_voice
source install/setup.bash
ros2 launch chessmate_voice voice.launch.py   # parameters in config/voice.yaml

# second terminal (same source lines):
ros2 topic echo /chessmate/asr/text
ros2 topic pub --once /chessmate/asr/enable std_msgs/msg/Bool "{data: false}"   # stop listening
ros2 topic pub --once /chessmate/asr/enable std_msgs/msg/Bool "{data: true}"    # listen again
```

Package files:

| File | Role |
|---|---|
| `chessmate_voice/vad.py` | Cuts the mic stream into phrases |
| `chessmate_voice/asr_node.py` | Mic → French text → `/chessmate/asr/text` |
| `chessmate_voice/filters.py` | Drops Whisper's invented sentences |
| `chessmate_voice/metrics.py` | WER / CER computation for the evaluation |
| `config/voice.yaml` | All parameters (model, language, VAD settings…) |
| `launch/voice.launch.py` | Starts the node with the config |
| `setup.cfg` | Its `[build_scripts] executable = /usr/bin/env python3` makes `ros2 run` use the venv's Python. Without it: `ModuleNotFoundError: faster_whisper` |
| `test/` | Unit tests (11, pass on PC): VAD logic, WER, hallucination filter |
| `tools/` | `asr_quicktest.py`, `phrases_fr.csv`, `record_dataset.py`, `eval_asr.py` |

### 10.6 How the code works

**`vad.py`: finding the phrases.**
- The audio comes in **30 ms frames** (480 samples). WebRTC VAD says "speech / not speech" for each one.
- **Start of a phrase:** the last 300 ms are kept in a ring buffer. When ≥ 80 % of them are speech, the phrase starts *including* those 300 ms, so the first syllable is not cut. A click or knock (a few frames) is ignored.
- **End of a phrase:** after 600 ms of silence (`end_silence_ms`), or after 8 s as a safety limit.
- `vad_aggressiveness` 0–3: higher = stricter about what counts as speech (3 for a noisy room).

**`asr_node.py`: three threads.** Knowing them avoids most bugs:

| Thread | Runs | Rule |
|---|---|---|
| Audio (`on_audio`, PortAudio callback) | Every 30 ms | Must return fast: only voice detection (microseconds), never Whisper or ROS calls. Puts finished phrases in a queue |
| ASR worker (`worker`) | When a phrase is queued | Runs Whisper (the slow part) and publishes the text |
| ROS executor (`rclpy.spin`) | On incoming messages | `/chessmate/asr/enable` and `/chessmate/tts/speaking` turn listening off and on |

A lock protects the shared state. The queue holds at most 3 phrases: if Whisper falls behind, new phrases are dropped with a warning instead of building up seconds of delay.

The heart of the worker:
```python
segments, _ = self.model.transcribe(
    audio, language=self.language, beam_size=self.beam_size, temperature=0.0,
    initial_prompt=self.initial_prompt, condition_on_previous_text=False, vad_filter=False)
segments = [s for s in segments if s.no_speech_prob < self.max_no_speech]  # runs here
text = " ".join(s.text.strip() for s in segments).strip()
if not text or is_hallucination(text):
    continue
confidence = float(np.exp(np.mean([s.avg_logprob for s in segments])))
```
- `language="fr"` forces French. Without it, Whisper guesses the language from the first seconds and can get it wrong on short phrases.
- `transcribe()` returns a **lazy generator**: the work happens when the list is built.
- `condition_on_previous_text=False`, `temperature=0.0`: each phrase is independent and decoded the same way every time, which avoids repeated or invented text.
- `no_speech_prob > 0.6` → that piece is probably noise and is removed.
- `is_hallucination()`: on silence, French Whisper sometimes writes subtitle credits ("Sous-titres réalisés par la communauté d'Amara.org"). These are dropped.
- `confidence` = the average probability of each word piece (0–1). It is published so later nodes can ask "tu peux répéter ?" when it is low.
- `/chessmate/tts/speaking` is not used yet. It is there so the robot won't transcribe its own voice once it can speak (the PulseAudio mic has no echo cancellation).

**`metrics.py`: how the score is computed.**
- Both texts are normalized: lower case, no punctuation, apostrophes split words ("l'école" → "l école").
- **WER** = (substituted + deleted + inserted words) / words actually said. 0 % = perfect; "je suis un rabot" for "je suis un robot" = 25 %.
- Accents count: "echecs" for "échecs" is an error, because the text would be wrong for the LLM later.
- Numbers: Whisper writes "22", not "vingt-deux", so the test phrases use digits.

### 10.7 Steps 4 and 5: test protocol (CV06, French understanding)

1. **Phrases:** [`tools/phrases_fr.csv`](../../ros2_ws/src/chessmate_voice/tools/phrases_fr.csv) has 28 everyday French phrases in 4 categories:

   | Category | Examples | Why |
   |---|---|---|
   | `short` (8) | "oui", "arrête", "tu peux répéter" | Short commands are hardest for VAD + ASR |
   | `question` (8) | "quel âge as-tu", "qui t'a fabriqué" | What players will ask the robot |
   | `sentence` (8) | "le robot lève le bras droit puis le bras gauche" | Longer natural speech |
   | `numbers` (4) | "j'ai 22 ans", "compte jusqu'à 10" | Number formatting |

   Add or change phrases as needed. Keep the columns `id,category,text`.
2. **Record with the robot's microphone**, standing where a player will stand (~1 m in front of the robot). Use at least 3 different voices × 2 conditions: quiet room, and people talking nearby:
   ```bash
   cd <repo>/ros2_ws/src/chessmate_voice
   python3 tools/record_dataset.py tools/phrases_fr.csv ~/chessmate/dataset thomas quiet
   python3 tools/record_dataset.py tools/phrases_fr.csv ~/chessmate/dataset thomas noisy
   ```
   Each phrase is recorded for 5 s after pressing Enter. An interrupted session resumes where it stopped.
3. **Evaluate** each model on the same recordings:
   ```bash
   PYTHONPATH=. python3 tools/eval_asr.py tools/phrases_fr.csv ~/chessmate/dataset base
   PYTHONPATH=. python3 tools/eval_asr.py tools/phrases_fr.csv ~/chessmate/dataset small
   ```
   Output: WER and % of perfect phrases per speaker/condition and per category, ASR time (median/max), and the 15 worst phrases with what was heard.
4. **Live check** with the ROS node (§10.5): 5 minutes of free conversation, and note
   - phrases missed,
   - **false triggers** (text published while nobody spoke to the robot),
   - delay felt between end of speech and text (`latency_s` in the message).
5. **Proposed targets.** The CdC says levels are set during the project, so agree on them with the supervisor:

   | Metric | Quiet | Noisy |
   |---|---|---|
   | WER (all phrases) | ≤ 15 % | ≤ 25 % |
   | `short` phrases understood perfectly | ≥ 90 % | ≥ 80 % |
   | End of speech → text (median) | ≤ 1.5 s | ≤ 1.5 s |
   | False triggers (5 min, background talk) | 0–1 | ≤ 3 |

6. **Report:** the tables from `eval_asr.py` for each model, the chosen model and why, and a comparison with Hi Chat (which transcribes French as Chinese).

### 10.8 Troubleshooting and improvements

| Symptom | Fix |
|---|---|
| `ModuleNotFoundError: faster_whisper` with `ros2 run`/`launch` | Activate the venv **before** `colcon build`, and keep the `[build_scripts]` block in `setup.cfg` |
| Silence / wrong microphone | Run `load_device.sh`; list devices with `python3 -m sounddevice`; set `input_device` |
| `Invalid sample rate` | `input_device: "pulse"` (PulseAudio resamples to 16 kHz) |
| End of phrase cut | `end_silence_ms: 800` |
| Noise or background talk starts phrases | `vad_aggressiveness: 3`; turn listening off with `/chessmate/asr/enable` when not needed |
| Short words missed ("oui") | `min_utterance_ms: 250` |
| Too slow | Smaller model (`base`); Jetson max power mode; GPU option below |
| "ASR is lagging, utterance dropped" | Whisper is slower than speech: same fixes as "too slow" |
| Invented sentences still appear | Add them to `HALLUCINATIONS` in `filters.py` (+ a test) |

If the targets are not met:
1. **Bigger model on the GPU:** whisper.cpp built with CUDA, or a CUDA build of CTranslate2, makes `medium` fast enough.
2. **Silero VAD** instead of webrtcvad: better in noise (needs onnxruntime).
3. **Booster's echo-cancelled audio** (§4.1, `booster-audio` capture stream "naec"): cleaner sound, and later the robot can listen while it talks.
4. **Push-to-talk** on a controller button (`/button_event`) for very noisy demo rooms.
5. **Cloud ASR** (Azure, Google, Deepgram…) as a comparison point, if the school network allows it.

### 10.9 After this test

Once French is understood reliably, the next steps build on `/chessmate/asr/text`:
1. **Speech output in French** (Piper, §5), publishing `/chessmate/tts/speaking` so the ASR node mutes itself.
2. **Understanding chess phrases:** a parser for moves and commands ("cavalier f3", "j'abandonne"), checked against legal moves with python-chess (idea in §6.3). The `initial_prompt` parameter can then bias Whisper toward chess words.
3. **LLM dialogue** for everything that is not a game command (§6.4).
