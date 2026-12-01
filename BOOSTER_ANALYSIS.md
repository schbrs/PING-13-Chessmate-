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
6. **§10 is the step-by-step plan for French voice recognition**, with the full code (already unit-tested for the parser and VAD parts).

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
| ⭐⭐ | `BoosterAudio/bin/booster-audio` | Audio service: echo cancellation (AEC), voice direction (DOA), PCM playback, capture streams (`rt/booster/audio/*`) | Phase 2 of §10: clean mic audio + interrupting the robot while it speaks |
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

## 10. Voice recognition (French): implementation plan and code

### 10.1 What we build and why

```
 mic array ──PulseAudio──► [chessmate_asr]                               [chessmate_intent]
 (default source set       sounddevice 16 kHz mono                       french_chess.classify()
  by load_device.sh)         │                                             ▲            │
                             ▼                                             │            ▼
                           VadSegmenter (webrtcvad)  ──utterance──►  faster-whisper   /chessmate/intent
                           cuts speech into phrases                  language="fr"    {"type":"move","uci":"g1f3"}
                             ▲            ▲                            │              {"type":"command","name":"resign"}
   /chessmate/asr/enable ────┘            │                            ▼              {"type":"chat"} → LLM
   (game: human's turn)     /chessmate/tts/speaking            /chessmate/asr/text
                            (TTS: mute while robot talks)      {"text":"cavalier f3","confidence":0.83,...}
                                                                       ▲
                                                 /chessmate/game/fen ──┘ (board, for legality)
```

Design choices:

| Choice | Why |
|---|---|
| **Local ASR (faster-whisper)** | Works offline (school network), good French, free. Booster's cloud ASR cannot do French (§2.5) |
| **VAD + whole-phrase transcription** (not word-by-word streaming) | Chess phrases are short (1–3 s). Whisper is more accurate on a complete phrase, and the code stays simple |
| **webrtcvad** first | Tiny, no PyTorch on the robot. Silero VAD can replace it later if noise is a problem (§10.14) |
| **`initial_prompt` with chess words** | Pushes Whisper toward "cavalier f3" instead of "cavalier et f3" or "c'est 3" |
| **Deterministic French parser before any LLM** | Moves must be exact and legal. Regex + python-chess is predictable and testable. The LLM only handles chat (CdC: separate game information from conversation) |
| **Mute while the robot speaks** | The PulseAudio mic has no echo cancellation, so the robot would hear itself. Phase 2 switches to `booster-audio` AEC |
| **`std_msgs/String` + JSON** | No custom interface package to build while we iterate. Move to a `chessmate_interfaces` package once the format is stable |
| **Pure-Python `french_chess.py`** (no ROS) | The parser can be developed and unit-tested on any laptop, in parallel with the robot work |

### 10.2 The plan

| Step | Where | Deliverable | Done when |
|---|---|---|---|
| 1. Check the microphone | Robot | A clean 16 kHz recording of your voice | You can hear yourself clearly in `/tmp/test.wav` |
| 2. Install + quick test | Robot | `asr_quicktest.py` working; ASR time noted for `base` and `small` | "cavalier f3" is transcribed correctly from ~1 m, in < 1.5 s |
| 3. French parser + tests | **Any laptop** (in parallel with 1–2) | `french_chess.py` + `test_french_chess.py` | `pytest` is green (already true: 19 tests pass) |
| 4. ROS 2 package | Robot | `chessmate_voice` package: `asr_node` + `intent_node` + launch | Saying "cavalier f3" prints `move g1f3` on `/chessmate/intent` |
| 5. Integration | Robot | Game node publishes FEN + enable, TTS node publishes speaking | Robot does not react to its own voice. It listens only on the human's turn |
| 6. CV06 test protocol | Robot | Dataset + `eval_asr.py` report | Accuracy table in the test report (targets in §10.12) |
| 7. Improvements (if needed) | Robot | Vosk grammar / AEC / GPU / push-to-talk | Targets met in noisy conditions |

### 10.3 Step 1: check the microphone (robot)

```bash
ssh booster@<robot-ip>
bash /opt/booster/RTCCli/bin/load_device.sh        # sets PulseAudio default source = mic array, sink = speaker
pactl list short sources                           # you should see a NationalChip (or iflytek) source
parecord --channels=1 --rate=16000 --format=s16le --file-format=wav /tmp/test.wav   # speak, then Ctrl+C
paplay /tmp/test.wav                               # play it back on the robot speaker
```
Do not start Hi Chat (LT+RT+X) during our tests: it would also answer the player.

### 10.4 Step 2: install and quick test (robot)

```bash
sudo apt install -y libportaudio2 portaudio19-dev python3-dev python3-venv python3-colcon-common-extensions
python3 -m venv --system-site-packages ~/chessmate_venv     # system site-packages: keeps access to ROS python libs
source ~/chessmate_venv/bin/activate
pip install "numpy<2" faster-whisper sounddevice webrtcvad-wheels python-chess pytest
# "numpy<2": stay compatible with the ROS Humble Python packages.
# On the Jetson (aarch64), the pip build of CTranslate2 is CPU-only, so we use device="cpu", compute_type="int8".

# Download the models once (needs internet; or download on a PC and copy the folder with scp):
mkdir -p ~/chessmate/models
python3 -c "from faster_whisper import WhisperModel as M; [M(m, download_root='$HOME/chessmate/models') for m in ('base','small')]"

sudo nvpmodel -q          # check the Jetson power mode: use the max-performance mode for tests (sudo jetson_clocks)
```

