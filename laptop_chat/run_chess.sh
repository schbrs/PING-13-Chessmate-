#!/usr/bin/env bash
# Chess game with Chessmate's comments, on the Alienware (Ubuntu). All arguments are passed on, e.g.:
#   ./run_chess.sh                                         # models of chess_config.toml
#   ./run_chess.sh --commentator-model ministral-3:8b      # small commentator, big conversation model
#   ./run_chess.sh --no-llm                                # just play against Stockfish
#   ./run_chess.sh bench --models mistral-small3.2:24b,ministral-3:8b   # run the benchmark instead
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="${CHESSMATE_VENV:-$HOME/chessmate_venv}"

if [[ ! -f "$VENV/bin/activate" ]]; then
    echo "No virtual environment at $VENV: run ./setup_alienware.sh first." >&2
    exit 1
fi
# shellcheck disable=SC1091
source "$VENV/bin/activate"
cd "$HERE"
if [[ "${1:-}" == "bench" ]]; then
    shift
    exec python -m chess_game.bench "$@"
fi
exec python -m chess_game "$@"
