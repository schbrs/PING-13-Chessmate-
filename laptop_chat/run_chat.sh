#!/usr/bin/env bash
# Starts the chat on the Alienware laptop. All arguments are passed on, e.g.:
#   ./run_chat.sh                     # laptop microphone
#   ./run_chat.sh --source robot      # robot microphone (robot/mic_streamer.py)
#   ./run_chat.sh --source text       # type instead of speaking (tests the LLM only)
#   ./run_chat.sh --list-devices      # list microphones
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="${CHESSMATE_VENV:-$HOME/chessmate_venv}"

if [[ ! -f "$VENV/bin/activate" ]]; then
    echo "No virtual environment at $VENV: run ./setup_alienware.sh first." >&2
    exit 1
fi
# shellcheck disable=SC1091
source "$VENV/bin/activate"

# faster-whisper needs cuBLAS and cuDNN: use the copies installed by pip in the venv.
NV_LIBS="$(python - <<'EOF'
import importlib
paths = []
for name in ("nvidia.cublas.lib", "nvidia.cudnn.lib"):
    try:
        paths.append(list(importlib.import_module(name).__path__)[0])
    except ImportError:
        pass
print(":".join(paths))
EOF
)"
export LD_LIBRARY_PATH="${NV_LIBS}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

cd "$HERE"
exec python -m chessmate_chat "$@"
