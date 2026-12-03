"""Lecture des messages de chessmate_voice et regroupement en phrases complètes.

chessmate_voice publie sur /chessmate/asr/text un JSON dans un std_msgs/String :
    {"text": "...", "confidence": 0.87, "audio_s": 2.1, "asr_s": 0.9, "latency_s": 1.0, "final": true}

Il ne publie pas de résultats partiels « en streaming » : un message = un énoncé terminé
par un silence. Seule exception : un énoncé de plus de 8 s est coupé par le VAD et arrive
en plusieurs morceaux, tous avec "final": false sauf le dernier. SentenceAssembler recolle
ces morceaux pour que le LLM ne reçoive que des phrases complètes.
"""
import json


def parse_asr_message(data):
    """Retourne (texte, final) à partir du contenu d'un message /chessmate/asr/text.

    Accepte aussi du texte brut (ex. `ros2 topic pub ... "{data: 'Bonjour'}"`), considéré
    comme final. Un message sans clé "final" (ancienne version de chessmate_voice) l'est aussi.
    """
    raw = (data or '').strip()
    if raw.startswith('{'):
        try:
            payload = json.loads(raw)
        except ValueError:
            return raw, True
        if isinstance(payload, dict):
            text = str(payload.get('text', '')).strip()
            final = bool(payload.get('final', not payload.get('partial', False)))
            return text, final
    return raw, True


class SentenceAssembler:
    """Recolle les morceaux non finaux ; rend la phrase complète quand elle est finie.

    push() rend la phrase complète (ou None si on attend la suite).
    flush_if_stale() rend la phrase en attente si la suite n'est jamais arrivée
    (ex. le joueur s'est tu pile après la coupure des 8 s).
    """

    def __init__(self, timeout_s=4.0):
        self.timeout_s = timeout_s
        self.parts = []
        self.last_t = 0.0

    def push(self, text, final, now):
        if text:
            self.parts.append(text)
            self.last_t = now
        if final:
            return self._take()
        return None

    def flush_if_stale(self, now):
        if self.parts and now - self.last_t >= self.timeout_s:
            return self._take()
        return None

    def _take(self):
        sentence = ' '.join(self.parts).strip()
        self.parts = []
        return sentence or None
