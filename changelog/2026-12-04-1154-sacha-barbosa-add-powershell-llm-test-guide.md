## 2026-12-04 11:54:53 — Add PowerShell LLM test guide

**Author:** Sacha Barbosa

**Summary:** Step-by-step guide to test the Chessmate LLM by hand from Windows PowerShell, without ROS2: Ollama setup and checks, raw model test, the package's Python client, and a full Chessmate conversation (prompt read from llm_params.yaml, history, game context) with the standard 7-question scenario. Commands were checked on this PC with Ollama and mistral.

**Added**
- `LLM_TEST_POWERSHELL.md` — prerequisites, starting Ollama, three test levels, PowerShell functions (`Ask-Chessmate`, `Set-ChessmateContext`, `Reset-Chessmate`, `Start-ChessmateChat`), what a good answer looks like, trying other settings and models, Ollama commands, troubleshooting.
