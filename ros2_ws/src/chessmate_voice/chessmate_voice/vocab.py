"""Vocabulary shared by the ASR node and the evaluation tools."""

# Whisper's initial_prompt biases the decoder toward these spellings
# (otherwise it may write "cavalier et f3" or "c'est 3").
CHESS_PROMPT = (
    "Partie d'échecs. Cavalier f3, fou c4, dame d1, tour a1, roi e1, pion e4, "
    "e2 en e4, petit roque, grand roque, échec, prend, promotion en dame. "
    "J'abandonne. Annule. À toi."
)

# Whisper (French) invents these sentences on silence or noise: drop them.
HALLUCINATIONS = (
    "amara.org", "sous-titres", "sous-titrage", "merci d'avoir regardé",
    "abonnez-vous", "merci de votre attention",
)