`tools/asr_quicktest.py` (no ROS: checks quality and speed):
```python
"""Step 2 smoke test, no ROS: python3 asr_quicktest.py [model] [seconds]
Press Enter, speak, read the transcription and the time it took."""
import sys
import time

import sounddevice as sd
from faster_whisper import WhisperModel

SR = 16000
MODEL = sys.argv[1] if len(sys.argv) > 1 else "small"
SECONDS = float(sys.argv[2]) if len(sys.argv) > 2 else 4.0
PROMPT = "Partie d'échecs. Cavalier f3, fou c4, dame d1, pion e4, petit roque, échec."

t0 = time.monotonic()
model = WhisperModel(MODEL, device="cpu", compute_type="int8")
print(f"model '{MODEL}' loaded in {time.monotonic() - t0:.1f} s")

while True:
    input(f"\n[Entrée] puis parle pendant {SECONDS:.0f} s... ")
    audio = sd.rec(int(SECONDS * SR), samplerate=SR, channels=1, dtype="float32")
    sd.wait()
    t0 = time.monotonic()
    segments, _ = model.transcribe(audio[:, 0], language="fr", beam_size=5, initial_prompt=PROMPT)
    text = " ".join(s.text.strip() for s in segments)   # transcription really runs here
    print(f"[{time.monotonic() - t0:.2f} s] {text}")
```

How to choose the model: run it with `base`, then with `small`, and say 10 phrases each ("cavalier f3", "pion e2 en e4", "petit roque", "j'abandonne", "quel temps fait-il"…).
Take the **smallest model that gets the moves right** with an ASR time under ~1.5 s. If even `base` is too slow, see the GPU option in §10.14.
(The speed on the Orin CPU has not been measured yet. This step measures it.)

### 10.5 Step 4: ROS 2 package layout

> **The package exists in the repo:** [`ros2_ws/src/chessmate_voice/`](ros2_ws/src/chessmate_voice/), with build and run steps in its README.
> The code below is the same as those files. If they ever differ, the files in the repo are the reference.
> With the repo cloned on the robot, build from `<repo>/ros2_ws` instead of `~/chessmate_ws`.

```
ros2_ws/src/chessmate_voice/
├── package.xml
├── setup.py
├── setup.cfg
├── resource/chessmate_voice                 (empty file, required by ament_python)
├── config/voice.yaml
├── launch/voice.launch.py
├── chessmate_voice/
│   ├── __init__.py                          (empty)
│   ├── vad.py            ← speech segmentation
│   ├── vocab.py          ← Whisper prompt + hallucination filter
│   ├── asr_node.py       ← mic → text
│   ├── french_chess.py   ← text → move / command / chat (pure Python)
│   └── intent_node.py    ← ROS wrapper of french_chess
├── test/
│   ├── test_french_chess.py
│   └── test_vad.py
└── tools/
    ├── asr_quicktest.py
    ├── record_dataset.py
    └── eval_asr.py
```

`package.xml`:
```xml
<?xml version="1.0"?>
<package format="3">
  <name>chessmate_voice</name>
  <version>0.1.0</version>
  <description>French voice recognition for CHESSMATE (Booster T1)</description>
  <maintainer email="team@example.com">PING CHESSMATE</maintainer>
  <license>MIT</license>
  <exec_depend>rclpy</exec_depend>
  <exec_depend>std_msgs</exec_depend>
  <test_depend>python3-pytest</test_depend>
  <export><build_type>ament_python</build_type></export>
</package>
```

`setup.py`:
```python
from glob import glob
from setuptools import setup

package_name = "chessmate_voice"
setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
        (f"share/{package_name}/launch", glob("launch/*.py")),
        (f"share/{package_name}/config", glob("config/*.yaml")),
    ],
    install_requires=["setuptools"],
    entry_points={"console_scripts": [
        "asr_node = chessmate_voice.asr_node:main",
        "intent_node = chessmate_voice.intent_node:main",
    ]},
)
```

`setup.cfg`. The last block matters: without it, `ros2 run` starts the nodes with `/usr/bin/python3`, which cannot see the venv packages (`ModuleNotFoundError: faster_whisper`):
```ini
[develop]
script_dir=$base/lib/chessmate_voice
[install]
install_scripts=$base/lib/chessmate_voice
[build_scripts]
executable = /usr/bin/env python3
```

### 10.6 `vad.py`: cutting the audio into phrases

How it works:
- The audio arrives in **30 ms frames** (480 samples, 960 bytes). WebRTC VAD answers "speech / not speech" for each frame.
- **Start:** a ring buffer holds the last 300 ms (10 frames). When ≥ 80 % of them are speech, the phrase starts, **including those 300 ms** so the first syllable is kept. A single click or knock (a few frames) does not start a phrase.
- **End:** after `end_silence_ms` (600 ms) of non-speech, or after 8 s (a safety cut), the phrase is returned.
- `aggressiveness` 0–3: higher = stricter about what counts as speech (use 3 in a noisy room).

