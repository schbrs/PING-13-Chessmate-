## 2026-12-10 15:05:54 — Setup script first checks what is already installed

**Author:** ALemasson974

**Summary:** The Alienware setup script now starts with a step 0 that lists what is already installed, then skips those steps. Rerunning it, for example after an error, no longer reinstalls or re-downloads everything.

**Changed**
- `laptop_chat/setup_alienware.sh`:
  - New **step 0** shows the state of each item: NVIDIA driver, system packages, Python venv, Ollama (installed / running), the LLM, and the Whisper model.
  - Only missing system packages are installed, and `apt-get update` is skipped when none are missing.
  - The venv is skipped when its libraries import correctly.
  - Ollama is started if installed but not running.
  - The LLM is skipped if `ollama list` shows it.
  - The Whisper model is skipped if it is already in the local cache, which is checked without downloading.
- `laptop_chat/TUTORIAL.md`, `laptop_chat/README.md` — describe step 0, and how to force a reinstall of the venv.
