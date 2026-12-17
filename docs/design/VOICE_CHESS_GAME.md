# Talking to Chessmate during a game: voice in the `laptop_chat` chess game

**Status:** design only, nothing is coded yet (Dec 17, 2026).
**Scope:** ALemasson974's standalone game in `laptop_chat/` (`python -m chess_game`), on the Alienware first and on the Windows PC as a fallback. The ROS path for the robot (`asr_node` → `llm_node`) is described in [CHESSMATE_GAME.md](CHESSMATE_GAME.md); the end of this document explains how the two fit together.

## 1. Goal

Today, in the game window, you play by clicking and talk to Chessmate by **typing** in the text field under the board. Separately, `laptop_chat` has a voice chat (`python -m chessmate_chat`) where you **speak**, Whisper writes down what you said and the LLM answers, but it knows nothing about the game.

The goal is to join the two:
- **You speak during the game, and Chessmate answers** with the same knowledge of the game as when you type.
- **Typing still works.** Both ways go into the same queue, so you can mix them.
- **Chessmate answers in writing first** (the panel, as today), then **out loud** in a later phase (French text-to-speech).
- Moves are still played by clicking. Playing a move by voice ("cavalier en f3") is a possible later phase, not part of the first version.

## 2. What already exists and is reused

Almost everything is already written. The work is mainly wiring.

| Piece | Where | What it does | Reused as is? |
|---|---|---|---|
| Microphone | `chessmate_chat/audio.py`: `LocalMic`, `RobotStream` | 16 kHz mono audio from the laptop's microphone, or from the robot over TCP (`robot/mic_streamer.py`) | yes |
| Sentence cutting | `chessmate_chat/vad.py`: `VadSegmenter` | webrtcvad: cuts the audio into sentences after 700 ms of silence | yes |
| Long sentences | `chessmate_chat/llm.py`: `TurnAssembler` | joins a sentence the VAD cut at 15 s | yes |
| Speech to text | `chessmate_chat/asr.py`: `Transcriber` | faster-whisper `large-v3` on the GPU, French, filters known Whisper hallucinations | yes |
| Audio settings | `chat_config.toml`: `[audio]`, `[vad]`, `[asr]` | device, VAD thresholds, Whisper model | yes, read by the game too |
| Game partner | `chess_game/partner.py`: `Partner.ask()` | answers a question with the game state, Stockfish facts on demand and the legality check | yes, unchanged |
| Game window | `chess_game/gui.py`: `ChessApp` | board, clocks, panel; LLM jobs run one at a time in `llm_executor`, text reaches the window through `llm_queue` | small changes (section 5) |
| Voice chat loop | `chessmate_chat/app.py`: `run_voice()` | the listen → transcribe → answer loop | **not** reused directly: its logic is copied into a small class the window can own (section 4) |

`chessmate_chat/app.py` keeps its own `Conversation` and talks to the LLM without the game. The game must not use it: in the game, the only conversation is the one inside `Partner`, so that typed questions, spoken questions and Chessmate's remarks on moves all share one history.

## 3. Architecture

```
                                 ┌──────────────────────── chess_game window (one process) ─────────────────────────┐
                                 │                                                                                   │
 Microphone ──► audio thread ──► │  VoiceInput (new, chess_game/voice.py)                                            │
 (laptop or robot)               │    LocalMic / RobotStream ─► VadSegmenter ─► Transcriber (Whisper) ─► TurnAssembler│
                                 │                                                     │ text + details              │
                                 │                                                     ▼                             │
                                 │                                            voice_queue ──► Tk loop (after 50 ms)  │
 Keyboard ─► text field ───────► │                                                     │                             │
                                 │                                                     ▼                             │
                                 │                           ChessApp.submit_question(text, source="voix"|"clavier")  │
                                 │                                                     │                             │
 Board clicks ─► moves ────────► │  Game + Stockfish ──► on_player_move / on_own_move  │                             │
                                 │                              │                      │                             │
                                 │                              ▼                      ▼                             │
                                 │                     llm_executor (1 worker: one LLM job at a time)                │
                                 │                              Partner.ask / player_move / own_move / idle          │
                                 │                                          │ HTTP                                   │
                                 │                                          ▼                                        │
                                 │                                 Ollama (mistral-small3.2:24b)                     │
                                 │                                          │ streamed text                          │
                                 │                                          ▼                                        │
                                 │                                    llm_queue ──► panel                            │
                                 │                                          │                                        │
                                 │                                          └──► SpeechOutput (phase 3, Piper FR) ──►│──► Speaker
                                 └───────────────────────────────────────────────────────────────────────────────────┘
```