```python
"""Cuts a 16 kHz mono int16 stream into utterances with WebRTC VAD."""
import collections

import webrtcvad

SAMPLE_RATE = 16000
FRAME_MS = 30                                          # webrtcvad accepts 10, 20 or 30 ms
FRAME_BYTES = SAMPLE_RATE * FRAME_MS // 1000 * 2       # 480 samples * 2 bytes = 960


class VadSegmenter:
    def __init__(self, aggressiveness=2, preroll_ms=300, start_ratio=0.8,
                 end_silence_ms=600, max_utterance_s=8.0):
        self.vad = webrtcvad.Vad(aggressiveness)        # 0 = permissive ... 3 = strict
        self.ring = collections.deque(maxlen=preroll_ms // FRAME_MS)
        self.start_count = int(self.ring.maxlen * start_ratio)
        self.end_frames = end_silence_ms // FRAME_MS
        self.max_frames = int(max_utterance_s * 1000 / FRAME_MS)
        self.reset()

    def reset(self):
        self.ring.clear()
        self.frames = []
        self.in_speech = False
        self.silent = 0

    def push(self, frame: bytes):
        """Feed one 30 ms frame. Returns the utterance bytes when it ends, else None."""
        speech = self.vad.is_speech(frame, SAMPLE_RATE)
        if not self.in_speech:
            self.ring.append((frame, speech))
            if sum(s for _, s in self.ring) >= self.start_count:
                self.in_speech = True                    # keep the pre-roll: no cut first syllable
                self.frames = [f for f, _ in self.ring]
                self.ring.clear()
                self.silent = 0
            return None
        self.frames.append(frame)
        self.silent = 0 if speech else self.silent + 1
        if self.silent >= self.end_frames or len(self.frames) >= self.max_frames:
            utterance = b"".join(self.frames)
            self.reset()
            return utterance
        return None
```

### 10.7 `vocab.py`: vocabulary hint and hallucination filter

On silence or noise, Whisper sometimes "hears" subtitle credits from its training data ("Sous-titres réalisés par la communauté d'Amara.org"). This is a known problem in French. We drop those texts.

```python
"""Vocabulary shared by the ASR node and the evaluation tools."""

# Whisper's initial_prompt biases the decoder toward these spellings
# (otherwise it may write "cavalier et f3" or "c'est 3").
CHESS_PROMPT = (
    "Partie d'échecs. Cavalier f3, fou c4, dame d1, tour a1, roi e1, pion e4, "
    "e2 en e4, petit roque, grand roque, échec, prend, promotion en dame. "
    "J'abandonne. Annule. À toi."
)

# Whisper (French) invents these sentences on silence or noise: drop them.
HALLUCINATIONS = (
    "amara.org", "sous-titres", "sous-titrage", "merci d'avoir regardé",
    "abonnez-vous", "merci de votre attention",
)
```

### 10.8 `asr_node.py`: microphone → text

Three threads run in this node. Understanding them avoids most bugs:

| Thread | Runs | Rule |
|---|---|---|
| **Audio** (PortAudio callback `on_audio`) | Every 30 ms | Must return fast: only VAD (microseconds), never Whisper, never ROS calls. Hands finished phrases to a queue |
| **ASR worker** (`worker`) | When a phrase is in the queue | Runs Whisper (the slow part) and publishes the result |
| **ROS executor** (`rclpy.spin`) | On incoming messages | `on_enable` / `on_speaking` switch listening on and off |

A `threading.Lock` protects the shared state (VAD, buffer, flags). The queue holds at most 3 phrases. If Whisper is too slow, new phrases are **dropped with a warning** instead of piling up seconds of delay.

The output is filtered:
- `no_speech_prob` > 0.6 → that segment is probably noise and is removed.
- Known hallucinations → dropped.
- `confidence = exp(mean(avg_logprob))` ≈ the average probability of each token (0–1). `intent_node` uses it to ask "tu peux répéter ?" instead of playing a doubtful move.

