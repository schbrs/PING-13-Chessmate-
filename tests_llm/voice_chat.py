#!/usr/bin/env python3
"""Démo vocale Chessmate dans le terminal (Alienware) : micro -> Whisper -> Ollama.

On parle en français au micro, le script affiche :
  - ce que Whisper a compris (transcription),
  - la réponse du LLM (Ollama /api/chat), mot par mot.

Utilisation (push-to-talk) :
  Entrée        -> commence l'enregistrement
  Entrée        -> arrête l'enregistrement, transcrit et envoie au LLM
  texte+Entrée  -> envoie directement le texte tapé (utile si le micro ne marche pas)
  q + Entrée    -> quitter        |   r + Entrée -> oublier la conversation

Exemples :
  python3 voice_chat.py
  python3 voice_chat.py --model ministral-3:8b --whisper large-v3-turbo
  python3 voice_chat.py --list-devices          # liste des micros
  python3 voice_chat.py --device 3              # choisir un micro précis
  python3 voice_chat.py --whisper small --cpu   # sans GPU (plus lent)

Le prompt système est le même que celui du noeud chessmate_llm : il est lu dans
llm_params.yaml (option --params, sinon recherche dans les dossiers habituels).
Dépendances : pip install faster-whisper sounddevice numpy pyyaml
              (+ nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*" pour le GPU)
              sudo apt install libportaudio2
"""
import argparse
import ctypes
import glob
import json
import os
import queue
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
# Emplacements possibles de llm_params.yaml (projet partagé, ros2_ws de l'Alienware...)
PARAMS_CANDIDATES = [
    os.path.join(HERE, '..', 'ros2_ws', 'src', 'chessmate_llm', 'config', 'llm_params.yaml'),
    os.path.join(HERE, '..', 'chessmate_llm', 'config', 'llm_params.yaml'),
    os.path.expanduser('~/ros2_ws/src/chessmate_llm/config/llm_params.yaml'),
    os.path.expanduser('~/repo_chessmate/PING-13-Chessmate-/ros2_ws/src/chessmate_llm/config/llm_params.yaml'),
]
DEFAULT_SYSTEM = ("Tu es Chessmate, un robot qui joue aux échecs. Réponds en français, "
                  "en une seule phrase courte, sans notation d'échecs ni markdown.")
# Vocabulaire donné à Whisper pour mieux reconnaître les mots des échecs
WHISPER_HINT = ("Une partie d'échecs avec Chessmate : roque, cavalier, fou, tour, dame, "
                "roi, pion, échec et mat, pat, en passant, promotion.")
SAMPLE_RATE = 16000  # Whisper travaille en 16 kHz mono


# ---------------------------------------------------------------- paramètres
def load_params(path):
    paths = [path] if path else PARAMS_CANDIDATES
    for p in paths:
        if not os.path.isfile(p):
            continue
        try:
            import yaml
            with open(p, encoding='utf-8') as f:
                prm = yaml.safe_load(f)['chessmate_llm']['ros__parameters']
            print(f'Prompt système lu dans : {os.path.abspath(p)}')
            return prm
        except Exception as e:  # noqa: BLE001
            print(f'({p} illisible -> {e})', file=sys.stderr)
    print('(llm_params.yaml introuvable : prompt système court par défaut)')
    return {}


# ---------------------------------------------------------------- GPU (CUDA)
def preload_cuda_libs():
    """Charge cuBLAS / cuDNN installés par pip (paquets nvidia-*) pour faster-whisper.

    Évite d'avoir à régler LD_LIBRARY_PATH à la main. Sans effet si les paquets
    ne sont pas installés (on utilise alors les bibliothèques du système).
    """
    try:
        import nvidia  # paquet « namespace » créé par nvidia-cublas-cu12 / nvidia-cudnn-cu12
    except ImportError:
        return
    for base in list(nvidia.__path__):
        for sub in ('cublas', 'cudnn'):
            for lib in sorted(glob.glob(os.path.join(base, sub, 'lib', 'lib*.so*'))):
                try:
                    ctypes.CDLL(lib, mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    pass  # certaines libs dépendent d'autres : pas grave


def load_whisper(name, use_cpu):
    preload_cuda_libs()
    from faster_whisper import WhisperModel
    if not use_cpu:
        try:
            print(f'Chargement de Whisper « {name} » sur le GPU (1er lancement : téléchargement)...')
            return WhisperModel(name, device='cuda', compute_type='float16')
        except Exception as e:  # noqa: BLE001
            print(f'  GPU indisponible ({e})\n  -> repli sur le CPU (plus lent)')
    print(f'Chargement de Whisper « {name} » sur le CPU...')
    return WhisperModel(name, device='cpu', compute_type='int8')


def transcribe(model, audio):
    segments, _ = model.transcribe(audio, language='fr', beam_size=5, vad_filter=True,
                                   initial_prompt=WHISPER_HINT,
                                   condition_on_previous_text=False)
    return ' '.join(s.text.strip() for s in segments).strip()


# ---------------------------------------------------------------- micro
def record_until_enter(device):
    """Enregistre le micro jusqu'à ce que l'utilisateur appuie sur Entrée."""
    import numpy as np
    import sounddevice as sd
    blocks = queue.Queue()

    def callback(indata, frames, t, status):  # appelé en arrière-plan par PortAudio
        if status:
            print(f'  (audio : {status})', file=sys.stderr)
        blocks.put(indata.copy())

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype='float32',
                        device=device, callback=callback):
        input('🎤 Enregistrement... parle, puis appuie sur Entrée pour arrêter. ')
    chunks = []
    while not blocks.empty():
        chunks.append(blocks.get())
    if not chunks:
        return None
    audio = np.concatenate(chunks)[:, 0]
    peak = float(np.abs(audio).max())
    if peak < 0.01:
        print(f'  (son très faible, pic = {peak:.3f} : vérifie le micro / --device)')
    return audio