Three kinds of thread, as today plus one:
1. **Tk main thread:** the window. It never waits for audio, Whisper or the LLM.
2. **Voice thread(s), new:** one reads the microphone and cuts sentences; one runs Whisper. They only put finished text into `voice_queue`.
3. **Workers, as today:** `executor` for Stockfish's moves, `llm_executor` for everything Chessmate says.

The rule that keeps it simple: **a spoken question becomes text as early as possible, then follows exactly the same path as a typed question.** Nothing after `submit_question()` knows whether you spoke or typed, except for the label shown in the panel.

## 4. The new piece: `VoiceInput`

A small class in a new file `chess_game/voice.py`. It owns the listening loop that `run_voice()` has today, without the LLM part.

**Interface (planned):**

| Method or attribute | Role |
|---|---|
| `VoiceInput(cfg, on_text, on_state)` | `cfg` = the `[audio]`, `[vad]`, `[asr]` sections of `chat_config.toml`; `on_text(text, details)` and `on_state(state)` are callbacks that only put items in `voice_queue` |
| `start()` | loads Whisper (a few seconds, in the background), opens the microphone, starts the threads |
| `set_muted(bool)` | stops passing audio to the VAD (microphone button, and while Chessmate speaks out loud) |
| `stop()` | closes the microphone and the threads when the window closes |
| `state` | `"chargement"`, `"écoute"`, `"parole détectée"`, `"transcription"`, `"coupé"`, `"erreur"` |

**Inside, in order:**
1. **Audio thread:** reads 30 ms frames from `LocalMic` or `RobotStream`, gives them to `VadSegmenter`. When a sentence ends, it puts the audio in a small queue (3 items at most, as in `run_voice()`).
   - It also reports **"parole détectée"** as soon as speech starts. The window uses that to hold back Chessmate's spontaneous remarks (section 6).
2. **Whisper thread:** transcribes each sentence, drops empty text and known hallucinations (`is_hallucination()`), joins long sentences with `TurnAssembler`, then calls `on_text(text, details)`. `details` holds the speech length, Whisper time and confidence, shown in the debug line.
3. **Low-confidence filter:** below a threshold (for example confidence 0.4, set in the config), the text is shown greyed out as *"Pas compris : « … »"* and not sent to the LLM. A noise in the room should not become a question.

**Why a separate class and not `run_voice()` itself:** `run_voice()` is a blocking loop that prints to a terminal and calls the LLM itself. The window needs the opposite: something that runs in the background and only hands over text.

## 5. Changes in the game window (`chess_game/gui.py`)

1. **One entry point for questions.** Split today's `ask()` in two:
   - `ask()` reads the text field (keyboard), as now;
   - `submit_question(text, source)` does what `ask()` does after reading the field: checks `llm_ready`, calls `player_active()`, writes *"Vous : …"* in the panel (with a small 🎤 or ⌨ label, or *"(voix)"*), and submits `ask_job` to `llm_executor`.
   Voice calls `submit_question(text, "voix")`; the keyboard calls `submit_question(text, "clavier")`.
2. **A `voice_queue` drained by the Tk loop**, like `llm_queue`: every 50 ms, the window takes the finished sentences and the state changes and applies them on the main thread. Tkinter must only be touched from that thread.
3. **A microphone control in the talk area:**
   - a button **"🎤 Micro : activé / coupé"**;
   - a state label: *Écoute…*, *Je t'entends…*, *Transcription…*, *Chessmate réfléchit…*, *Chessmate parle…*;
   - optional **push-to-talk**: hold the space bar to talk, for a noisy room (config `push_to_talk = true`).
4. **Start and stop:** `VoiceInput` starts when the window opens if voice is enabled, and stops in `close()`.

Nothing changes in `Partner`, `game.py`, `analysis.py`, `legality.py` or the prompts.

## 6. Turn-taking: who speaks when

This is the part that needs the most care, because three things can want the LLM at the same time: your question, a remark on a move, and an idle remark.

