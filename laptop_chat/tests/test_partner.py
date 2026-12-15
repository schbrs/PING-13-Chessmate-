"""Chessmate as a partner: when it talks, its analysis styles and tones, the clocks, and what the LLM receives."""
import random

import chess
import pytest

from chess_game import truth
from chess_game.analysis import MoveReview
from chess_game.clock import ChessClock, clock_text, clock_words
from chess_game.commentator import load_config, make_llm
from chess_game.facts import deep_facts_text
from chess_game.partner import (STYLES, TONES, Partner, TalkPolicy, event_of, game_context,
                                speak_after_player_move, time_out_words)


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


POLICY = TalkPolicy(ordinary_chance=0.3, inaccuracy_chance=0.6, min_gap_s=20, idle_min_s=30, idle_max_s=60)
PARTNER, COACH, ANALYST = STYLES["Partenaire"], STYLES["Coach"], STYLES["Analyste"]


def stored(entry_id):
    e = next(e for e in truth.load() if e["id"] == entry_id)
    return e["board"], e["move"], MoveReview(**e["truth"])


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
    assert speak_after_player_move(POLICY, PARTNER, b, quiet, "gaffe", since_last_s=1, rng=Dice(0.99))
    assert speak_after_player_move(POLICY, PARTNER, b, quiet, "erreur", since_last_s=1, rng=Dice(0.99))
    # an ordinary move: only sometimes, and not too soon after the last remark
    assert speak_after_player_move(POLICY, PARTNER, b, quiet, "bon", since_last_s=60, rng=Dice(0.1))
    assert not speak_after_player_move(POLICY, PARTNER, b, quiet, "bon", since_last_s=60, rng=Dice(0.5))
    assert not speak_after_player_move(POLICY, PARTNER, b, quiet, None, since_last_s=5, rng=Dice(0.0))
    # mate: always
    b = board_after("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6")
    assert speak_after_player_move(POLICY, PARTNER, b, b.parse_san("Qxf7#"), None, since_last_s=0, rng=Dice(0.99))


def test_analysis_styles_talk_more():
    b, quiet = chess.Board(), chess.Move.from_uci("g1f3")
    # the coach talks more often than the partner...
    assert speak_after_player_move(POLICY, COACH, b, quiet, "bon", since_last_s=60, rng=Dice(0.5))
    assert not speak_after_player_move(POLICY, PARTNER, b, quiet, "bon", since_last_s=60, rng=Dice(0.5))
    # ...and the analyst after every move, even right after another remark
    assert speak_after_player_move(POLICY, ANALYST, b, quiet, "bon", since_last_s=0, rng=Dice(0.99))
    assert ANALYST.deep and not PARTNER.deep and ANALYST.num_predict > COACH.num_predict > PARTNER.num_predict


def test_policy_from_config_and_idle_delay():
    p = TalkPolicy.from_config({"idle_min_s": 30, "idle_max_s": 60, "idle_chance": 0.5, "unknown": 1})
    assert p.idle_min_s == 30.0 and p.idle_chance == 0.5 and 30 <= p.idle_delay(random.Random(1)) <= 60


def test_clock():
    c = ChessClock(5, increment_s=2)
    assert c.running is None and c.left(chess.WHITE, 100) == 300       # nothing runs before the first move
    c.moved(chess.WHITE, 100)                                           # White's first move is free (+2 s)
    assert c.running == chess.BLACK and c.left(chess.WHITE, 100) == 302
    assert c.left(chess.BLACK, 130) == 270                              # Black thinks 30 s
    c.moved(chess.BLACK, 130)
    assert c.left(chess.BLACK, 130) == 272 and c.running == chess.WHITE
    assert c.flagged(130 + 301) is None and c.flagged(130 + 302) == chess.WHITE
    c.stop(200)
    assert c.running is None and c.left(chess.WHITE, 999) == 232
    assert ChessClock.from_control("Sans pendule") is None and ChessClock.from_control("3 min + 2 s").increment_s == 2
    assert clock_text(272) == "4:32" and clock_text(9.44) == "0:09.4"
    assert clock_words(272) == "4 min 32 s" and clock_words(42) == "42 secondes"


def test_deep_facts():
    board, move, review = stored("italienne-fou-c4")          # a good move, but not the most precise
    text = deep_facts_text(review, board, move)
    assert "Le coup le plus précis aurait été : fou de f1 en b5." in text
    assert "Autres bons coups qu'il avait" in text
    assert "Suite probable (si chacun joue au mieux) : tu joues cavalier de g8 en f6, puis le joueur joue" in text
    board, move, review = stored("berger-defense-ratee")       # a blunder: no "autres"
    text = deep_facts_text(review, board, move)
    assert "Les bons coups étaient : pion de g7 en g6" in text
    assert "tu joues dame de h5 prend le pion en f7, échec et mat" in text


def make_partner(ollama, mode="alone", review=None):
    llm = make_llm(load_config(None, {("ollama", "host"): ollama.url}), "partner")
    return Partner(llm, "PERSONA", "RULES", mode=mode, review=review)