```python
"""Microphone -> VAD -> faster-whisper (French) -> /chessmate/asr/text (JSON in std_msgs/String)."""
import json
import queue
import threading
import time

import numpy as np
import rclpy
import sounddevice as sd
from faster_whisper import WhisperModel
from rclpy.node import Node
from std_msgs.msg import Bool, String

from chessmate_voice.vad import FRAME_BYTES, SAMPLE_RATE, VadSegmenter
from chessmate_voice.vocab import CHESS_PROMPT, HALLUCINATIONS


class AsrNode(Node):
    def __init__(self):
        super().__init__("chessmate_asr")
        params = {
            "model": "small", "device": "cpu", "compute_type": "int8", "model_dir": "",
            "input_device": "", "vad_aggressiveness": 2, "end_silence_ms": 600,
            "min_utterance_ms": 400, "max_no_speech_prob": 0.6, "post_tts_holdoff_s": 0.4,
        }
        for name, default in params.items():
            self.declare_parameter(name, default)
        p = lambda name: self.get_parameter(name).value  # noqa: E731

        self.min_utt_bytes = int(SAMPLE_RATE * 2 * p("min_utterance_ms") / 1000)
        self.max_no_speech = p("max_no_speech_prob")
        self.holdoff = p("post_tts_holdoff_s")

        t0 = time.monotonic()
        self.model = WhisperModel(p("model"), device=p("device"), compute_type=p("compute_type"),
                                  download_root=p("model_dir") or None)
        self.get_logger().info(f"Whisper '{p('model')}' loaded in {time.monotonic() - t0:.1f} s")

        self.pub = self.create_publisher(String, "/chessmate/asr/text", 10)
        self.create_subscription(Bool, "/chessmate/asr/enable", self.on_enable, 10)
        self.create_subscription(Bool, "/chessmate/tts/speaking", self.on_speaking, 10)

        # State shared between the audio thread, the ROS callbacks and the ASR worker.
        self.lock = threading.Lock()
        self.enabled = True
        self.robot_speaking = False
        self.muted_until = 0.0
        self.seg = VadSegmenter(p("vad_aggressiveness"), end_silence_ms=p("end_silence_ms"))
        self.buf = bytearray()
        self.jobs = queue.Queue(maxsize=3)
        threading.Thread(target=self.worker, daemon=True).start()

        self.stream = sd.RawInputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME_BYTES // 2,
            device=p("input_device") or None, callback=self.on_audio)
        self.stream.start()
        self.get_logger().info("Listening (fr)...")

    # --- ROS callbacks -------------------------------------------------------------
    def on_enable(self, msg: Bool):
        with self.lock:
            self.enabled = msg.data
            if not msg.data:
                self.seg.reset()
                self.buf.clear()

    def on_speaking(self, msg: Bool):
        # No echo cancellation on the plain PulseAudio mic: do not listen to ourselves.
        with self.lock:
            self.robot_speaking = msg.data
            if msg.data:
                self.seg.reset()
                self.buf.clear()
            else:
                self.muted_until = time.monotonic() + self.holdoff

    # --- Audio thread (PortAudio): keep it short, no Whisper and no ROS calls here ---
    def on_audio(self, indata, frames, time_info, status):
        with self.lock:
            if not self.enabled or self.robot_speaking or time.monotonic() < self.muted_until:
                return
            self.buf.extend(bytes(indata))
            while len(self.buf) >= FRAME_BYTES:
                frame = bytes(self.buf[:FRAME_BYTES])
                del self.buf[:FRAME_BYTES]
                utterance = self.seg.push(frame)
                if utterance and len(utterance) >= self.min_utt_bytes:
                    try:
                        self.jobs.put_nowait((time.monotonic(), utterance))
                    except queue.Full:
                        self.get_logger().warn("ASR is lagging, utterance dropped")

    # --- ASR worker thread ---------------------------------------------------------
    def worker(self):
        while rclpy.ok():
            t_end, utterance = self.jobs.get()
            audio = np.frombuffer(utterance, dtype=np.int16).astype(np.float32) / 32768.0
            t0 = time.monotonic()
            segments, _ = self.model.transcribe(
                audio, language="fr", beam_size=5, temperature=0.0,
                initial_prompt=CHESS_PROMPT, condition_on_previous_text=False, vad_filter=False)
            segments = [s for s in segments if s.no_speech_prob < self.max_no_speech]  # runs here
            asr_s = time.monotonic() - t0
            text = " ".join(s.text.strip() for s in segments).strip()
            if not text or any(h in text.lower() for h in HALLUCINATIONS):
                self.get_logger().debug(f"dropped: {text!r}")
                continue
            confidence = float(np.exp(np.mean([s.avg_logprob for s in segments])))
            payload = {
                "text": text,
                "confidence": round(confidence, 3),
                "audio_s": round(len(audio) / SAMPLE_RATE, 2),
                "asr_s": round(asr_s, 2),
                "latency_s": round(time.monotonic() - t_end, 2),   # end of speech -> text
            }
            self.pub.publish(String(data=json.dumps(payload, ensure_ascii=False)))
            self.get_logger().info(f"[{asr_s:.2f} s] {text}  (conf {confidence:.2f})")


def main():
    rclpy.init()
    node = AsrNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.stream.stop()
        node.destroy_node()
        rclpy.try_shutdown()
```
Notes:
- `model.transcribe()` returns a **lazy generator**. Nothing is computed until the list comprehension reads it, which is why the timing is taken after that line.
- `condition_on_previous_text=False` and `temperature=0.0`: each phrase is independent and decoded the same way every time. This avoids Whisper repeating or inventing text.
- `input_device` empty = PulseAudio default source (set by `load_device.sh`). If you get "Invalid sample rate", set it to `"pulse"` so PulseAudio resamples to 16 kHz.

### 10.9 `french_chess.py`: text → move, command or chat

How it works:
1. **`tokenize`**: lower-case; split "e4" / "E-4" / "exd5" into "e 4" / "e x d 5"; remove punctuation.
2. **`find_squares`**: a square = a *letter word* followed by a *number word*. Letters accept spoken/mis-transcribed forms ("dé", "gé", "ache"…) and numbers accept words ("quatre"). "de" and "ce" are **not** letters, because they are ordinary French words.
3. **`parse_move`**: filter the **legal moves** of the current board by destination square, origin square (if said), piece ("cavalier"…), capture ("prend") and promotion. Result:
   - one candidate → `move`;
   - several → `ambiguous` (the robot asks "quel cavalier ?");
   - none → `illegal`.
   Using legal moves means we never accept an impossible move, even if the transcription is a bit wrong. Rules: "e4" alone = pawn move (chess convention); castling with "petit/grand roque"; promotion to queen by default.
4. **`classify`**: priority commands (stop/undo/resign) → move → other commands → `chat` (forwarded to the LLM).
   A long sentence with only one bare square ("il y a 3 pièces") is treated as chat, not as the move a3.