**Rules:**
1. **One LLM job at a time**, as today (`llm_executor` has one worker). A spoken question waits for the current remark to finish, it is never lost.
2. **Questions go before remarks.** If a remark on a move or an idle remark is still **waiting** (not started) when a question arrives, it is dropped. Answering you matters more than commenting a move from 10 s ago. `pending` and the `seq` number already used by the window make this possible.
3. **Speech start = player active.** When `VoiceInput` reports *"parole détectée"*, the window calls `player_active()`: the idle timer restarts, so Chessmate doesn't start an idle remark while you're talking.
4. **At most one waiting question.** If you say two sentences while Chessmate is answering, they are joined into one question (or the second replaces the first). Same idea as the queue of 3 in `run_voice()`.
5. **Listening while Chessmate answers:**
   - **Text answers only (phase 1–2):** keep listening. Chessmate makes no sound, so there is no echo.
   - **Spoken answers (phase 3):** mute the microphone while Chessmate speaks, plus about 300 ms after, otherwise Whisper transcribes Chessmate's own voice. This is `listen_while_answering = false` in `chat_config.toml`, which already exists. On the robot, Booster's echo-cancelled microphone (see [BOOSTER_ANALYSIS.md](../robot/BOOSTER_ANALYSIS.md)) could later allow interrupting Chessmate.

## 7. Spoken answers (phase 3): `SpeechOutput`

Not needed for the first version, but the design leaves room for it.

- **Engine:** Piper with a French voice (for example `fr_FR-siwis-medium`), running locally. It is fast on a CPU, needs no internet, and is the engine already planned for the robot in the `laptop_chat` README ("Next steps") and in the Booster analysis.
- **Where it plugs in:** `speak()` in `gui.py` already receives the answer piece by piece. `SpeechOutput` collects the pieces and **speaks each finished sentence** (cut at `.`, `!`, `?`), so the voice starts after the first sentence instead of the whole answer.
- **What is spoken:** only Chessmate's words. Never the *"[info]"* or debug lines. The fixed sentences (*"Je joue mon fou en c4"*, end of game) are spoken too.
- **Mute:** `SpeechOutput` calls `voice_input.set_muted(True)` before playing and `False` after (section 6, rule 5).
- **Option:** a **"🔊 Voix : activée / coupée"** button, so you can keep text-only answers.
- **Later, on the robot:** instead of playing the sound on the laptop, send the text to the robot, which speaks it with Piper on the Jetson. Then only `SpeechOutput` changes.

## 8. Configuration and command line

**Audio settings stay in `chat_config.toml`** (`[audio]`, `[vad]`, `[asr]`), so the voice chat and the game share one place for the microphone and Whisper settings.

**A new `[voice]` section in `chess_config.toml`** for what is specific to the game:

```toml
[voice]                        # talk to Chessmate during the game (planned)
enabled = false                # true = listen when the window opens
push_to_talk = false           # true = hold the space bar to talk
min_confidence = 0.4           # below this, "Pas compris" instead of sending to the LLM
speak_answers = false          # phase 3: Chessmate answers out loud (Piper)
tts_voice = "fr_FR-siwis-medium"
```

Whisper's `initial_prompt` in `[asr]` should get chess words, to help it with *fou, tour, roque, échec et mat, pat, en passant*. For example: `"Partie d'échecs. Cavalier, fou, tour, dame, roi, pion, roque, échec et mat."`

**Command line (planned):**

| Command | Does |
|---|---|
| `./run_chess.sh` | as today, keyboard only (unless `enabled = true`) |
| `./run_chess.sh --voice` | game + microphone of the laptop |
| `./run_chess.sh --voice --source robot` | game + robot's microphone over TCP (`robot/mic_streamer.py` running on the robot) |
| `./run_chess.sh --voice --speak` | phase 3: answers out loud too |

## 9. Per machine

