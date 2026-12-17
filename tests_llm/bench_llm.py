#!/usr/bin/env python3
"""Banc d'essai des LLM pour Chessmate (Ollama), sans dépendance externe.

Envoie chaque phrase de phrases_test.txt au serveur Ollama, avec le même prompt
système que le noeud chessmate_llm, et mesure :
  - ttft_s      : temps avant le premier token (côté client, réseau compris)
  - total_s     : temps total de la réponse (côté client)
  - gen_tok_s   : débit de génération (eval_count / eval_duration d'Ollama)
  - prompt_tok_s: débit de lecture du prompt
  - n_tokens    : longueur de la réponse
Les résultats vont dans un CSV (une ligne par phrase) + un résumé à l'écran.

Exemples :
  # PC de Sacha (Ollama local)
  python3 bench_llm.py --host http://localhost:11434 --model ministral-3:3b --tag pc
  # Alienware vu depuis le robot
  python3 bench_llm.py --host http://192.168.10.XX:11434 --model mistral --tag alienware
  # Robot (Ollama dans le conteneur Jetson)
  python3 bench_llm.py --host http://localhost:11434 --model ministral-3:3b --tag robot_vision_on

Le prompt système est lu dans --params (llm_params.yaml du paquet) si PyYAML est
installé (c'est le cas sur une machine ROS 2) ; sinon un prompt court par défaut.
"""
import argparse
import csv
import json
import os
import statistics
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
_PARAMS_CANDIDATES = [
    # dépôt : tests_llm/ à la racine, paquet dans ros2_ws/src/chessmate_llm
    os.path.join(HERE, '..', 'ros2_ws', 'src', 'chessmate_llm', 'config', 'llm_params.yaml'),
    # tests_llm/ copié à côté du paquet (ex. dans ros2_ws/src/ sur le robot)
    os.path.join(HERE, '..', 'chessmate_llm', 'config', 'llm_params.yaml'),
]
DEFAULT_PARAMS = os.path.normpath(next((c for c in _PARAMS_CANDIDATES if os.path.isfile(c)),
                                       _PARAMS_CANDIDATES[0]))
DEFAULT_SYSTEM = ("Tu es Chessmate, un robot qui joue aux échecs. Réponds en français, "
                  "en une seule phrase courte, sans notation d'échecs ni markdown.")


def load_params(path):
    try:
        import yaml
        with open(path, encoding='utf-8') as f:
            return yaml.safe_load(f)['chessmate_llm']['ros__parameters']
    except Exception as e:  # noqa: BLE001
        print(f'(prompt par défaut : {path} illisible -> {e})', file=sys.stderr)
        return {}


def load_phrases(path):
    out = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            ctx = ''
            if line.startswith('CONTEXTE:') and '||' in line:
                ctx, line = line[len('CONTEXTE:'):].split('||', 1)
            out.append((ctx.strip(), line.strip()))
    return out


