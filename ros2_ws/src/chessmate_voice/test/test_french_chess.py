import chess
import pytest

from chessmate_voice.french_chess import classify

START = chess.Board()


@pytest.mark.parametrize("text, uci", [
    ("e4", "e2e4"),
    ("Pion E2 en E4.", "e2e4"),
    ("cavalier f3", "g1f3"),
    ("Cavalier en F-3", "g1f3"),
    ("dé quatre", "d2d4"),
    ("J'ai joué cavalier c3", "b1c3"),
])
def test_moves_from_start(text, uci):
    r = classify(text, START)
    assert r["type"] == "move" and r["uci"] == uci


def test_castling():
    b = chess.Board()
    for san in ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]:
        b.push_san(san)
    assert classify("petit roque", b)["uci"] == "e1g1"


def test_capture():
    b = chess.Board("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 2")
    assert classify("e prend d5", b)["uci"] == "e4d5"
    assert classify("exd5", b)["uci"] == "e4d5"


def test_promotion():
    b = chess.Board("8/4P3/8/8/8/8/k7/4K3 w - - 0 1")
    assert classify("e8 promotion cavalier", b)["uci"] == "e7e8n"
    assert classify("pion e8", b)["uci"] == "e7e8q"      # queen by default


def test_ambiguous():
    b = chess.Board("rnbqkbnr/pppppppp/8/8/3P4/5N2/PPP1PPPP/RNBQKB1R w KQkq - 0 1")
    r = classify("cavalier d2", b)
    assert r["type"] == "ambiguous" and set(r["candidates"]) == {"b1d2", "f3d2"}


def test_illegal():
    assert classify("cavalier e5", START)["type"] == "illegal"


@pytest.mark.parametrize("text, name", [
    ("J'abandonne", "resign"),
    ("annule mon coup", "undo"),
    ("c'est à toi", "my_move_done"),
    ("Oui", "yes"),
    ("tu peux me donner un conseil ?", "hint"),
])
def test_commands(text, name):
    assert classify(text, START) == {"type": "command", "name": name}


@pytest.mark.parametrize("text", [
    "Quel temps fait-il aujourd'hui ?",
    "il y a 3 pièces sur la table",
    "C'est quoi ton nom ?",
])
def test_chat(text):
    assert classify(text, START) == {"type": "chat"}
