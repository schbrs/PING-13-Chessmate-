## 2026-12-07 10:59:45 — Add LLM benchmark

**Author:** Sacha Barbosa

**Summary:** Added a standard-library benchmark that sends a list of French test phrases to an Ollama server with the Chessmate prompt, measures latency and token speed, and writes a CSV with columns to grade the answers by hand. Meant to compare models and machines (PC, Alienware, robot).

**Added**
- `test_llm/bench_llm.py` — benchmark: warmup, streaming request per phrase, time to first token, total time, generation and prompt token/s, answer length; CSV in `test_llm/resultats/` plus a summary (median, p95).
- `test_llm/phrases_test.txt` — 20 test phrases (greetings, rules, game state, off-topic, emotions) and 3 with a game context (`CONTEXTE: ... || question`).