```python
"""French chess phrase parser. Pure Python + python-chess, no ROS: unit-test it on any PC."""
import re

import chess

PIECES = {"roi": chess.KING, "dame": chess.QUEEN, "reine": chess.QUEEN, "tour": chess.ROOK,
          "fou": chess.BISHOP, "cavalier": chess.KNIGHT, "pion": chess.PAWN}

# Spoken / mis-transcribed forms of the file letters. "de" and "ce" are deliberately
# absent: they are common French words. A letter only counts if a number follows it.
LETTERS = {"a": "a", "ah": "a", "b": "b", "bé": "b", "c": "c", "cé": "c", "d": "d", "dé": "d",
           "e": "e", "eu": "e", "f": "f", "ef": "f", "effe": "f", "g": "g", "gé": "g",
           "h": "h", "ache": "h", "hache": "h"}
NUMBERS = {"1": 1, "un": 1, "2": 2, "deux": 2, "3": 3, "trois": 3, "4": 4, "quatre": 4,
           "5": 5, "cinq": 5, "6": 6, "six": 6, "7": 7, "sept": 7, "8": 8, "huit": 8}
CAPTURE = {"prend", "prends", "mange", "manges", "capture", "x"}

# (name, regex on the lower-cased text). First match wins.
COMMANDS = [
    ("stop", r"\b(stop|arrête|tais-toi)\b"),
    ("undo", r"\b(annule|annuler|reviens en arrière|retour en arrière)\b"),
    ("resign", r"\b(j'abandonne|abandonne|abandon)\b"),
    ("draw", r"\b(nulle|match nul|partie nulle)\b"),
    ("new_game", r"\b(nouvelle partie|on recommence|recommencer)\b"),
    ("hint", r"\b(conseil|indice|aide-moi|aide moi|meilleur coup)\b"),
    ("repeat", r"\b(répète|répéter|pardon)\b"),
    ("yes", r"^\s*(oui|ouais|exactement|d'accord|c'est ça)\b"),
    ("no", r"^\s*(non|pas du tout)\b"),
    ("my_move_done", r"\b(à toi|à ton tour|c'est à toi|j'ai joué|j'ai fini)\b"),
]
PRIORITY_COMMANDS = {"stop", "undo", "resign"}  # win even if the sentence contains a square


def tokenize(text: str) -> list[str]:
    t = text.lower().replace("’", "'")
    t = re.sub(r"\b([a-h])x([a-h][1-8])\b", r"\1 x \2", t)    # "exd5"       -> "e x d5"
    t = re.sub(r"\b([a-h])\s*-?\s*([1-8])\b", r" \1 \2 ", t)  # "E4", "f-3"  -> "e 4", "f 3"
    t = re.sub(r"[^\w\s]", " ", t)                             # punctuation and apostrophes
    return t.split()


def find_squares(tokens: list[str]) -> list[int]:
    squares, i = [], 0
    while i < len(tokens) - 1:
        letter, number = LETTERS.get(tokens[i]), NUMBERS.get(tokens[i + 1])
        if letter and number:
            squares.append(chess.parse_square(f"{letter}{number}"))
            i += 2
        else:
            i += 1
    return squares


def _result(cands: list[chess.Move], board: chess.Board, squares=()) -> dict:
    if not cands:
        return {"type": "illegal", "squares": [chess.square_name(s) for s in squares]}
    if len(cands) == 1:
        return {"type": "move", "uci": cands[0].uci(), "san": board.san(cands[0])}
    return {"type": "ambiguous", "candidates": [m.uci() for m in cands],
            "san": [board.san(m) for m in cands]}


def parse_move(text: str, board: chess.Board) -> dict:
    """Return {"type": "move"|"ambiguous"|"illegal"|"none", ...} for the side to move."""
    toks = tokenize(text)
    legal = list(board.legal_moves)

    if "roque" in toks:
        side = "petit" if "petit" in toks else "grand" if "grand" in toks else None
        cands = [m for m in legal if board.is_castling(m)
                 and (side is None or board.is_kingside_castling(m) == (side == "petit"))]
        return _result(cands, board)

    squares = find_squares(toks)
    if not squares:
        return {"type": "none"}

    pieces = [PIECES[t] for t in toks if t in PIECES]
    mover = pieces[0] if pieces else None
    promo = None
    if any(t.startswith(("promo", "promu")) for t in toks):
        options = [p for p in pieces if p in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT)]
        promo = options[-1] if options else chess.QUEEN
        if len(pieces) == 1 and mover == promo:   # "promotion cavalier e8": the mover is a pawn
            mover = chess.PAWN
    capture = any(t in CAPTURE for t in toks)

    # A long sentence with a single bare square ("il y a 3 pièces") is chat, not a move.
    if mover is None and len(squares) == 1 and not capture and len(toks) > 5:
        return {"type": "none"}

    to_sq = squares[-1]
    from_sq = squares[0] if len(squares) >= 2 else None
    cands = [m for m in legal
             if m.to_square == to_sq
             and (from_sq is None or m.from_square == from_sq)
             and (mover is None or board.piece_type_at(m.from_square) == mover)
             and (not capture or board.is_capture(m))
             and m.promotion in (None, promo or chess.QUEEN)]
    if mover is None and from_sq is None:          # chess convention: "e4" alone = pawn move
        pawn_moves = [m for m in cands if board.piece_type_at(m.from_square) == chess.PAWN]
        cands = pawn_moves or cands
    return _result(cands, board, squares)


def classify(text: str, board: chess.Board) -> dict:
    """Priority command > move > other command > chat (sent to the LLM)."""
    low = text.lower().replace("’", "'")
    cmd = next((name for name, rx in COMMANDS if re.search(rx, low)), None)
    if cmd in PRIORITY_COMMANDS:
        return {"type": "command", "name": cmd}
    move = parse_move(text, board)
    if move["type"] != "none":
        return move
    if cmd:
        return {"type": "command", "name": cmd}
    return {"type": "chat"}
```

