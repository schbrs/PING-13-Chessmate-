## 2026-12-07 12:24:27 — Rename tests_llm and add first benchmark results

**Author:** Sacha Barbosa

**Summary:** Renamed the benchmark folder `test_llm/` to `tests_llm/` and added the first benchmark results, run on the PC with ministral-3:3b and ministral-3:8b.

**Added**
- `tests_llm/resultats/20261207_1147_pc_ministral-3-3b.csv` — results for ministral-3:3b on the PC.
- `tests_llm/resultats/20261207_1205_pc_ministral-3-8b.csv` — results for ministral-3:8b on the PC.

**Changed**
- `test_llm/` → `tests_llm/` (`bench_llm.py`, `phrases_test.txt`, content unchanged).
- `tests_llm/bench_llm.py` — comments now name `tests_llm/`.
