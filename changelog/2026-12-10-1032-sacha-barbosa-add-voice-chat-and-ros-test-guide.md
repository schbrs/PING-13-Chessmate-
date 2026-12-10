## 2026-12-10 10:32:24 — Add voice_chat.py and ROS voice + LLM test guide

**Author:** Sacha Barbosa

**Summary:** Added the standalone voice demo used on the Alienware (mic, Whisper, Ollama in one script, no ROS) and a guide to test the real ROS chain (chessmate_voice → chessmate_llm → Ollama) on the Alienware, corrected against our code.

**Added**
- `tests_llm/voice_chat.py` — push-to-talk terminal demo: records the mic, transcribes with faster-whisper (GPU or CPU, chess vocabulary hint), sends the text with the `llm_params.yaml` system prompt and history to Ollama, prints the answer as it streams.
- `test_reco_llm.md` — step-by-step test of the two ROS nodes on the Alienware:
  - a venv with `--system-site-packages` for chessmate_voice;
  - a voice settings copy, because `voice.yaml` points to the robot's model folder;
  - start with `ros2 run … --params-file`, Whisper on CPU or GPU;
  - a typed test of the LLM node first, then the spoken test;
  - troubleshooting.
