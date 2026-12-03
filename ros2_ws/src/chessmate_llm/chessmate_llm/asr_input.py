"""Lecture des messages publiés par chessmate_voice sur /chessmate/asr/text.

chessmate_voice publie du JSON, par ex. {"text": "Bonjour", "confidence": 0.92}.
On accepte aussi du texte brut (pratique pour les tests avec ros2 topic pub).
"""
import json


def parse_asr_message(data, min_confidence=0.0):
    """Retourne le texte à envoyer au LLM, ou None s'il faut ignorer le message."""
    raw = (data or '').strip()
    if raw.startswith('{'):
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return raw  # pas du JSON valide : on le traite comme du texte
        if not isinstance(payload, dict):
            return None
        text = str(payload.get('text', '')).strip()
        confidence = payload.get('confidence')
        if isinstance(confidence, (int, float)) and confidence < min_confidence:
            return None
        return text or None
    return raw or None
