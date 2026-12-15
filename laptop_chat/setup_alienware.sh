#!/usr/bin/env bash
# Installation unique sur l'Alienware (Ubuntu 24.04, RTX 5090 24 Go).
#   ./setup_alienware.sh [modele-ollama]        modèle par défaut : mistral-small3.2:24b
# Installe : paquets système (dont Stockfish et Tkinter pour le jeu d'échecs), un environnement
# Python avec Whisper et python-chess, Ollama, le LLM et le modèle Whisper.
# Un seul LLM, Mistral Small 24B (~15 Go de VRAM), sert à tout : la conversation vocale,
# les commentaires de la partie et les questions sur la partie. Il n'est chargé qu'une fois.
# L'étape 0 vérifie ce qui est déjà installé : ces étapes sont sautées, on peut relancer le script sans risque.
# Horloge de l'ordinateur fausse : apt ignore la date, et l'heure est remise à l'heure d'Internet
# avant les téléchargements HTTPS (sinon les certificats semblent invalides). CHESSMATE_KEEP_CLOCK=1 pour ne pas y toucher.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="${CHESSMATE_VENV:-$HOME/chessmate_venv}"
MODEL="${1:-mistral-small3.2:24b}"           # doit correspondre à chat_config.toml et chess_config.toml
WHISPER="${CHESSMATE_WHISPER:-large-v3}"     # doit correspondre à [asr] model dans chat_config.toml
APT_PACKAGES=(python3-venv python3-dev python3-tk fonts-dejavu-core libportaudio2 portaudio19-dev curl stockfish)

# ---------- vérifications (0 = déjà installé) ----------
have_gpu()       { command -v nvidia-smi >/dev/null && nvidia-smi >/dev/null 2>&1; }
missing_apt()    { local p; for p in "${APT_PACKAGES[@]}"; do
                       dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "install ok installed" || echo "$p"
                   done; }
have_stockfish() { command -v stockfish >/dev/null || [ -x /usr/games/stockfish ]; }
have_venv()      { [ -x "$VENV/bin/python" ] && "$VENV/bin/python" -c \
                       "import chess, faster_whisper, numpy, sounddevice, webrtcvad, nvidia.cublas.lib, nvidia.cudnn.lib" 2>/dev/null; }