`test/test_french_chess.py`. **All 19 cases pass** (python-chess 1.11, pytest). Add a test case every time the evaluation (§10.12) finds a new mistranscription:
```python
import chess
import pytest

from chessmate_voice.french_chess import classify

START = chess.Board()


@pytest.mark.parametrize("text, uci", [
    ("e4", "e2e4"),
    ("Pion E2 en E4.", "e2e4"),
    ("cavalier f3", "g1f3"),
    ("Cavalier en F-3", "g1f3"),
    ("dé quatre", "d2d4"),
    ("J'ai joué cavalier c3", "b1c3"),
])
def test_moves_from_start(text, uci):
    r = classify(text, START)
    assert r["type"] == "move" and r["uci"] == uci


def test_castling():
    b = chess.Board()
    for san in ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]:
        b.push_san(san)
    assert classify("petit roque", b)["uci"] == "e1g1"


def test_capture():
    b = chess.Board("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 2")
    assert classify("e prend d5", b)["uci"] == "e4d5"
    assert classify("exd5", b)["uci"] == "e4d5"


def test_promotion():
    b = chess.Board("8/4P3/8/8/8/8/k7/4K3 w - - 0 1")
    assert classify("e8 promotion cavalier", b)["uci"] == "e7e8n"
    assert classify("pion e8", b)["uci"] == "e7e8q"      # queen by default


def test_ambiguous():
    b = chess.Board("rnbqkbnr/pppppppp/8/8/3P4/5N2/PPP1PPPP/RNBQKB1R w KQkq - 0 1")
    r = classify("cavalier d2", b)
    assert r["type"] == "ambiguous" and set(r["candidates"]) == {"b1d2", "f3d2"}


def test_illegal():
    assert classify("cavalier e5", START)["type"] == "illegal"


@pytest.mark.parametrize("text, name", [
    ("J'abandonne", "resign"),
    ("annule mon coup", "undo"),
    ("c'est à toi", "my_move_done"),
    ("Oui", "yes"),
    ("tu peux me donner un conseil ?", "hint"),
])
def test_commands(text, name):
    assert classify(text, START) == {"type": "command", "name": name}


@pytest.mark.parametrize("text", [
    "Quel temps fait-il aujourd'hui ?",
    "il y a 3 pièces sur la table",
    "C'est quoi ton nom ?",
])
def test_chat(text):
    assert classify(text, START) == {"type": "chat"}
```

`test/test_vad.py` checks the segmentation logic with a scripted VAD, so no microphone or webrtcvad is needed (4 tests, all pass):
```python
import sys
import types

sys.modules.setdefault("webrtcvad", types.SimpleNamespace(Vad=lambda a: None))
from chessmate_voice.vad import FRAME_BYTES, VadSegmenter  # noqa: E402


def run(pattern):
    seg = VadSegmenter()
    it = iter(pattern)
    seg.vad = types.SimpleNamespace(is_speech=lambda f, sr: next(it))
    out = []
    for _ in pattern:
        u = seg.push(b"\0" * FRAME_BYTES)
        if u:
            out.append(len(u) // FRAME_BYTES)
    return out


def test_silence_gives_nothing():
    assert run([False] * 100) == []


def test_one_utterance():
    # 20 silence, 30 speech, 25 silence -> starts after 8 voiced frames, ends after 20 silent
    frames = run([False] * 20 + [True] * 30 + [False] * 25)
    assert len(frames) == 1
    assert frames[0] == 10 + 22 + 20   # 10 pre-roll + remaining 22 speech + 20 silent frames


def test_short_click_ignored():
    assert run([False] * 10 + [True] * 3 + [False] * 50) == []


def test_max_length_cut():
    frames = run([True] * 600)
    assert frames and frames[0] == int(8000 / 30)
```
Run on any PC: `pip install python-chess pytest` then `python -m pytest test` from the package folder.

`intent_node.py` (the ROS wrapper):
```python
"""/chessmate/asr/text + /chessmate/game/fen -> /chessmate/intent (JSON in std_msgs/String)."""
import json

import chess
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import String

from chessmate_voice.french_chess import classify

MOVE_TYPES = ("move", "ambiguous", "illegal")


class IntentNode(Node):
    def __init__(self):
        super().__init__("chessmate_intent")
        self.declare_parameter("min_confidence", 0.45)
        self.min_conf = self.get_parameter("min_confidence").value
        self.board = chess.Board()
        # "Latched" topic: we receive the last FEN even if we start after the game node.
        # The game node must publish with the same TRANSIENT_LOCAL durability.
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(String, "/chessmate/game/fen", self.on_fen, latched)
        self.create_subscription(String, "/chessmate/asr/text", self.on_text, 10)
        self.pub = self.create_publisher(String, "/chessmate/intent", 10)

    def on_fen(self, msg: String):
        self.board = chess.Board(msg.data)

    def on_text(self, msg: String):
        asr = json.loads(msg.data)
        intent = classify(asr["text"], self.board)
        if intent["type"] in MOVE_TYPES and asr["confidence"] < self.min_conf:
            intent = {"type": "clarify", "reason": "low_confidence"}   # "Tu peux répéter ?"
        intent.update(text=asr["text"], confidence=asr["confidence"])
        self.pub.publish(String(data=json.dumps(intent, ensure_ascii=False)))
        self.get_logger().info(f"{asr['text']!r} -> {intent['type']} {intent.get('uci', '')}")


def main():
    rclpy.init()
    node = IntentNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
```

### 10.10 Launch, run and manual tests

`config/voice.yaml`:
```yaml
chessmate_asr:
  ros__parameters:
    model: small                 # result of step 2 (base | small | medium)
    device: cpu
    compute_type: int8
    model_dir: /home/booster/chessmate/models
    input_device: ""             # "" = PulseAudio default source; "pulse" if sample-rate errors
    vad_aggressiveness: 2        # 3 in a noisy room
    end_silence_ms: 600          # raise to 800 if phrase ends are cut
    min_utterance_ms: 400
    max_no_speech_prob: 0.6
    post_tts_holdoff_s: 0.4
chessmate_intent:
  ros__parameters:
    min_confidence: 0.45         # tune with eval_asr.py results
```

