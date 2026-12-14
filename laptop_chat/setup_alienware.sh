#!/usr/bin/env bash
# One-time setup of the Alienware laptop (Ubuntu 24.04, RTX 5090 24 GB).
#   ./setup_alienware.sh [ollama-model]        default model: mistral-small3.2:24b
# Installs: system packages, a Python venv with Whisper, Ollama, the LLM, the Whisper model.
# Step 0 checks what is already installed: those steps are skipped, so rerunning is fast and safe.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="${CHESSMATE_VENV:-$HOME/chessmate_venv}"
MODEL="${1:-mistral-small3.2:24b}"
WHISPER="${CHESSMATE_WHISPER:-large-v3}"   # must match [asr] model in chat_config.toml
APT_PACKAGES=(python3-venv python3-dev python3-tk libportaudio2 portaudio19-dev curl stockfish)   # python3-tk + stockfish: chess game

# ---------- checks (return 0 = already installed) ----------
have_gpu()      { command -v nvidia-smi >/dev/null && nvidia-smi >/dev/null 2>&1; }
missing_apt()   { local p; for p in "${APT_PACKAGES[@]}"; do
                      dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "install ok installed" || echo "$p"
                  done; }
have_venv()     { [ -x "$VENV/bin/python" ] && "$VENV/bin/python" -c \
                      "import chess, faster_whisper, numpy, sounddevice, webrtcvad, nvidia.cublas.lib, nvidia.cudnn.lib" 2>/dev/null; }
have_ollama()   { command -v ollama >/dev/null; }
ollama_up()     { curl -fsS --max-time 3 http://localhost:11434/api/version >/dev/null 2>&1; }
have_model()    { local want="$MODEL"; [[ "$want" == *:* ]] || want="$want:latest"
                  ollama_up && ollama list 2>/dev/null | awk 'NR>1 {print $1}' | grep -xF "$want" >/dev/null; }
have_whisper()  { [ -x "$VENV/bin/python" ] && "$VENV/bin/python" -c \
                      "from faster_whisper import download_model; download_model('$WHISPER', local_files_only=True)" >/dev/null 2>&1; }

status() { if "$@"; then echo "installed"; else echo "MISSING"; fi; }

echo "== 0/5 What is already installed"
MISSING_APT="$(missing_apt | xargs)"
printf "  %-28s %s\n" \
    "NVIDIA driver"               "$(status have_gpu)" \
    "System packages"             "$([ -z "$MISSING_APT" ] && echo installed || echo "MISSING: $MISSING_APT")" \
    "Python venv ($VENV)"         "$(status have_venv)" \
    "Ollama"                      "$(have_ollama && { ollama_up && echo "installed, running" || echo "installed, NOT running"; } || echo MISSING)" \
    "LLM $MODEL"                  "$(status have_model)" \
    "Whisper $WHISPER"            "$(status have_whisper)"
echo

echo "== 1/5 GPU"
if ! have_gpu; then
    echo "NVIDIA driver missing or not working. Run: sudo ubuntu-drivers install   then reboot, then rerun this script." >&2
    exit 1
fi
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

echo "== 2/5 System packages"
if [ -z "$MISSING_APT" ]; then
    echo "already installed, skipped"
else
    sudo apt-get update
    # shellcheck disable=SC2086
    sudo apt-get install -y $MISSING_APT
fi

echo "== 3/5 Python environment in $VENV"
if have_venv; then
    echo "already installed, skipped (delete $VENV to reinstall)"
else
    python3 -m venv "$VENV"
    "$VENV/bin/pip" install --upgrade pip
    "$VENV/bin/pip" install -r "$HERE/requirements.txt"
fi

echo "== 4/5 Ollama and the LLM ($MODEL)"
if have_ollama; then
    echo "Ollama already installed"
else
    curl -fsSL https://ollama.com/install.sh | sh      # official installer, creates the ollama service
fi
if ! ollama_up; then
    echo "Starting the Ollama service ..."
    sudo systemctl start ollama
    for _ in $(seq 10); do ollama_up && break; sleep 1; done
fi
if have_model; then
    echo "$MODEL already downloaded, skipped"
else
    ollama pull "$MODEL"
fi

echo "== 5/5 Whisper model (download only)"
if have_whisper; then
    echo "$WHISPER already downloaded, skipped"
else
    "$VENV/bin/python" -c "from faster_whisper import download_model; download_model('$WHISPER')"
fi

echo
echo "Done. Test the LLM alone:   ./run_chat.sh --source text"
echo "Then speak to the laptop:   ./run_chat.sh"
