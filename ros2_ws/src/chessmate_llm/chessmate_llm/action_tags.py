"""Extraction des balises d'action façon Booster : 【[{"cmd":"nod"}]】.

Le LLM peut glisser des balises dans sa réponse ; on les retire du texte
(pour qu'elles ne soient ni affichées ni prononcées) et on les renvoie
séparément sous forme de liste de dicts.
"""
import json
import re

# Crochets « pleine largeur » utilisés par Booster
_TAG_RE = re.compile(r'【(.*?)】', re.DOTALL)


def extract_actions(text):
    """Retourne (texte_nettoyé, liste_d_actions).

    Une balise mal formée est simplement retirée du texte (et ignorée),
    pour ne jamais faire « lire » du JSON au robot.
    """
    actions = []
    for raw in _TAG_RE.findall(text):
        try:
            data = json.loads(raw.strip())
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            data = [data]
        if isinstance(data, list):
            actions.extend(a for a in data if isinstance(a, dict) and 'cmd' in a)
    cleaned = _TAG_RE.sub('', text)
    cleaned = re.sub(r'[ \t]{2,}', ' ', cleaned)
    # retire l'espace laissé avant , ou . (on garde l'espace français avant ! ? ; :)
    cleaned = re.sub(r'\s+([,.…])', r'\1', cleaned).strip()
    return cleaned, actions