def test_partner_one_memory_and_no_own_move_remarks(ollama):
    ollama.answer("Pas mal !")
    partner = make_partner(ollama)
    before = board_after("e4")
    move = before.parse_san("e5")
    # Chessmate plays White: e5 is the player's move
    assert "".join(partner.player_move(before, move, chess.WHITE)) == "Pas mal !"
    sent = ollama.requests[-1]
    system = sent["messages"][0]["content"]
    assert system.startswith("PERSONA\n\nRULES\n\nTon à adopter (niveau Débutant) : Le joueur débute.")
    assert "1. toi (Blancs) : pion de e2 en e4" in system and "Pendule" not in system
    assert sent["messages"][-1]["content"].startswith("[Partie] Le joueur vient de jouer : pion de e7 en e5.")
    assert PARTNER.may in sent["messages"][-1]["content"] and sent["options"]["num_predict"] == PARTNER.num_predict
    assert not hasattr(partner, "own_move")                    # it no longer comments its own moves

    ollama.answer("Tu fais quoi ce week-end ?")
    "".join(partner.start_topic(board_after("e4", "e5", "Nf3", "Nc6"), chess.WHITE, 42))
    assert "[Silence] Le joueur réfléchit à son coup" in ollama.requests[-1]["messages"][-1]["content"]

    ollama.answer("Bonne idée, la randonnée !")
    "".join(partner.ask("Je vais faire une randonnée.", board_after("e4", "e5", "Nf3", "Nc6"), chess.WHITE))
    history = [m["content"] for m in ollama.requests[-1]["messages"][1:]]
    assert history == ["[Partie] Le joueur a joué : pion de e7 en e5.", "Pas mal !",
                       "[Silence] Tu poses une petite question.", "Tu fais quoi ce week-end ?",
                       "Je vais faire une randonnée."]
    partner.reset()
    assert not partner.conversation.history


def test_partner_tone_style_and_clock_change_live(ollama):
    ollama.answer("ok")
    partner = make_partner(ollama)
    partner.level, partner.style = "Expert", "Coach"
    partner.clock = lambda: "Pendule : il te reste 4 min 12 s, il reste 3 min 05 s au joueur."
    before = board_after("e4")
    "".join(partner.player_move(before, before.parse_san("e5"), chess.WHITE))
    sent = ollama.requests[-1]
    assert f"Ton à adopter (niveau Expert) : {TONES['Expert']}" in sent["messages"][0]["content"]
    assert "Pendule : il te reste 4 min 12 s" in sent["messages"][0]["content"]
    assert COACH.may in sent["messages"][-1]["content"] and sent["options"]["num_predict"] == COACH.num_predict
    partner.level, partner.style = "inconnu", "inconnu"         # unknown values fall back to the defaults
    "".join(partner.player_move(before, before.parse_san("e5"), chess.WHITE))
    assert "niveau inconnu) : Le joueur débute." in ollama.requests[-1]["messages"][0]["content"]


def test_partner_analyst_gets_deep_facts_but_does_not_remember_them(ollama):
    board, move, review = stored("berger-defense-ratee")
    partner = make_partner(ollama, mode="stockfish", review=lambda b, m: review)
    quality, facts = partner.analyse(board, move)
    assert quality == "gaffe" and "tu (Blancs) peux faire échec et mat" in facts and "Les bons coups" not in facts
    partner.style = "Analyste"
    quality, facts = partner.analyse(board, move)
    assert "Les bons coups étaient" in facts and "Suite probable" in facts
    ollama.answer("Oh, tu es sûr ?")
    "".join(partner.player_move(board, move, chess.WHITE, quality, facts))
    prompt = ollama.requests[-1]["messages"][-1]["content"]
    assert "Ton analyse de ce coup" in prompt and ANALYST.must in prompt
    assert partner.conversation.history[0]["content"] == "[Partie] Le joueur a joué : cavalier de g8 en f6 (gaffe)."


def test_end_of_game_by_mate_or_time(ollama):
    b = board_after("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6", "Qxf7#")
    assert "La partie est finie (échec et mat) : tu as gagné." in game_context(b, chess.WHITE)
    assert "le joueur a gagné" in game_context(b, chess.BLACK)
    ollama.answer("Bien joué !")
    partner = make_partner(ollama)
    before = board_after("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6")
    "".join(partner.own_move_ends_game(before, before.parse_san("Qxf7#"), chess.WHITE))
    assert "tu as gagné" in ollama.requests[-1]["messages"][-1]["content"]
    "".join(partner.time_out(board_after("e4"), chess.WHITE, chess.BLACK))
    sent = ollama.requests[-1]["messages"]
    assert time_out_words(chess.WHITE, chess.BLACK) in sent[0]["content"]          # in the game state too
    assert "le temps du joueur est écoulé, tu as gagné au temps" in sent[-1]["content"]


@pytest.mark.parametrize("level", ["Débutant", "Intermédiaire", "Avancé", "Expert"])
def test_every_level_has_a_tone(level):
    from chess_game.game import LEVELS
    assert level in LEVELS and TONES[level]
