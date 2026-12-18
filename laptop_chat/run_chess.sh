#!/usr/bin/env bash
# Chess game with Chessmate's comments, on the Alienware (Ubuntu). All arguments are passed on, e.g.:
#   ./run_chess.sh                                         # models of chess_config.toml
#   ./run_chess.sh --no-llm                                # just play against Stockfish
#   ./run_chess.sh --voice local                           # push-to-talk with the laptop mic (default: robot mic)
#   ./run_chess.sh bench --limit 5                         # run the benchmark instead
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="${CHESSMATE_VENV:-$HOME/chessmate_venv}"

if [[ ! -f "$VENV/bin/activate" ]]; then
    echo "No virtual environment at $VENV: run ./setup_alienware.sh first." >&2
    exit 1
fi
# shellcheck disable=SC1091
source "$VENV/bin/activate"

# Whisper (push-to-talk) needs cuBLAS and cuDNN: use the copies installed by pip in the venv.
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
if [[ "${1:-}" == "bench" ]]; then
    shift
    exec python -m chess_game.bench "$@"
fi
exec python -m chess_game "$@"
