"""Chessmate as a partner: when it talks, and what the LLM receives."""
import random

import chess

from chess_game import truth
from chess_game.analysis import MoveReview
from chess_game.commentator import load_config, make_llm
from chess_game.partner import (Partner, TalkPolicy, event_of, game_context, speak_after_own_move,
                                speak_after_player_move)


def board_after(*sans):
    b = chess.Board()
    for san in sans:
        b.push_san(san)
    return b


class Dice:
    """A random.Random whose random() always gives the same value."""

    def __init__(self, value):
        self.value = value

    def random(self):
        return self.value

    def uniform(self, a, b):
        return (a + b) / 2


POLICY = TalkPolicy(ordinary_chance=0.3, inaccuracy_chance=0.6, own_move_chance=0.15, own_notable_chance=0.5,
                    min_gap_s=20, idle_min_s=30, idle_max_s=60)


def test_events_worth_a_word():
    b = board_after("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6")
    assert event_of(b, b.parse_san("Qxf7#")) == "fin"
    b = board_after("e4", "e5", "Nf3", "Nc6", "d4", "exd4", "Qxd4")
    assert event_of(b, b.parse_san("Nxd4")) == "grosse prise"
    b = board_after("e4", "d5")
    assert event_of(b, b.parse_san("exd5")) == "prise"
    assert event_of(chess.Board(), chess.Move.from_uci("g1f3")) is None


def test_after_the_players_move():
    b = chess.Board()
    quiet = chess.Move.from_uci("g1f3")
    # a blunder or a mistake: always, even just after another remark
    assert speak_after_player_move(POLICY, b, quiet, "gaffe", since_last_s=1, rng=Dice(0.99))
    assert speak_after_player_move(POLICY, b, quiet, "erreur", since_last_s=1, rng=Dice(0.99))
    # an ordinary move: only sometimes, and not too soon after the last remark
    assert speak_after_player_move(POLICY, b, quiet, "bon", since_last_s=60, rng=Dice(0.1))
    assert not speak_after_player_move(POLICY, b, quiet, "bon", since_last_s=60, rng=Dice(0.5))
    assert not speak_after_player_move(POLICY, b, quiet, None, since_last_s=5, rng=Dice(0.0))
    # mate: always
    b = board_after("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6")
    assert speak_after_player_move(POLICY, b, b.parse_san("Qxf7#"), None, since_last_s=0, rng=Dice(0.99))


def test_after_its_own_move():
    b = chess.Board()
    quiet = chess.Move.from_uci("e2e4")
    assert not speak_after_own_move(POLICY, b, quiet, spoke_this_turn=True, since_last_s=99, rng=Dice(0.0))
    assert speak_after_own_move(POLICY, b, quiet, spoke_this_turn=False, since_last_s=99, rng=Dice(0.1))
    assert not speak_after_own_move(POLICY, b, quiet, spoke_this_turn=False, since_last_s=99, rng=Dice(0.2))
    b = board_after("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6")
    assert speak_after_own_move(POLICY, b, b.parse_san("Qxf7#"), spoke_this_turn=True, since_last_s=0, rng=Dice(0.99))


def test_policy_from_config_and_idle_delay():
    p = TalkPolicy.from_config({"idle_min_s": 30, "idle_max_s": 60, "unknown": 1})
    assert p.idle_min_s == 30.0 and 30 <= p.idle_delay(random.Random(1)) <= 60


def make_partner(ollama, mode="alone", review=None):
    llm = make_llm(load_config(None, {("ollama", "host"): ollama.url}), "partner")
    return Partner(llm, "PERSONA", "RULES", mode=mode, review=review)


def test_partner_one_memory_for_everything(ollama):
    ollama.answer("Pas mal !")
    partner = make_partner(ollama)
    before = board_after("e4")
    move = before.parse_san("e5")
    # Chessmate plays White: e5 is the player's move
    assert "".join(partner.player_move(before, move, chess.WHITE)) == "Pas mal !"
    sent = ollama.requests[-1]["messages"]
    assert sent[0]["content"].startswith("PERSONA\n\nRULES\n\nÉtat de la partie en cours : tu joues les Blancs")
    assert "1. toi (Blancs) : pion de e2 en e4" in sent[0]["content"]
    assert sent[-1]["content"].startswith("[Partie] Le joueur vient de jouer : pion de e7 en e5.")
    assert "parle de tout autre chose" in sent[-1]["content"]          # an ordinary move: free to change subject

    ollama.answer("Je sors mon cavalier.")
    after = board_after("e4", "e5")
    "".join(partner.own_move(after, after.parse_san("Nf3"), chess.WHITE))
    assert ollama.requests[-1]["messages"][-1]["content"].startswith("[Partie] Tu viens de jouer : cavalier de g1 en f3.")

    ollama.answer("Tu fais quoi ce week-end ?")
    "".join(partner.start_topic(board_after("e4", "e5", "Nf3"), chess.WHITE, 42))
    assert "[Silence]" in ollama.requests[-1]["messages"][-1]["content"]
    assert "42 secondes" in ollama.requests[-1]["messages"][-1]["content"]

    ollama.answer("Bonne idée, la randonnée !")
    "".join(partner.ask("Je vais faire une randonnée.", board_after("e4", "e5", "Nf3"), chess.WHITE))
    history = [m["content"] for m in ollama.requests[-1]["messages"][1:]]
    # the answer comes after its own question: it knows what it asked
    assert history == ["[Partie] Le joueur a joué : pion de e7 en e5.", "Pas mal !",
                       "[Partie] Tu as joué : cavalier de g1 en f3.", "Je sors mon cavalier.",
                       "[Silence] Tu relances la conversation.", "Tu fais quoi ce week-end ?",
                       "Je vais faire une randonnée."]
    partner.reset()
    assert not partner.conversation.history


def test_partner_stockfish_mode_gets_facts_but_does_not_remember_them(ollama):
    e = next(e for e in truth.load() if e["id"] == "berger-defense-ratee")
    review = MoveReview(**e["truth"])
    partner = make_partner(ollama, mode="stockfish", review=lambda b, m: review)
    quality, facts = partner.analyse(e["board"], e["move"])
    assert quality == "gaffe" and "tu (Blancs) peux faire échec et mat" in facts
    ollama.answer("Oh, tu es sûr ?")
    "".join(partner.player_move(e["board"], e["move"], chess.WHITE, quality, facts))
    prompt = ollama.requests[-1]["messages"][-1]["content"]
    assert "Ton analyse de ce coup" in prompt and "Réagis à ce coup" in prompt     # a blunder: it must react
    assert partner.conversation.history[0]["content"] == "[Partie] Le joueur a joué : cavalier de g8 en f6 (gaffe)."


def test_game_context_at_the_end():
    b = board_after("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6", "Qxf7#")
    assert "La partie est finie (échec et mat) : tu as gagné." in game_context(b, chess.WHITE)
    assert "le joueur a gagné" in game_context(b, chess.BLACK)