| | Alienware (target) | Windows PC (fallback) |
|---|---|---|
| Whisper | `large-v3`, GPU, float16 (~3.5 GB VRAM) | `small` or `base`, CPU, int8: `large-v3` on the CPU takes several seconds per sentence |
| LLM | `mistral-small3.2:24b` on the GPU (~15 GB) | `ministral-3:3b` on the CPU |
| GPU memory | ~19 GB of 24 GB: fits, with `keep_alive` so neither model is unloaded | no GPU |
| Expected delay, end of your sentence → first words in the panel | about **1.5–2.5 s** (0.7 s of silence for the VAD + ~0.3–0.5 s Whisper + ~0.5–1 s LLM first word) | about **8–15 s** (Whisper CPU + 3b on CPU) |
| Install | `faster-whisper`, `sounddevice`, `webrtcvad-wheels` are already in `requirements.txt` | `pip install faster-whisper sounddevice webrtcvad-wheels` |

The voice version is really meant for the Alienware. On the Windows PC it works for checking the wiring, not for a natural conversation.

## 10. Relationship with the ROS path (robot)

Two paths exist on purpose:

| | `laptop_chat` (this document) | ROS (`ros2_ws/`, [CHESSMATE_GAME.md](CHESSMATE_GAME.md)) |
|---|---|---|
| Speech to text | `VoiceInput` inside the game window | `asr_node` → `/chessmate/asr/text` |
| Game + LLM | `Partner` inside the window | `chessmate_game` + `llm_node` (`/chessmate/llm/context`, `/chessmate/llm/event`) |
| Where | one process on the Alienware | nodes on the robot, LLM on the Alienware |

The design keeps the same boundary in both: **speech becomes text first, then the game logic only sees text**. Later, a `RosVoiceInput` with the same interface as `VoiceInput` (`on_text`, `on_state`, `set_muted`) could simply subscribe to `/chessmate/asr/text`. The window would not change. That is the bridge between the virtual game and the robot.

## 11. Phases

| Phase | What | How you know it works |
|---|---|---|
| 1 | `VoiceInput` + `submit_question()` + `voice_queue`; laptop microphone; text answers | you ask *"Qui est en train de gagner ?"* out loud and the answer appears in the panel, like a typed one |
| 2 | turn-taking rules (section 6), microphone button and state label, push-to-talk, low-confidence filter, chess words in `initial_prompt` | no idle remark while you talk; a noise or a cough gives *"Pas compris"* and no LLM answer |
| 3 | `SpeechOutput` with Piper FR, microphone muted while it speaks | Chessmate answers out loud and never answers its own voice |
| 4 | `--source robot`: the robot's microphone over TCP | same as phase 1 with the robot's microphone |
| 5 (optional) | moves by voice (*"cavalier en f3"*), checked with `legality.py` before being played | a spoken legal move is played; an illegal one gets a fixed sentence |
| 6 (robot) | `RosVoiceInput` and spoken answers on the robot | the same game with `asr_node` on the robot |

## 12. Tests (planned)

- **Unit tests without a microphone or GPU:** a fake `Transcriber` that returns fixed sentences, fed into `VoiceInput`, checks that:
  - the text reaches `on_text`;
  - low confidence is filtered;
  - long sentences are joined;
  - `set_muted(True)` stops everything.
- **Window logic:** call `submit_question()` with `source="voix"` and `"clavier"`, check both submit the same job; check that a waiting remark is dropped when a question arrives (rule 2).
- **Existing tests** (`tests/test_audio_vad.py`, `tests/test_partner.py`) stay as they are.
- **By hand on the Alienware:** a game where you ask 5 questions out loud (who's winning, your last move, a non-chess question, *"Pourquoi ?"*, an analysis request), and note the delay shown in the debug line for each.

## 13. Risks and open questions

- **Whisper and chess words:** *"fou"* can come out as *"vous"*, *"tour"* as *"tours"*, *"f3"* as *"et f3"*. The `initial_prompt` helps; phase 5 (moves by voice) would need a real French move parser and is the reason it's optional.
- **Noise and the robot's own motors:** in a real room, the VAD can take noise for speech. Push-to-talk and the confidence filter are the fallbacks.
- **GPU memory:** Whisper `large-v3` + `mistral-small3.2:24b` use about 19 GB of 24 GB. If Ollama loads a second model (another name in `[partner]` and `[commentator]`), it may not fit; `large-v3-turbo` is the lighter option.
- **Owner of `laptop_chat`:** it's ALemasson974's code. Agree with them before changing `gui.py`, so you don't both edit it at the same time.
- **Open question:** when you speak while Chessmate is speaking out loud (phase 3), should it stop talking (barge-in) or finish its sentence? Without echo cancellation, finishing first is safer.
