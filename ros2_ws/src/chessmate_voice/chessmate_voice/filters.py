"""Filters for Whisper output."""

# On silence or noise, Whisper (French) sometimes "hears" subtitle credits from its
# training data. These texts are never real speech: drop them.
HALLUCINATIONS = (
    "amara.org", "sous-titres", "sous-titrage", "merci d'avoir regardé",
    "abonnez-vous", "merci de votre attention",
)


def is_hallucination(text: str) -> bool:
    t = text.lower()
    return any(h in t for h in HALLUCINATIONS)