have_ollama()    { command -v ollama >/dev/null; }
ollama_up()      { curl -fsS --max-time 3 http://localhost:11434/api/version >/dev/null 2>&1; }
have_model()     { local want="$MODEL"; [[ "$want" == *:* ]] || want="$want:latest"
                   ollama_up && ollama list 2>/dev/null | awk 'NR>1 {print $1}' | grep -xF "$want" >/dev/null; }
have_whisper()   { [ -x "$VENV/bin/python" ] && "$VENV/bin/python" -c \
                       "from faster_whisper import download_model; download_model('$WHISPER', local_files_only=True)" >/dev/null 2>&1; }

status() { if "$@"; then echo "installé"; else echo "MANQUANT"; fi; }

# apt vérifie toujours les signatures des paquets, mais plus leur date (horloge fausse).
APT_IGNORE_DATE=(-o Acquire::Check-Valid-Until=false -o Acquire::Check-Date=false)

# Heure donnée par un serveur web, en HTTP simple (sans certificat, donc lisible même avec une horloge fausse).
internet_time() {
    local url="http://archive.ubuntu.com/ubuntu/" headers
    if command -v curl >/dev/null; then headers="$(curl -sI --max-time 8 "$url" 2>/dev/null || true)"
    else headers="$(wget -qS --spider --timeout=8 "$url" 2>&1 || true)"; fi
    printf '%s\n' "$headers" | tr -d '\r' | sed -n 's/^ *[Dd]ate: *//p' | head -n 1
}

fix_clock() {
    if [ "${CHESSMATE_KEEP_CLOCK:-0}" = 1 ]; then echo "horloge laissée telle quelle (CHESSMATE_KEEP_CLOCK=1)"; return; fi
    local net net_s now_s diff
    net="$(internet_time)"
    if [ -z "$net" ] || ! net_s="$(date -d "$net" +%s 2>/dev/null)"; then
        echo "Heure d'Internet introuvable : horloge non vérifiée. Si un téléchargement échoue (certificat),"
        echo "mettre l'ordinateur à l'heure, par exemple : sudo date -s '2026-12-15 14:00'"
        return
    fi
    now_s="$(date +%s)"; diff=$(( now_s > net_s ? now_s - net_s : net_s - now_s ))
    if [ "$diff" -le 300 ]; then echo "horloge à l'heure (écart ${diff} s)"; return; fi
    echo "Horloge fausse de ${diff} s : remise à l'heure d'Internet ($net)"
    sudo date -s "$net" >/dev/null
    sudo timedatectl set-ntp true 2>/dev/null || true     # garder l'heure à jour automatiquement si le réseau le permet
    echo "maintenant : $(date)"
}

echo "== 0/5 Horloge, et ce qui est déjà installé"
fix_clock
echo
MISSING_APT="$(missing_apt | xargs)"
printf "  %-34s %s\n" \
    "Pilote NVIDIA"                     "$(status have_gpu)" \
    "Paquets système"                   "$([ -z "$MISSING_APT" ] && echo installés || echo "MANQUANTS : $MISSING_APT")" \
    "Stockfish (jeu d'échecs)"          "$(status have_stockfish)" \
    "Environnement Python ($VENV)"      "$(status have_venv)" \
    "Ollama"                            "$(have_ollama && { ollama_up && echo "installé, démarré" || echo "installé, NON démarré"; } || echo MANQUANT)" \
    "LLM $MODEL"                        "$(status have_model)" \
    "Whisper $WHISPER"                  "$(status have_whisper)"
echo

echo "== 1/5 Carte graphique"
if ! have_gpu; then
    echo "Pilote NVIDIA absent ou en panne. Lancer : sudo ubuntu-drivers install   puis redémarrer, puis relancer ce script." >&2
    exit 1
fi
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

echo "== 2/5 Paquets système (dont Stockfish et Tkinter pour le jeu d'échecs)"
if [ -z "$MISSING_APT" ]; then
    echo "déjà installés, étape sautée"
else
    sudo apt-get "${APT_IGNORE_DATE[@]}" update
    # shellcheck disable=SC2086
    sudo apt-get install -y $MISSING_APT
fi

echo "== 3/5 Environnement Python dans $VENV"
if have_venv; then
    echo "déjà installé, étape sautée (supprimer $VENV pour tout réinstaller)"
else
    python3 -m venv "$VENV"
    "$VENV/bin/pip" install --upgrade pip
    "$VENV/bin/pip" install -r "$HERE/requirements.txt"
fi

echo "== 4/5 Ollama et le LLM ($MODEL)"
if have_ollama; then
    echo "Ollama déjà installé"
else
    curl -fsSL https://ollama.com/install.sh | sh      # installateur officiel, crée le service ollama
fi
if ! ollama_up; then
    echo "Démarrage du service Ollama ..."
    sudo systemctl start ollama
    for _ in $(seq 10); do ollama_up && break; sleep 1; done
fi
if have_model; then
    echo "$MODEL déjà téléchargé, étape sautée"
else
    ollama pull "$MODEL"
fi

echo "== 5/5 Modèle Whisper (téléchargement seulement)"
if have_whisper; then
    echo "$WHISPER déjà téléchargé, étape sautée"
else
    "$VENV/bin/python" -c "from faster_whisper import download_model; download_model('$WHISPER')"
fi

echo
echo "Terminé."
echo "  Tester le LLM seul (au clavier) :     ./run_chat.sh --source text"
echo "  Parler à l'ordinateur :               ./run_chat.sh"
echo "  Jouer aux échecs avec Chessmate :     ./run_chess.sh"
echo "  Banc de test des commentaires :       ./run_chess.sh bench --limit 5"
if [ "$MODEL" != "mistral-small3.2:24b" ]; then
    echo
    echo "Attention : vous avez choisi $MODEL. Mettez ce nom dans chat_config.toml ([llm] model)"
    echo "et dans chess_config.toml ([conversation] et [commentator] model)."
fi
