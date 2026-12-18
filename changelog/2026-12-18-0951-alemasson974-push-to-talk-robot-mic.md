## 2026-12-18 09:51:10 — Push-to-talk button with the robot's microphone in the chess game

**Author:** ALemasson974

**Summary:** The chess game (`python -m chess_game`) had no voice input: questions could only be typed. A "Maintenir pour parler" button now records the robot's microphone (streamed by `robot/mic_streamer.py`) while it is held, Whisper transcribes it on release, and the text is asked to Chessmate like a typed question. It reuses the voice chat's `RobotStream`, `LocalMic` and `Transcriber`.

**Added**
- `laptop_chat/chess_game/voice.py` — `PushToTalk` (reads the audio source in a background thread, keeps audio only between press and release, cut at `max_press_s`, `connected()` when audio arrived in the last second), `make_source()` (robot TCP stream or laptop mic), `make_transcriber()` (Whisper from `chat_config.toml` `[asr]`), `seconds()`
- `laptop_chat/tests/test_voice.py` — 4 tests: audio kept only while pressed, long speech cut, connection detection, `[voice]` settings and `--voice` option

**Changed**
- `laptop_chat/chess_game/gui.py` — push-to-talk button under the question field (press/release bindings, red while recording, refuses when the robot sends nothing or Whisper is not ready); Whisper loads and transcribes in its own thread (`voice_executor`); heard text comes back through the queue as `("heard", text)`; `ask()` split into `ask()` + `ask_text()`; `close()` stops the microphone
- `laptop_chat/chess_game/__main__.py` — `--voice robot|local|off` option; passes `[voice]` + Whisper settings to `ChessApp` (not with `--no-llm`)
- `laptop_chat/chess_game/commentator.py` — `voice` defaults in `DEFAULTS`
- `laptop_chat/chess_config.toml` — new `[voice]` section (`source = "robot"`, port 5005, `min_press_s`, `max_press_s`)
- `laptop_chat/run_chess.sh` — puts the pip cuBLAS/cuDNN libraries on `LD_LIBRARY_PATH` for Whisper on the GPU (same as `run_chat.sh`)
- `laptop_chat/CHESS.md`, `laptop_chat/CHESS_REFERENCE.md` — push-to-talk usage, threads, new methods, `voice.py` section, test counts (43)
