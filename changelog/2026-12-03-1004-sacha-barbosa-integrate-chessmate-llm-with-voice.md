## 2026-12-03 10:04:39 — Integrate chessmate_llm with chessmate_voice

**Author:** Sacha Barbosa

**Summary:** Connected the LLM node to the speech recognition node. Both use `/chessmate/asr/text`, but chessmate_voice publishes JSON, so the LLM node now extracts `text` instead of sending the raw JSON to the model. Utterances longer than 8 s that the voice detector cuts in pieces are now marked `"final": false` and merged before reaching the LLM. Added a launch file that starts both nodes. `ollama_host` no longer has a hardcoded IP.

**Added**
- `ros2_ws/src/chessmate_llm/chessmate_llm/asr_input.py` — parses chessmate_voice messages (JSON or plain text) and merges non-final chunks into complete sentences, flushing a lone chunk after `partial_timeout_s`.
- `ros2_ws/src/chessmate_llm/test/test_asr_input.py` — unit tests for the parsing and merging.
- `ros2_ws/src/chessmate_llm/launch/chat.launch.py` — starts chessmate_voice and chessmate_llm together (`ollama_host:=` and `llm_params_file:=` arguments).

**Changed**
- `ros2_ws/src/chessmate_llm/chessmate_llm/llm_node.py` — reads the `text` field of the voice JSON, only sends complete sentences, adds `partial_timeout_s`, refuses to start with a clear error if `ollama_host` is empty (no hardcoded default IP).
- `ros2_ws/src/chessmate_llm/config/llm_params.yaml` — `ollama_host` is now empty, to be filled with the Alienware's IP; added `partial_timeout_s`.
- `ros2_ws/src/chessmate_llm/launch/llm.launch.py` — optional `ollama_host:=` argument that overrides the YAML.
- `ros2_ws/src/chessmate_llm/chessmate_llm/ollama_client.py` — `ollama_cli --host` is now required instead of defaulting to a fixed IP.
- `ros2_ws/src/chessmate_llm/package.xml` — depends on `chessmate_voice` (needed by `chat.launch.py`).
- `ros2_ws/src/chessmate_llm/README_FR.md` — input format, building both packages, `chat.launch.py`, `ollama_host`, test commands with JSON and split sentences.
- `ros2_ws/src/chessmate_voice/chessmate_voice/vad.py` — `VadSegmenter.last_cut_forced` tells whether the last utterance was cut at the 8 s limit.
- `ros2_ws/src/chessmate_voice/chessmate_voice/asr_node.py` — adds `"final"` to the published JSON (`false` for 8 s cuts).
- `ros2_ws/src/chessmate_voice/test/test_vad.py` — tests for `last_cut_forced`.
- `ros2_ws/src/chessmate_voice/README.md` — documents the `final` field.

**Removed**
- `ros2_ws/src/chessmate_llm/CHANGELOG_ENTRY.md` — moved to `changelog/2026-12-03-0957-sacha-barbosa-add-chessmate-llm-package.md` and reformatted to the project convention.
