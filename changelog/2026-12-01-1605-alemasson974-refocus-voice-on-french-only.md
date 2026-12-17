## 2026-12-01 16:05:31 — Refocus voice package on French understanding only

**Author:** ALemasson974

**Summary:** The first goal is only to check that the robot understands spoken French, so the chess-specific logic was removed from `chessmate_voice`. The package now does mic → voice detection → faster-whisper (French) → text, with a general French test set and a word-error-rate evaluation. Chess parsing comes later and is still in git history (commit 599ddab).

**Added**
- `ros2_ws/src/chessmate_voice/chessmate_voice/filters.py` — filter for Whisper's invented sentences (moved out of the old `vocab.py`).
- `ros2_ws/src/chessmate_voice/chessmate_voice/metrics.py` — word error rate (WER) and character error rate (CER).
- `ros2_ws/src/chessmate_voice/test/test_metrics.py` — tests for WER/CER and the filter.
- `ros2_ws/src/chessmate_voice/tools/phrases_fr.csv` — 28 everyday French test phrases in 4 categories (short, question, sentence, numbers).

**Changed**
- `ros2_ws/src/chessmate_voice/chessmate_voice/asr_node.py` — no chess vocabulary prompt. New parameters `language`, `initial_prompt` (empty by default) and `beam_size`.
- `ros2_ws/src/chessmate_voice/tools/asr_quicktest.py`, `record_dataset.py`, `eval_asr.py` — general French. The evaluation now reports WER and % of perfect phrases per speaker/condition and per category, ASR time and the worst phrases.
- `ros2_ws/src/chessmate_voice/config/voice.yaml`, `launch/voice.launch.py`, `setup.py`, `package.xml`, `README.md` — ASR node only, no python-chess dependency.
- `BOOSTER_ANALYSIS.md` — §10 rewritten as "First test: make the robot understand spoken French" (scope, how it works, 5-step plan, code explanation, test protocol with targets, troubleshooting, next steps). TL;DR and §0.1 references updated.

**Removed**
- `ros2_ws/src/chessmate_voice/chessmate_voice/french_chess.py`, `intent_node.py`, `vocab.py`, `test/test_french_chess.py` — chess move/command parsing is out of scope for this first test.
