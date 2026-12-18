## 2026-12-18 10:32:36 — Voice + LLM guide: switch to mistral-small3.2:24b

**Author:** Sacha Barbosa

**Summary:** The Alienware now uses `mistral-small3.2:24b` instead of `ministral-3:8b`. The Alienware voice + LLM guide uses the new model name everywhere, and the quick start no longer loses a model change already made in the settings copy.

**Changed**
- `docs/tests/test_reco_llm.md` — model name `mistral-small3.2:24b` in the quick start (Q4–Q6) and in steps 3.2, 3.3 and 5; LLM timeout raised from 15 s to 30 s for the 24B model; Q4 now backs up `~/llm_params_alienware.yaml` before copying the new repo file, then sets the model again, with a `diff` to re-apply other personal changes; Q1 explains what to do if `llm_params.yaml` was modified in the repo itself (`git stash`); Q5 adds `ollama pull` and a GPU memory note.