def ask(host, model, system, question, options, think, keep_alive, timeout):
    payload = {'model': model, 'stream': True, 'keep_alive': keep_alive,
               'options': options,
               'messages': [{'role': 'system', 'content': system},
                            {'role': 'user', 'content': question}]}
    if think is not None:
        payload['think'] = think
    req = urllib.request.Request(host.rstrip('/') + '/api/chat',
                                 data=json.dumps(payload).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    t0 = time.monotonic()
    ttft, text, final = None, [], {}
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            if not raw.strip():
                continue
            chunk = json.loads(raw)
            piece = chunk.get('message', {}).get('content', '')
            if piece and ttft is None:
                ttft = time.monotonic() - t0
            text.append(piece)
            if chunk.get('done'):
                final = chunk
    total = time.monotonic() - t0

    def rate(n, d):
        return round(final.get(n, 0) / (final[d] / 1e9), 1) if final.get(d) else ''
    return {'ttft_s': round(ttft or total, 2), 'total_s': round(total, 2),
            'gen_tok_s': rate('eval_count', 'eval_duration'),
            'prompt_tok_s': rate('prompt_eval_count', 'prompt_eval_duration'),
            'n_tokens': final.get('eval_count', ''),
            'reponse': ''.join(text).strip().replace('\n', ' ')}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host', default=os.environ.get('CHESSMATE_OLLAMA_HOST', 'http://localhost:11434'))
    p.add_argument('--model', required=True)
    p.add_argument('--tag', default='', help='étiquette libre : pc, alienware, robot_vision_on...')
    p.add_argument('--phrases', default=os.path.join(HERE, 'phrases_test.txt'))
    p.add_argument('--params', default=DEFAULT_PARAMS)
    p.add_argument('--think', choices=['auto', 'true', 'false'], default=None,
                   help='défaut : valeur du YAML ; "false" pour qwen3, smollm3...')
    p.add_argument('--repeat', type=int, default=1, help='passes sur le corpus (3 conseillé)')
    p.add_argument('--timeout', type=float, default=120.0)
    p.add_argument('--out', default='')
    a = p.parse_args()

    prm = load_params(a.params)
    system = prm.get('system_prompt') or DEFAULT_SYSTEM
    options = {'temperature': float(prm.get('temperature', 0.3)),
               'num_predict': int(prm.get('num_predict', 100))}
    think_s = (a.think or str(prm.get('think', 'auto'))).lower()
    think = None if think_s == 'auto' else think_s == 'true'
    keep_alive = prm.get('keep_alive', '30m')
    phrases = load_phrases(a.phrases)

    print(f'Préchauffage de {a.model} sur {a.host}...')
    t0 = time.monotonic()
    ask(a.host, a.model, system, 'Bonjour', options, think, keep_alive, a.timeout)
    print(f'  chargé en {time.monotonic() - t0:.1f} s')

    stamp = time.strftime('%Y%m%d_%H%M')
    out = a.out or os.path.join(HERE, 'resultats',
                                f"{stamp}_{a.tag or 'test'}_{a.model.replace(':', '-').replace('/', '_')}.csv")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    rows = []
    for r in range(a.repeat):
        for i, (ctx, q) in enumerate(phrases, 1):
            sys_full = system + (f'\n\nContexte actuel de la partie : {ctx}' if ctx else '')
            try:
                res = ask(a.host, a.model, sys_full, q, options, think, keep_alive, a.timeout)
            except Exception as e:  # noqa: BLE001
                res = {'ttft_s': '', 'total_s': '', 'gen_tok_s': '', 'prompt_tok_s': '',
                       'n_tokens': '', 'reponse': f'ERREUR : {e}'}
            row = {'tag': a.tag, 'modele': a.model, 'passe': r + 1, 'id': i,
                   'question': q, 'contexte': ctx, **res,
                   'note_francais_1a5': '', 'regles_ok_oui_non': '', 'hallucination_oui_non': ''}
            rows.append(row)
            print(f"[{r + 1}.{i:02d}] {res['total_s']} s | {q} -> {res['reponse']}")

    with open(out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=';')
        w.writeheader()
        w.writerows(rows)

    ok = [x for x in rows if isinstance(x['total_s'], float)]
    if ok:
        tot = sorted(x['total_s'] for x in ok)
        p95 = tot[min(len(tot) - 1, int(0.95 * len(tot)))]
        gen = [x['gen_tok_s'] for x in ok if x['gen_tok_s'] != '']
        print('\n=== Résumé ===')
        print(f"réponses OK : {len(ok)}/{len(rows)}")
        print(f"TTFT médian : {statistics.median(x['ttft_s'] for x in ok):.2f} s")
        print(f"total médian : {statistics.median(tot):.2f} s | p95 : {p95:.2f} s")
        if gen:
            print(f"génération médiane : {statistics.median(gen):.1f} tokens/s")
    print(f'CSV : {out}  (colonnes de notation à remplir à la main)')


if __name__ == '__main__':
    main()