`launch/voice.launch.py`:
```python
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    cfg = os.path.join(get_package_share_directory("chessmate_voice"), "config", "voice.yaml")
    return LaunchDescription([
        Node(package="chessmate_voice", executable="asr_node", name="chessmate_asr",
             parameters=[cfg], output="screen"),
        Node(package="chessmate_voice", executable="intent_node", name="chessmate_intent",
             parameters=[cfg], output="screen"),
    ])
```

Build and run on the robot:
```bash
source /opt/ros/humble/setup.bash
source ~/chessmate_venv/bin/activate                 # BEFORE colcon build (see setup.cfg note)
cd ~/chessmate_ws && colcon build --symlink-install --packages-select chessmate_voice
source install/setup.bash
bash /opt/booster/RTCCli/bin/load_device.sh
ros2 launch chessmate_voice voice.launch.py
```

Manual tests in a second terminal (same `source` lines):
```bash
ros2 topic echo /chessmate/intent                    # then say "cavalier f3" → type: move, uci: g1f3

# Test the intent node without speaking:
ros2 topic pub --once /chessmate/asr/text std_msgs/msg/String \
  "{data: '{\"text\": \"petit roque\", \"confidence\": 0.9}'}"

# Give it a position (latched like the game node will do):
ros2 topic pub --once --qos-durability transient_local /chessmate/game/fen std_msgs/msg/String \
  "{data: 'r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4'}"

# Simulate the game / TTS nodes:
ros2 topic pub --once /chessmate/asr/enable   std_msgs/msg/Bool "{data: false}"   # stop listening
ros2 topic pub --once /chessmate/tts/speaking std_msgs/msg/Bool "{data: true}"    # robot talks → muted
```

### 10.11 Integration contract (for the game, TTS and LLM nodes)

| Topic | Type | Publisher → Subscriber | Content |
|---|---|---|---|
| `/chessmate/asr/enable` | `std_msgs/Bool` | game → ASR | `true` during the human's turn or when the robot asks a question |
| `/chessmate/tts/speaking` | `std_msgs/Bool` | TTS → ASR | `true` while the speaker plays, `false` right after |
| `/chessmate/game/fen` | `std_msgs/String`, **TRANSIENT_LOCAL** | game → intent | Current FEN after every move |
| `/chessmate/asr/text` | `std_msgs/String` (JSON) | ASR → intent, logs | `{"text","confidence","audio_s","asr_s","latency_s"}` |
| `/chessmate/intent` | `std_msgs/String` (JSON) | intent → game / dialogue | See below |

What the receiver of `/chessmate/intent` should do:

| `type` | Example | Expected reaction |
|---|---|---|
| `move` | `{"uci":"g1f3","san":"Nf3"}` | Compare with the move seen by the vision system. If it agrees (or there is no vision yet), apply it. `nod` |
| `ambiguous` | `{"candidates":["b1d2","f3d2"]}` | Say "Quel cavalier : celui en b1 ou en f3 ?" and wait for the answer |
| `illegal` | `{"squares":["e5"]}` | `shake_head` + "Ce coup n'est pas possible." |
| `clarify` | low confidence | "Pardon, tu peux répéter ?" |
| `command` | `{"name":"resign"}` | Game action (resign, undo, draw, new_game, hint, yes/no…) |
| `chat` | anything else | Forward `text` to the LLM node (§6.4) |

### 10.12 CV06 test protocol

1. Write `phrases.csv` with ~40 phrases: 20 moves (include castling, captures, promotions and ambiguous cases, with a FEN), 10 commands and 10 chat sentences:
   ```csv
   id,fen,text,expected_type,expected_uci
   m01,,cavalier f3,move,g1f3
   m02,,pion e2 en e4,move,e2e4
   m03,rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 2,e prend d5,move,e4d5
   c01,,j'abandonne,command,resign
   t01,,quel âge as-tu,chat,
   ```
   (For `command` rows, the `expected_uci` column holds the command name.)
2. Record it **with the robot's microphone**, from the player's position (~1 m): at least 3 different speakers × 2 conditions (quiet room; people talking nearby). Use `tools/record_dataset.py`:
   ```python
   """Record the CV06 test set: python3 record_dataset.py phrases.csv dataset/ <speaker> [quiet|noisy]
   phrases.csv columns: id,fen,text,expected_type,expected_uci  (fen empty = start position)"""
   import csv
   import os
   import sys
   import wave

   import sounddevice as sd

   SR, SECONDS = 16000, 4.0
   phrases_csv, out_root, speaker = sys.argv[1:4]
   condition = sys.argv[4] if len(sys.argv) > 4 else "quiet"
   out_dir = os.path.join(out_root, f"{speaker}_{condition}")
   os.makedirs(out_dir, exist_ok=True)

   with open(phrases_csv, encoding="utf-8") as f:
       for row in csv.DictReader(f):
           path = os.path.join(out_dir, f"{row['id']}.wav")
           if os.path.exists(path):
               continue                                   # resume an interrupted session
           input(f"\n[{row['id']}] Dis : « {row['text']} »   ([Entrée] pour enregistrer)")
           audio = sd.rec(int(SECONDS * SR), samplerate=SR, channels=1, dtype="int16")
           sd.wait()
           with wave.open(path, "wb") as w:
               w.setnchannels(1)
               w.setsampwidth(2)
               w.setframerate(SR)
               w.writeframes(audio.tobytes())
           print("  saved", path)
   ```
