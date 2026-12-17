## 2026-12-07 11:02:57 — Fix benchmark default params path

**Author:** Sacha Barbosa

**Summary:** `bench_llm.py` looked for `llm_params.yaml` in a folder that doesn't exist in the repo, so without `--params` it silently used its short built-in prompt instead of the robot's. It now finds the package's YAML.

**Changed**
- `test_llm/bench_llm.py` — default `--params` is now `ros2_ws/src/chessmate_llm/config/llm_params.yaml` (repo layout), falling back to `../chessmate_llm/config/llm_params.yaml` when `test_llm/` sits next to the package (e.g. in `ros2_ws/src/` on the robot).
