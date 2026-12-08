## 2026-12-08 09:25:28 — Add laptop chat with Mistral Small 24B and Whisper

**Author:** ALemasson974

**Summary:** New branch `feature/llm-mistral-small-laptop` (from `feature/llm-chat-TESTS`) with a standalone program for the Alienware laptop (Ubuntu 24.04, RTX 5090 24 GB). The user speaks, Whisper `large-v3-turbo` transcribes on the laptop GPU, Mistral Small 3.2 24B answers through a local Ollama, and the answer streams into the terminal. The robot only sends its microphone audio over TCP. Everything is unit-tested offline (20 tests); nothing has run yet on the laptop or the robot.

**Added**
- `laptop_chat/chessmate_chat/app.py` — main loop: audio → voice detection → Whisper → LLM → terminal. Text mode for testing the LLM alone; timings printed for each turn.
- `laptop_chat/chessmate_chat/audio.py` — audio sources: laptop microphone, or the robot's microphone received over TCP (format header checked, survives reconnections).
- `laptop_chat/chessmate_chat/vad.py` — voice detection, same logic as `chessmate_voice`, with sentences up to 15 s.
- `laptop_chat/chessmate_chat/asr.py` — faster-whisper on CUDA with automatic CPU fallback, filter for Whisper's invented sentences.
- `laptop_chat/chessmate_chat/llm.py` — Ollama client with streamed answers and clear errors (malformed replies no longer stop the program), conversation memory, joining of long sentences cut by the voice detection.
- `laptop_chat/chessmate_chat/config.py`, `laptop_chat/chat_config.toml` — all settings (models, voice detection, persona copied from `chessmate_llm`).
- `laptop_chat/robot/mic_streamer.py` — runs on the robot: streams the microphone to the laptop with `parec`, standard library only.
- `laptop_chat/setup_alienware.sh`, `laptop_chat/run_chat.sh`, `laptop_chat/requirements.txt` — laptop install and launch (CUDA libraries for Whisper from pip).
- `laptop_chat/tests/` — 20 tests with a fake Ollama server and a fake robot connection.
- `laptop_chat/README.md` — architecture, VRAM budget, setup, three-step test (text, laptop mic, robot mic), network, troubleshooting.