3. Evaluate each model (`base`, `small`, …) with `tools/eval_asr.py`:
   ```python
   """CV06 evaluation: python3 eval_asr.py phrases.csv dataset/ [model]
   Runs Whisper + the French parser on every recorded wav and prints accuracy per phrase type."""
   import collections
   import csv
   import glob
   import os
   import statistics
   import sys
   import time
   import wave

   import chess
   import numpy as np
   from faster_whisper import WhisperModel

   from chessmate_voice.french_chess import classify
   from chessmate_voice.vocab import CHESS_PROMPT

   phrases_csv, dataset = sys.argv[1:3]
   model = WhisperModel(sys.argv[3] if len(sys.argv) > 3 else "small", device="cpu", compute_type="int8")
   phrases = {r["id"]: r for r in csv.DictReader(open(phrases_csv, encoding="utf-8"))}

   ok, total, times, errors = collections.Counter(), collections.Counter(), [], []
   for path in sorted(glob.glob(os.path.join(dataset, "*", "*.wav"))):
       row = phrases[os.path.splitext(os.path.basename(path))[0]]
       with wave.open(path) as w:
           audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
       t0 = time.monotonic()
       segments, _ = model.transcribe(audio, language="fr", beam_size=5, initial_prompt=CHESS_PROMPT,
                                      condition_on_previous_text=False)
       text = " ".join(s.text.strip() for s in segments)
       times.append(time.monotonic() - t0)
       got = classify(text, chess.Board(row["fen"] or chess.STARTING_FEN))
       exp_type = row["expected_type"]
       good = got["type"] == exp_type and (exp_type != "move" or got.get("uci") == row["expected_uci"])
       if exp_type == "command":
           good = good and got.get("name") == row["expected_uci"]   # command name in that column
       total[exp_type] += 1
       ok[exp_type] += good
       if not good:
           errors.append(f"{path}: said «{row['text']}» heard «{text}» -> {got}")

   for t in total:
       print(f"{t:8s} {ok[t]:3d}/{total[t]:3d}  = {100 * ok[t] / total[t]:5.1f} %")
   print(f"ASR time: median {statistics.median(times):.2f} s, max {max(times):.2f} s")
   print("\nErrors:\n" + "\n".join(errors))
   ```
4. Also measure live: **false triggers** during 10 minutes of background conversation with listening on.
5. Proposed targets. The CdC says levels are defined during the project, so agree on them with the supervisor:

   | Metric | Quiet | Noisy |
   |---|---|---|
   | Moves understood correctly | ≥ 90 % | ≥ 80 % |
   | Commands understood correctly | ≥ 95 % | ≥ 90 % |
   | Chat wrongly taken as a move | ≤ 2 % | ≤ 5 % |
   | End of speech → intent (median) | ≤ 1.5 s | ≤ 1.5 s |

6. For each error in the report, either add the mistranscribed form to `LETTERS`/`COMMANDS` **plus a unit test**, or tune the parameters.

### 10.13 Troubleshooting

| Symptom | Fix |
|---|---|
| `ModuleNotFoundError: faster_whisper` with `ros2 run` | Activate the venv **before** `colcon build`, and check the `[build_scripts]` block in `setup.cfg` |
| Silence / wrong microphone | Run `load_device.sh`; list devices with `python3 -m sounddevice`; set `input_device` |
| `Invalid sample rate` | `input_device: "pulse"` (PulseAudio resamples to 16 kHz) |
| The robot reacts to its own voice | The TTS node must publish `/chessmate/tts/speaking`; increase `post_tts_holdoff_s` |
| End of phrase cut ("cavalier f…") | `end_silence_ms: 800` |
| Noise starts phrases | `vad_aggressiveness: 3`; enable listening only on the human's turn |
| "c'est 3" instead of "c3", etc. | Add the observed form to the parser + a test; enrich `CHESS_PROMPT` |
| Too slow | Smaller model (`base`); Jetson max power mode (`sudo nvpmodel`, `sudo jetson_clocks`); GPU option below |
| "ASR is lagging, utterance dropped" | Whisper is slower than speech: same fixes as "too slow" |

### 10.14 Phase 2 improvements (only if the targets are not met)

1. **Vosk with a restricted grammar for moves** (`vosk-model-small-fr`). It can only output words from the chess vocabulary, so it is very robust and fast for moves and never hallucinates. Run it on the same VAD phrases, and keep Whisper for chat:
   ```python
   import json, vosk
   WORDS = ("roi dame tour fou cavalier pion a b c d e f g h un deux trois quatre cinq six sept huit "
            "en prend petit grand roque promotion abandonne annule oui non")
   rec = vosk.KaldiRecognizer(vosk.Model("vosk-model-small-fr-0.22"), 16000, json.dumps([WORDS, "[unk]"]))
   rec.AcceptWaveform(utterance_bytes)
   text = json.loads(rec.FinalResult())["text"]      # then french_chess.classify(text, board)
   ```
   Words missing from the model's lexicon are ignored with a warning in the log, so check it.
2. **Echo cancellation through `booster-audio`** (§4.1): read the AEC ("naec") capture stream instead of PulseAudio. The robot can then keep listening while it speaks, and the player can interrupt it. This needs the audio API ids from the Booster SDK.
3. **Silero VAD** instead of webrtcvad: more robust in noise, needs onnxruntime.
4. **GPU**: whisper.cpp built with CUDA on the Orin, or a CUDA build of CTranslate2. This makes the `medium` model fast enough for better accuracy.
5. **Push-to-talk** on a controller button (`/button_event`) or a custom wake word (openWakeWord, e.g. "Hé Chessmate") for noisy demo rooms.
6. **Custom messages** (`chessmate_interfaces` package with `AsrResult.msg`, `Intent.msg`) once the JSON format is stable.
