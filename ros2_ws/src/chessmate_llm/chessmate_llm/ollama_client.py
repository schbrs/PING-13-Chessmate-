"""Client HTTP minimal pour l'API Ollama (/api/chat), sans dépendance externe.

Utilisable seul pour tester la liaison robot -> Alienware :
    ros2 run chessmate_llm ollama_cli --host http://<IP-Alienware>:11434 --model mistral "Bonjour !"

Adresse d'Ollama, par ordre de priorité : paramètre/--host, sinon variable
d'environnement CHESSMATE_OLLAMA_HOST, sinon http://localhost:11434.
"""
import argparse
import json
import os
import urllib.error
import urllib.request


class OllamaError(RuntimeError):
    pass


def resolve_host(value=''):
    """Adresse d'Ollama : valeur donnée > $CHESSMATE_OLLAMA_HOST > localhost."""
    return (value or os.environ.get('CHESSMATE_OLLAMA_HOST') or 'http://localhost:11434').strip()


class OllamaClient:
    def __init__(self, host, model, timeout=60.0, keep_alive='30m',
                 options=None, think=None):
        self.host = host.rstrip('/')
        self.model = model
        self.timeout = timeout
        self.keep_alive = keep_alive
        self.options = options or {}
        # think=None -> paramètre non envoyé (modèles sans mode "réflexion")
        # think=False -> désactive la réflexion des modèles type qwen3 (plus rapide)
        self.think = think

    def _post(self, path, payload):
        req = urllib.request.Request(
            self.host + path,
            data=json.dumps(payload).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            body = e.read().decode('utf-8', 'replace')
            raise OllamaError(f'HTTP {e.code} sur {path} : {body}') from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise OllamaError(f'Ollama injoignable ({self.host}) : {e}') from e

    def chat(self, messages):
        payload = {
            'model': self.model,
            'messages': messages,
            'stream': False,
            'keep_alive': self.keep_alive,
            'options': self.options,
        }
        if self.think is not None:
            payload['think'] = self.think
        data = self._post('/api/chat', payload)
        try:
            return data['message']['content']
        except (KeyError, TypeError) as e:
            raise OllamaError(f'Réponse inattendue : {data}') from e

    def warmup(self):
        """Charge le modèle en VRAM (requête vide) pour éviter la latence du 1er tour."""
        self._post('/api/chat', {'model': self.model, 'messages': [],
                                 'keep_alive': self.keep_alive})


def main():
    p = argparse.ArgumentParser(description='Test rapide de la connexion à Ollama')
    p.add_argument('prompt', nargs='?', default='Bonjour, tu joues aux échecs ?')
    p.add_argument('--host', default='', help='défaut : $CHESSMATE_OLLAMA_HOST ou localhost')
    p.add_argument('--model', default='mistral')
    args = p.parse_args()
    client = OllamaClient(resolve_host(args.host), args.model)
    print(client.chat([{'role': 'user', 'content': args.prompt}]))


if __name__ == '__main__':
    main()