# ---------------------------------------------------------------- Ollama
def chat_stream(host, model, messages, options, think, keep_alive, timeout, quiet=False):
    """Envoie la conversation à Ollama et affiche la réponse au fil de l'eau."""
    payload = {'model': model, 'stream': True, 'keep_alive': keep_alive,
               'options': options, 'messages': messages}
    if think is not None:
        payload['think'] = think
    req = urllib.request.Request(host.rstrip('/') + '/api/chat',
                                 data=json.dumps(payload).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    text = []
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            if not raw.strip():
                continue
            chunk = json.loads(raw)
            if 'error' in chunk:
                raise RuntimeError(chunk['error'])
            piece = chunk.get('message', {}).get('content', '')
            if piece:
                if not quiet:
                    print(piece, end='', flush=True)
                text.append(piece)
    if not quiet:
        print()
    return ''.join(text).strip()


# ---------------------------------------------------------------- main
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host', default=os.environ.get('CHESSMATE_OLLAMA_HOST', 'http://localhost:11434'))
    p.add_argument('--model', default='ministral-3:8b', help='modèle Ollama')
    p.add_argument('--whisper', default='large-v3-turbo',
                   help='modèle Whisper : tiny, base, small, medium, large-v3-turbo, large-v3')
    p.add_argument('--cpu', action='store_true', help='Whisper sur le CPU (sans GPU)')
    p.add_argument('--device', default=None, help='numéro ou nom du micro (voir --list-devices)')
    p.add_argument('--list-devices', action='store_true', help='affiche les micros et quitte')
    p.add_argument('--params', default='', help='chemin de llm_params.yaml')
    p.add_argument('--context', default='', help='contexte de partie à ajouter au prompt (optionnel)')
    p.add_argument('--timeout', type=float, default=120.0)
    a = p.parse_args()

    if a.list_devices:
        import sounddevice as sd
        print(sd.query_devices())
        print('\n> = entrée par défaut. Utilise --device <numéro> pour en choisir une autre.')
        return
    device = int(a.device) if a.device and a.device.isdigit() else a.device

    prm = load_params(a.params)
    system = prm.get('system_prompt') or DEFAULT_SYSTEM
    if a.context:
        system += f'\n\nContexte actuel de la partie : {a.context}'
    options = {'temperature': float(prm.get('temperature', 0.3)),
               'num_predict': int(prm.get('num_predict', 100))}
    think_s = str(prm.get('think', 'auto')).lower()
    think = None if think_s == 'auto' else think_s == 'true'
    keep_alive = prm.get('keep_alive', '30m')
    max_turns = int(prm.get('max_history_turns', 6))

    whisper = load_whisper(a.whisper, a.cpu)

    print(f'Préchauffage de {a.model} sur {a.host}...')
    t0 = time.monotonic()
    try:
        chat_stream(a.host, a.model, [{'role': 'system', 'content': system},
                                      {'role': 'user', 'content': 'Bonjour'}],
                    {**options, 'num_predict': 1}, think, keep_alive, a.timeout, quiet=True)
    except Exception as e:  # noqa: BLE001
        sys.exit(f"Impossible de joindre Ollama ({e}).\n"
                 f"Vérifie : systemctl status ollama   et   ollama list")
    print(f'  prêt en {time.monotonic() - t0:.1f} s\n')

    history = []  # [(question, réponse), ...]
    print('=' * 60)
    print(' Entrée = parler | texte + Entrée = écrire | r = oublier | q = quitter')
    print('=' * 60)
    while True:
        try:
            cmd = input('\n[Entrée pour parler] ').strip()
        except (EOFError, KeyboardInterrupt):
            break
        if cmd.lower() in ('q', 'quit', 'exit'):
            break
        if cmd.lower() == 'r':
            history.clear()
            print('(conversation oubliée)')
            continue

        if cmd:  # texte tapé au clavier
            question = cmd
        else:  # enregistrement vocal
            try:
                audio = record_until_enter(device)
            except KeyboardInterrupt:
                print('\n(enregistrement annulé)')
                continue
            except Exception as e:  # noqa: BLE001
                print(f'Erreur micro : {e}\n  -> essaie --list-devices puis --device <numéro>')
                continue
            if audio is None or len(audio) < SAMPLE_RATE * 0.3:
                print('(enregistrement trop court)')
                continue
            t0 = time.monotonic()
            question = transcribe(whisper, audio)
            dt_asr = time.monotonic() - t0
            if not question:
                print(f"(rien compris, {dt_asr:.1f} s) -> parle plus fort ou plus près du micro")
                continue
            print(f'🗣️  Toi ({dt_asr:.1f} s) : {question}')

        messages = [{'role': 'system', 'content': system}]
        for q, r in history[-max_turns:]:
            messages += [{'role': 'user', 'content': q}, {'role': 'assistant', 'content': r}]
        messages.append({'role': 'user', 'content': question})

        print('🤖 Chessmate : ', end='', flush=True)
        t0 = time.monotonic()
        try:
            reply = chat_stream(a.host, a.model, messages, options, think, keep_alive, a.timeout)
        except Exception as e:  # noqa: BLE001
            print(f'\nErreur Ollama : {e}')
            continue
        print(f'   ({time.monotonic() - t0:.1f} s)')
        history.append((question, reply))

    print('Au revoir !')


if __name__ == '__main__':
    main()
