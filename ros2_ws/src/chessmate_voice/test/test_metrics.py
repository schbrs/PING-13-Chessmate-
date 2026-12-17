import pytest

from chessmate_voice.filters import is_hallucination
from chessmate_voice.metrics import cer, normalize, wer, word_errors


def test_normalize():
    assert normalize("Bonjour, ça va ?") == "bonjour ça va"
    assert normalize("L’école d'Ingénieurs") == "l école d ingénieurs"


def test_perfect_transcription():
    assert wer("Quel âge as-tu ?", "quel âge as tu") == 0.0


def test_one_substitution():
    assert wer("je suis un robot", "je suis un rabot") == pytest.approx(0.25)


def test_deletion_and_insertion():
    assert word_errors("il fait très beau", "il fait beau") == (1, 4)
    assert word_errors("il fait beau", "il fait très beau") == (1, 3)


def test_nothing_heard():
    assert wer("bonjour robot", "") == 1.0


def test_accents_count_as_errors():
    assert wer("échecs", "echecs") == 1.0          # accent errors are real errors
    assert cer("échecs", "echecs") == pytest.approx(1 / 6)


def test_hallucination_filter():
    assert is_hallucination("Sous-titres réalisés par la communauté d'Amara.org")
    assert not is_hallucination("Bonjour, je m'appelle Thomas.")
