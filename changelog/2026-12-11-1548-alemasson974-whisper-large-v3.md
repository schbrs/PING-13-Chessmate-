## 2026-12-11 15:48:28 — Use the bigger Whisper large-v3 for voice recognition

**Author:** ALemasson974

**Summary:** The laptop chat now uses Whisper `large-v3` instead of `large-v3-turbo` for speech recognition. It is the most accurate standard Whisper model: `large-v3` has the full 32-layer decoder, while turbo has a cut-down 4-layer one. That should mean fewer mistakes on French and on chess words. It costs about 2 GB more VRAM (about 19–20 GB of 24 GB in total, with Mistral) and is somewhat slower per sentence.

**Changed**
- `laptop_chat/chat_config.toml` — `[asr] model = "large-v3"`. A comment explains how to go back to `large-v3-turbo`.
- `laptop_chat/chessmate_chat/asr.py`, `laptop_chat/chessmate_chat/config.py` — the default Whisper model is now `large-v3`.
- `laptop_chat/setup_alienware.sh` — downloads `large-v3`. The model can be changed with the `CHESSMATE_WHISPER` environment variable.
- `laptop_chat/tests/test_app_config.py` — expects `large-v3` in the shipped config.
- `laptop_chat/README.md`, `laptop_chat/TUTORIAL.md` — new model name, VRAM table (~4 GB for Whisper, ~19–20 GB in total), download size (~3 GB).
