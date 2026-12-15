## 2026-12-15 12:58:59 — Type hints on every voice chat function

**Author:** ALemasson974

**Summary:** Same as for the chess game: every function of the voice chat now shows the type of each parameter and of its return value in its signature, so the code can be read without guessing.

**Changed**
- `laptop_chat/chessmate_chat/app.py` — types on `Terminal`, `build_llm`, `answer`, `run_text`, `run_voice` (and its inner `answer_busy`, `listen`), `main`; the utterance queue is typed `(speech_end, pcm, final)`. `answer_busy` now takes `speech_end` and `asr_details` by name instead of `**kw` (same behaviour); `main` returns 0 after text mode explicitly.
- `laptop_chat/chessmate_chat/asr.py` — types on `Transcriber`; `transcribe` returns `tuple[str, float, float]` (text, confidence, seconds). numpy and Whisper types are imported for the hints only, so nothing loads earlier than before.
- `laptop_chat/chessmate_chat/audio.py` — types on `LocalMic` and `RobotStream` (`read()` yields `bytes`).
- `laptop_chat/chessmate_chat/config.py` — types on `parse_args`, `load_config`, `think_value`, `input_device_value`.
- `laptop_chat/chessmate_chat/vad.py` — types on `VadSegmenter`; `push` returns `bytes | None`.
