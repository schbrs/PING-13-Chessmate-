## 2026-12-18 10:27:02 — Quick start in test_reco_llm.md when the environment already exists

**Author:** Sacha Barbosa

**Summary:** Added a quick-start section to the Alienware voice + LLM test guide, for when the Python environment and settings already exist and you only want to update the code, start the nodes and check the chain.

**Changed**
- `docs/tests/test_reco_llm.md` — new "Quick start: the environment already exists" section (Q1–Q7): update to `main`, check the environment (with the fix for an environment recreated without `--system-site-packages` by `laptop_chat/setup_alienware.sh`), clean rebuild of the three packages, refresh the LLM settings copy, check Ollama, a table to start the 4 terminals, and 5 checks from both nodes running to the game events test. Also: a pointer to it at the top, the `Prêt : …` log line updated to the current node, and the `rclpy` troubleshooting row mentions the `pyvenv.cfg` fix.
