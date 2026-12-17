# BOOSTER_LLM_FRENCH — Are there LLMs on the robot, and can we use them in French?

> Analysis of the robot backup in `booster_opt/booster/` (a copy of `/opt/booster` from the Booster T1). This folder is now in `.gitignore`: it holds cloud credentials (`RTCCli/bin/config.json`) and the robot's serial number (`robot_info.txt`). **Never commit it.**
>
> Method: config files and scripts were read directly. The closed programs (`booster_rtc_cli`, `multi_voice_agent`, `booster_lui`) were analysed by extracting the text strings embedded in them. Anything marked **(inferred)** comes from those strings and must be confirmed on the robot. Anything marked **(to test)** is a hypothesis.
>
> This complements [`BOOSTER_ANALYSIS.md`](BOOSTER_ANALYSIS.md) §2–§3, which covers the same voice stack in more detail.

---

## 1. Short answer

1. **There is no LLM stored on the robot.** The backup contains no language-model files at all. The only AI models on the robot are for vision (YOLO face and person detection, soccer ball detection) plus dance motion files.
2. **There are not two LLMs (one English, one Chinese).** There is **one cloud conversation service** (Booster's "Hi Chat", run on ByteDance / Volcengine servers). What changes between "English" and "Chinese" is only:
   - the **`locale`** setting (`"cn"` or `"global"`), which picks the Chinese or the international version of Booster's cloud service **(inferred)**;
   - the **system prompt** (the persona text, written in English or Chinese);
   - the **voice** (a list of Chinese `zh_…` and English `en_…` voices).
3. **Can we use it for French?**
   - **The LLM part: partly, yes.** It already answers in French if the prompt asks it to. A French prompt is already installed on this robot (see §3).
   - **The speech recognition and voice: no.** Booster's cloud speech recognition doesn't understand French, and there is no French voice. That's why we built our own French speech recognition (`chessmate_voice`).
   - **The architecture: yes, as a model to copy.** The way Booster organises personas, prompts, voices and robot actions is a good template for our own French chat (§5).

---

## 2. What is in the backup

### 2.1 No LLM files

A search through `booster_opt/booster/` for model files (`.gguf`, `.onnx`, `.safetensors`, `.engine`, `.pt`, tokenizers…) only finds:

| File(s) | What it is |
|---|---|
| `BoosterFaceDetection/src/detection/yolo11s.onnx`, `yolo11n.onnx`, `yolov11n-face.onnx` | Person and face detection (camera) |
| `booster_agent_data/.../com.boosterobotics.soccer/.../model/*.engine` | Ball and field detection for the soccer mode |
| `booster_agent_data/.../com.boosterobotics.soccer/res/dance_pt/*.pt` | Recorded dance movements |

A language model able to chat would be several gigabytes. Nothing like that is on the robot. **The conversation happens in the cloud.**

### 2.2 The voice-chat programs

| Program | Folder | Role |
|---|---|---|
| `multi_voice_agent` | `booster_agent_data/.../com.boosterobotics.ai_chat/agent/` | The **"Hi Chat"** app (started with LT+RT+X). It manages the **personas**: picks the prompt, the voice and the welcome message, then asks `booster_rtc_cli` to start a chat |
| `booster_rtc_cli` | `RTCCli/bin/` | Connects the robot's microphone and speaker to a **Volcengine RTC** "call" in the cloud. In that call, Booster's server adds an AI agent that does **speech recognition → LLM → voice**. Republishes what the robot says as text on the ROS 2 topic **`/ai_subtitle`** |
| `booster_lui` | `BoosterLui/bin/` | A separate **speech-recognition + voice** service (ByteDance "openspeech"), **without any LLM**. Publishes what it hears on `/lui_asr_chunk` and can speak any text it's given |
| `booster-audio` | `BoosterAudio/bin/` | Microphone (with echo cancellation), speaker, voice direction |

### 2.3 Where the "language" is set

**`RTCCli/default_settings.toml`** (Booster's factory file):

- `system_prompt_K1` and `system_prompt_T1`: long persona prompts in **English**. They include rules like *"Communicate entirely in English"* and an identity card (23 joints, Jetson Orin, battery life…).
- `welcome_message = "Hello, I am Booster Robot."`
- `locale = "global"`, with the comment **`# locale only supports the values 'cn' and 'global'.`**

**`RTCCli/custom_settings.toml`** (the editable file, read first by both programs):

- `custom_settings.toml.backup` (29 June) is the **original Chinese** version: a Chinese prompt and the welcome message 你好，我是 Booster T1.
- **The current file (30 June) is already in French.** Someone in the team changed it:
  ```toml
  system_prompt = """
  Tu es Booster T1, un robot humanoïde fabriqué par Booster Robotics.
  Tu dois TOUJOURS répondre en français, peu importe la langue dans laquelle on te parle.
  Tu es sympathique et tu aides les utilisateurs avec leurs questions.
  """
  welcome_message = "Bonjour, je suis Booster T1."
  locale = "global"
  ```

**`frame_work/web-config.toml`**: `package_type = "global"`, and the cloud servers used are the international ones (`sigovs.booster.tech`). So this robot is configured for Booster's **international** service.

### 2.4 The personas and their voices (from `multi_voice_agent`)

| Persona (Hi Chat button) | Internal id | Voice | Language |
|---|---|---|---|
| Default | `cheerful_guy` | `zh_male_wennuanahu_moon_bigtts` / `ICL_zh_male_xiaosasuixing_tob` | Chinese voice |
| XiaoBao | `pure_baby` | `zh_male_naiqimengwa_mars_bigtts` | Chinese |
| Gentle Ella | `gentle_sister` | `en_female_product_darcie_moon_bigtts` | English |
| Grumpy Jax | `angry_bull` | `ICL_en_male_oogie2_tob` | English |
| English Tutor | `english_tutor` | `zh_female_yingyujiaoyu_mars_bigtts` | Chinese voice speaking English |
| Cute Pet / Alien Weirdo | `cute_pet` / `alien_pet` | `zh_female_roumeinvyou_emo_v2_mars_bigtts` | Chinese |

Each persona's prompt is built into the program and says things like *"You can only speak English"*. **There is no French voice in the list.** The personas can also be updated from Booster's server ("fetch remote agent setting").

---

## 3. How the current architecture works

```
                     ┌──────────── on the robot ────────────┐        ┌──────── Booster / ByteDance cloud ────────┐
 player speaks ──► mic ─► booster-audio (echo cancellation)    │        │                                           │
                          │                                    │        │   speech recognition (Chinese / English)  │
                          ▼                                    │ audio  │              │                            │
 multi_voice_agent ──► booster_rtc_cli ════════════════════════════════►              ▼                            │
 (persona: prompt,        │   ▲                                │        │   LLM (Doubao) + system prompt            │
  voice, welcome,         │   │ audio of the reply             │        │              │                            │
  locale)                 │   ╚═════════════════════════════════════════   voice (zh_… / en_… voices)              │
                          ▼                                    │        └───────────────────────────────────────────┘
                 speaker + /ai_subtitle (reply as text)        │
                 + robot actions written as 【[{"cmd":"nod"}]】 │
                     └─────────────────────────────────────────┘
```

Step by step:
1. `multi_voice_agent` reads `custom_settings.toml` (or the default file) to get the **prompt**, **welcome message** and **locale**, and picks the persona's **voice**.
2. It asks `booster_rtc_cli` to start a chat. The request contains `system_prompt`, `welcome_msg`, `tts_config.voice_type`, `asr_config`, `llm_config` and barge-in settings.
3. `booster_rtc_cli` gets a token from `https://rtcapi.boosterobotics.com/rtc_chat/token` and joins a cloud "call". Booster's server (`/rtc_chat/start`) adds the AI agent to it.
4. The whole conversation (listening, thinking, speaking) runs **in the cloud**. The robot only sends the microphone audio and plays the audio it gets back.
5. The robot also receives the reply **as text**, which it republishes on `/ai_subtitle`. If the reply contains an action like `【[{"cmd":"wave_hand"}]】`, the robot performs it and doesn't say that part.

**What `locale` changes (inferred):** it's sent to Booster's server, which picks the Chinese (`cn`) or international (`global`) version of the service: servers, speech-recognition language, available voices. It's a choice between two **regions** of the same service, not between two LLMs. There is no `fr` value.

---

## 4. Can we use it for French?

| Part | French? | Why |
|---|---|---|
| **LLM (the "brain")** | ✅ Yes | It's a general-purpose cloud LLM (Doubao). With the French prompt already installed, it answers in French. The technical dossier observed the same thing: "the LLM answers in French" |
| **Speech recognition** | ❌ No | Chosen by Booster's server according to the `locale`, and only Chinese/English. French speech is transcribed as Chinese (technical dossier). We can't change it inside the closed programs. `booster_lui` has the same problem: its requests never specify a language |
| **Voice** | ❌ No | Only Chinese and English voices. French text is read with a foreign accent |
| **Text replies (`/ai_subtitle`)** | ✅ Yes | The French reply arrives as text on `/ai_subtitle`, so we can read it |
| **Robot actions (`【…】` tags)** | ✅ Yes | They don't depend on the language |

### 4.1 The blocking problem for a "text" chat

We now have **our own French speech recognition** (Whisper, `/chessmate/asr/text`). To use Booster's LLM, we'd have to **send it our French text**. But Booster's chat is designed to receive **audio**, through its own (non-French) speech recognition.

Strings in the programs show two server functions that *might* accept text **(to test)**:
- `/rtc_chat/send_msg` (and the `send_msg` command): maybe sends a text message into the chat;
- `/rtc_chat/speak_msg`: maybe makes the robot say a given text.

Their parameters aren't documented and can't be read from the programs. Without Booster's SDK documentation, this is guesswork.

### 4.2 Other limits of reusing Booster's chat as-is

- **Cloud only:** it needs internet and Booster's servers. The school network may block them.
- **No control over the LLM:** we can't choose the model, its settings or its memory, and Booster can change the personas remotely.
- **Closed programs:** we can't fix or extend them, and a firmware update can overwrite `custom_settings.toml`.
- **Credentials:** it runs on Booster's account and keys. We must not reuse them outside their software.
- **For chess:** the LLM must receive the board state at each move and never choose the moves itself. That's hard to guarantee with a prompt fixed at the start of the chat.

---

## 5. What to reuse: the architecture, not the programs

Booster's design is a good model. We can rebuild the same structure with our own parts, all in French:

| Booster component | What it does | Our French equivalent |
|---|---|---|
| Cloud speech recognition (zh/en) | Audio → text | **`chessmate_voice` / Whisper fr** ✅ already working |
| `custom_settings.toml` (`system_prompt`, `welcome_message`) | Persona defined in a simple editable file | Same idea: a French persona in a config file of our package |
| Personas (`cheerful_guy`, `english_tutor`…) = prompt + voice | Several characters, switchable | One French "chess partner" persona to start |
| Doubao LLM in the cloud | Text → reply | **Our own LLM node** (local Ollama on the Jetson, or a cloud API: to be chosen) |
| `/ai_subtitle` | Reply as text on ROS 2 | `/chessmate/llm/reply` (text) |
| `【[{"cmd":"nod"}]】` action tags | The LLM triggers gestures | Same convention, the tag is removed before the text is displayed or spoken |
| `interrupt_*` settings (barge-in) | The player can interrupt the robot | Later, with echo cancellation from `booster-audio` |
| Cloud voice | Reply → audio | Later: a French voice (e.g. Piper `fr_FR`) |

Target pipeline for a **text** chat in French:

```
mic ─► chessmate_voice (Whisper fr) ─► /chessmate/asr/text ─► [llm node + French persona] ─► /chessmate/llm/reply (text)
                                                                       ▲
                                                       (later: board state from the game node)
```

---

## 6. Tests to do on the robot (to confirm this analysis)

1. **Check that Booster's LLM answers in French (text).** With the current French `custom_settings.toml`:
   ```bash
   source /opt/ros/humble/setup.bash
   source /opt/booster/BoosterRos2Interface/install/setup.bash
   export FASTRTPS_DEFAULT_PROFILES_FILE=/opt/booster/BoosterRos2/fastdds_profile.xml
   ros2 topic echo /ai_subtitle
   ```
   Start Hi Chat (LT+RT+X) and speak **English** to it. Expected: the replies on `/ai_subtitle` are written in French. Then speak French. Expected: wrong or Chinese transcription, which confirms that speech recognition is the blocker.
2. **(Optional)** Set `locale = "cn"` (back up the file first) and check that nothing improves for French. It should only switch to the Chinese service.
3. **(Optional)** Ask Booster or check their SDK documentation for the `send_msg` / `speak_msg` functions and `StartDeveloperAiChat`, to know whether text can be sent to their LLM.

---

## 7. Conclusion

- The robot has **no LLM of its own**. "English" and "Chinese" are two settings (`locale`, prompt, voice) of **one Booster cloud service**.
- That service can **answer in French**, but it can **neither understand nor speak French**, and it only accepts audio as input. So we can't plug our French Whisper text into it, unless the untested `send_msg` function turns out to work.
- **Recommendation:** keep Booster's **architecture** (persona in a config file, text replies on a ROS topic, action tags) and rebuild it with **our own components**: Whisper fr (done), then our own LLM node in French. Booster's chat stays useful as a quick comparison point (test 1 above).
