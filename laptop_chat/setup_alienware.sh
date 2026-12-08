#!/usr/bin/env bash
# One-time setup of the Alienware laptop (Ubuntu 24.04, RTX 5090 24 GB).
#   ./setup_alienware.sh [ollama-model]        default model: mistral-small3.2:24b
# Installs: system packages, a Python venv with Whisper, Ollama, the LLM, the Whisper model.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="${CHESSMATE_VENV:-$HOME/chessmate_venv}"
MODEL="${1:-mistral-small3.2:24b}"

echo "== 1/5 GPU"
if ! command -v nvidia-smi >/dev/null; then
    echo "NVIDIA driver missing. Run: sudo ubuntu-drivers install   then reboot, then rerun this script." >&2
    exit 1
fi
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

echo "== 2/5 System packages"
sudo apt-get update
sudo apt-get install -y python3-venv python3-dev libportaudio2 portaudio19-dev curl

echo "== 3/5 Python environment in $VENV"
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install -r "$HERE/requirements.txt"

echo "== 4/5 Ollama and the LLM ($MODEL)"
if ! command -v ollama >/dev/null; then
    curl -fsSL https://ollama.com/install.sh | sh      # official installer, creates the ollama service
fi
ollama pull "$MODEL"

echo "== 5/5 Whisper model (download only)"
"$VENV/bin/python" -c "from faster_whisper import WhisperModel; WhisperModel('large-v3-turbo', device='cpu', compute_type='int8')"

echo
echo "Done. Test the LLM alone:   ./run_chat.sh --source text"
echo "Then speak to the laptop:   ./run_chat.sh"
