#!/usr/bin/env bash
# CHESSMATE : test du jeu + LLM sur l'Alienware (Ubuntu, ministral-3:8b). Voir docs/tests/GAME_TEST_ALIENWARE.md.
#
#   bash tests_game/test_game_alienware.sh                vérifications + tests unitaires + partie (ministral-3:8b)
#   bash tests_game/test_game_alienware.sh check          vérifications seulement
#   bash tests_game/test_game_alienware.sh unit           tests unitaires seulement (niveau 1)
#   bash tests_game/test_game_alienware.sh game           partie seulement (niveau 3, sans ROS)
#   bash tests_game/test_game_alienware.sh ros            test de llm_node par les topics (niveau 2, ROS)
#   MODEL=ministral-3:3b COOLDOWN=0 bash tests_game/test_game_alienware.sh game

STEP="${1:-all}"
MODEL="${MODEL:-ministral-3:8b}"
OLLAMA="${OLLAMA_HOST_URL:-${CHESSMATE_OLLAMA_HOST:-http://localhost:11434}}"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO" || exit 1
export PYTHONDONTWRITEBYTECODE=1

step() { printf '\n\033[36m=== %s ===\033[0m\n' "$1"; }
ok()   { printf '  \033[32mOK\033[0m  %s\n' "$1"; }
bad()  { printf '  \033[33m!!\033[0m  %s\n' "$1"; }

# Stockfish : $STOCKFISH_PATH, sinon le PATH, sinon /usr/games/stockfish (paquet apt)
if [ -z "$STOCKFISH_PATH" ] && ! command -v stockfish >/dev/null && [ -x /usr/games/stockfish ]; then
    export STOCKFISH_PATH=/usr/games/stockfish
fi

check() {
    step "Vérifications"
    local good=0
    if command -v python3 >/dev/null; then ok "$(python3 --version)"; else bad "python3 introuvable"; good=1; fi
    if python3 -c "import tkinter" 2>/dev/null; then ok "tkinter"; else bad "tkinter manquant : sudo apt install python3-tk"; good=1; fi
    for f in CHESSMATE/chessmate.py CHESSMATE/vendor/chess/__init__.py \
             ros2_ws/src/chessmate_game/chessmate_game/analyzer.py \
             ros2_ws/src/chessmate_llm/chessmate_llm/chat_session.py; do
        if [ -f "$f" ]; then ok "$f"; else bad "$f manquant (bonne branche ? git checkout feature/chessmate_game_alienware)"; good=1; fi
    done
    local sf="${STOCKFISH_PATH:-$(command -v stockfish)}"
    if [ -n "$sf" ] && [ -x "$sf" ]; then ok "Stockfish : $sf"
    else bad "Stockfish introuvable : sudo apt install stockfish"; good=1; fi
    if [ -n "$DISPLAY$WAYLAND_DISPLAY" ]; then ok "écran disponible (fenêtre tkinter)"
    else bad "pas d'écran (\$DISPLAY vide) : lancer depuis la session graphique, pas en SSH"; fi
    if command -v nvidia-smi >/dev/null; then ok "GPU : $(nvidia-smi --query-gpu=name --format=csv,noheader | head -1)"
    else bad "nvidia-smi introuvable : Ollama tournera sur le CPU"; fi
    if models=$(curl -s --max-time 5 "$OLLAMA/api/tags"); then
        ok "Ollama joignable ($OLLAMA)"
        if echo "$models" | grep -q "\"$MODEL\""; then ok "modèle $MODEL présent"
        else bad "modèle $MODEL absent : ollama pull $MODEL"; good=1; fi
    else
        bad "Ollama injoignable sur $OLLAMA : sudo systemctl start ollama"; good=1
    fi
    return $good
}

unit() {
    step "Niveau 1 : tests unitaires (chessmate_game, chessmate_llm)"
    python3 -B -m unittest discover -s ros2_ws/src/chessmate_game/test -v || return 1
    python3 -B -m unittest discover -s ros2_ws/src/chessmate_llm/test -v || return 1
    ok "Tous les tests passent"
}

game() {
    step "Niveau 3 : partie virtuelle avec $MODEL (sans ROS)"
    local args=(-B CHESSMATE/chessmate.py --llm --model "$MODEL" --host "$OLLAMA")
    [ -n "$COOLDOWN" ] && args+=(--cooldown "$COOLDOWN")
    echo "  python3 ${args[*]}"
    echo "  (le journal s'affiche ici et dans le panneau de droite ; fermer la fenêtre pour finir)"
    python3 "${args[@]}"
}

ros() {
    step "Niveau 2 : llm_node par les topics ROS"
    if ! command -v ros2 >/dev/null; then
        bad "ROS 2 non chargé : source /opt/ros/<distro>/setup.bash et ros2_ws/install/setup.bash"; return 1
    fi
    if ! ros2 node list 2>/dev/null | grep -q "/chessmate_llm"; then
        bad "llm_node ne tourne pas. Dans un autre terminal :"
        echo "      ros2 launch chessmate_llm llm.launch.py params_file:=\$HOME/llm_params_alienware.yaml"
        return 1
    fi
    python3 -B tests_game/ros_event_test.py
}

case "$STEP" in
    check) check ;;
    unit)  unit ;;
    game)  game ;;
    ros)   ros ;;
    all)   check || { bad "Corriger les points ci-dessus, puis relancer."; exit 1; }
           unit || exit 1
           game ;;
    *)     echo "Étape inconnue : $STEP (check | unit | game | ros | all)"; exit 2 ;;
esac
