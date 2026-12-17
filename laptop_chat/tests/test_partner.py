"""Chessmate as a partner: when it talks, analysis on demand, tones, the clocks, and what the LLM receives."""
import dataclasses
import random

import chess
import pytest

from chess_game import truth
from chess_game.analysis import MoveReview
from chess_game.clock import ChessClock, clock_text, clock_words
from chess_game.commentator import load_config, make_llm
from chess_game.facts import deep_facts_text, now_facts_text
from chess_game.partner import (ANALYST, OWN_MOVE, PLAYER_MOVE, TONES, Partner, TalkPolicy, event_of, game_context,
                                speak_after_own_move, speak_after_player_move, time_out_words, wants_analysis)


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


POLICY = TalkPolicy(move_chance=0.12, notable_chance=0.5, own_move_chance=0.1, min_gap_s=40,
                    idle_min_s=30, idle_max_s=60)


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


def test_it_talks_about_moves_only_sometimes():
    b = chess.Board()
    quiet = chess.Move.from_uci("g1f3")
    # an ordinary move of the player: rarely
    assert speak_after_player_move(POLICY, b, quiet, "bon", since_last_s=60, rng=Dice(0.1))
    assert not speak_after_player_move(POLICY, b, quiet, "bon", since_last_s=60, rng=Dice(0.2))
    # a blunder: more often, but not always
    assert speak_after_player_move(POLICY, b, quiet, "gaffe", since_last_s=60, rng=Dice(0.4))
    assert not speak_after_player_move(POLICY, b, quiet, "gaffe", since_last_s=60, rng=Dice(0.6))
    # never soon after the last remark
    assert not speak_after_player_move(POLICY, b, quiet, "gaffe", since_last_s=10, rng=Dice(0.0))
    # its own move: rarely, and not soon after the last remark
    assert speak_after_own_move(POLICY, b, quiet, since_last_s=60, rng=Dice(0.05))
    assert not speak_after_own_move(POLICY, b, quiet, since_last_s=60, rng=Dice(0.2))
    assert not speak_after_own_move(POLICY, b, quiet, since_last_s=10, rng=Dice(0.0))
    # the end of the game: always, whoever played
    b = board_after("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6")
    mate = b.parse_san("Qxf7#")
    assert speak_after_player_move(POLICY, b, mate, None, since_last_s=0, rng=Dice(0.99))
    assert speak_after_own_move(POLICY, b, mate, since_last_s=0, rng=Dice(0.99))


def test_wants_analysis():
    for q in ("Tu peux analyser la position ?", "Pourquoi c'était mauvais ?", "Je joue quoi là ?",
              "Quel est le meilleur coup ?", "Qui est mieux ?", "C’était une erreur ?"):
        assert wants_analysis(q), q
    for q in ("Ça va ?", "J'aime la pizza", "Tu fais quoi ce week-end ?"):
        assert not wants_analysis(q), q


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


def test_now_facts():
    board, move, review = stored("berger-defense-ratee")       # seen from the other side: the move is Chessmate's
    text = now_facts_text(review, board, move)
    assert text.startswith("Position maintenant : le joueur (Blancs) peut faire échec et mat en 1 coup.")
    assert "Le meilleur coup du joueur maintenant : dame de h5 prend le pion en f7, échec et mat." in text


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
    assert PLAYER_MOVE[False] in sent["messages"][-1]["content"]

    ollama.answer("Je tente quelque chose.")
    "".join(partner.own_move(board_after("e4", "e5"), chess.Move.from_uci("g1f3"), chess.WHITE))
    assert ollama.requests[-1]["messages"][-1]["content"] == f"[Partie] Tu viens de jouer : cavalier de g1 en f3.\n{OWN_MOVE}"

    ollama.answer("Tu fais quoi ce week-end ?")
    "".join(partner.start_topic(board_after("e4", "e5", "Nf3", "Nc6"), chess.WHITE, 42))
    assert "[Silence] Le joueur réfléchit à son coup" in ollama.requests[-1]["messages"][-1]["content"]

    ollama.answer("Bonne idée, la randonnée !")
    "".join(partner.ask("Je vais faire une randonnée.", board_after("e4", "e5", "Nf3", "Nc6"), chess.WHITE))
    sent = ollama.requests[-1]
    assert sent["options"]["num_predict"] == 150 and ANALYST not in sent["messages"][-1]["content"]
    history = [m["content"] for m in sent["messages"][1:]]
    assert history == ["[Partie] Le joueur a joué : pion de e7 en e5.", "Pas mal !",
                       "[Partie] Tu as joué : cavalier de g1 en f3.", "Je tente quelque chose.",
                       "[Silence] Tu poses une petite question.", "Tu fais quoi ce week-end ?",
                       "Je vais faire une randonnée."]
    partner.reset()
    assert not partner.conversation.history


def test_partner_tone_and_clock_change_live(ollama):
    ollama.answer("ok")
    partner = make_partner(ollama)
    partner.level = "Expert"
    partner.clock = lambda: "Pendule : il te reste 4 min 12 s, il reste 3 min 05 s au joueur."
    before = board_after("e4")
    "".join(partner.player_move(before, before.parse_san("e5"), chess.WHITE))
    sent = ollama.requests[-1]
    assert f"Ton à adopter (niveau Expert) : {TONES['Expert']}" in sent["messages"][0]["content"]
    assert "Pendule : il te reste 4 min 12 s" in sent["messages"][0]["content"]
    partner.level = "inconnu"                                   # an unknown level falls back to the default tone
    "".join(partner.player_move(before, before.parse_san("e5"), chess.WHITE))
    assert "niveau inconnu) : Le joueur débute." in ollama.requests[-1]["messages"][0]["content"]


def test_analysis_on_demand_with_stockfish_facts_not_remembered(ollama):
    board, move, review = stored("berger-defense-ratee")       # the player (Black) blundered with Nf6
    reviews = []

    def fake_review(b, m):
        reviews.append(m.uci())
        return review if m == move else dataclasses.replace(review, pv_after=[], reply_san="")

    partner = make_partner(ollama, mode="stockfish", review=fake_review)
    quality, facts = partner.analyse(board, move)              # after a move: short facts only
    assert quality == "gaffe" and "Les bons coups" not in facts and "Suite probable" not in facts
    after = board.copy()
    after.push(move)
    ollama.answer("Ton cavalier en f6 laisse f7 sans défense...")
    "".join(partner.ask("Pourquoi mon coup était mauvais ?", after, chess.WHITE))
    sent = ollama.requests[-1]
    prompt = sent["messages"][-1]["content"]
    assert prompt.startswith("Pourquoi mon coup était mauvais ?\n\n[Partie] " + ANALYST)
    assert "Le dernier coup du joueur :" in prompt and "Les bons coups étaient" in prompt and "Suite probable" in prompt
    assert sent["options"]["num_predict"] == 300 and len(reviews) == 2
    assert partner.conversation.history[-2]["content"] == "Pourquoi mon coup était mauvais ?"   # not the facts
    # Chessmate has answered: the player's last move, and the position now from Chessmate's move
    reviews.clear()
    answered = after.copy()
    answered.push(answered.parse_san("d3"))
    "".join(partner.ask("Je joue quoi maintenant ?", answered, chess.WHITE))
    prompt = ollama.requests[-1]["messages"][-1]["content"]
    assert "Le dernier coup du joueur (avant ta réponse) :" in prompt and "Ta meilleure réponse" not in prompt
    assert "Position maintenant" in prompt and len(reviews) == 2


def test_analysis_on_demand_without_stockfish(ollama):
    ollama.answer("ok")
    partner = make_partner(ollama)
    "".join(partner.ask("Tu peux analyser la position ?", board_after("e4", "e5"), chess.WHITE))
    sent = ollama.requests[-1]
    assert ANALYST in sent["messages"][-1]["content"] and "Ton analyse" not in sent["messages"][-1]["content"]
    assert sent["options"]["num_predict"] == 300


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


def test_advice_only_from_legal_moves(ollama):
    from chess_game.french import legal_moves_text
    from chess_game.partner import LEGAL_INTRO
    # the bishop on f1 blocks the short castle, the knight on f3 blocks the f-pawn
    b = board_after("e4", "e5", "Nf3", "Nc6")
    text = legal_moves_text(b)
    assert "roque" not in text.split(".")[0] and text.endswith("Le roque n'est pas possible maintenant.")
    assert "pion de f2" not in text and "cavalier de f3 prend le pion en e5" in text
    b = board_after("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5")
    assert "petit roque" in legal_moves_text(b) and "pas possible" not in legal_moves_text(b)

    ollama.answer("ok")
    partner = make_partner(ollama)
    # the player (Black) to move: Chessmate gets the player's legal moves
    "".join(partner.ask("Je peux roquer ?", board_after("e4", "e5", "Nf3"), chess.WHITE))
    prompt = ollama.requests[-1]["messages"][-1]["content"]
    assert LEGAL_INTRO in prompt and "cavalier de g8 en f6" in prompt
    # Chessmate to move: no list for the player
    "".join(partner.ask("Tu peux analyser la position ?", board_after("e4", "e5"), chess.WHITE))
    assert LEGAL_INTRO not in ollama.requests[-1]["messages"][-1]["content"]


def test_legality_finds_impossible_suggestions():
    from chess_game.legality import illegal_mentions, why_illegal, without_sentences
    b = board_after("e4", "e5", "Nf3", "Nc6")             # White (the player) to move; bishop f1, knight f3
    text = ("Tu peux faire le petit roque pour mettre ton roi à l'abri. Pousse aussi ton pion en f4. "
            "Ton fou en f1 est encore chez lui. Le cavalier de b1 en c3 est solide. "
            "Tu ne peux pas roquer tout de suite. Ton cavalier prend le pion en e5 !")
    bad = illegal_mentions(text, b, chess.WHITE)
    assert [m.text for _, m in bad] == ["pion en f4", "petit roque"] or \
           sorted(m.text for _, m in bad) == ["petit roque", "pion en f4"]
    reasons = [why_illegal(b, chess.WHITE, m) for _, m in bad]
    assert any("pièces entre le roi et la tour (fou en f1)" in r for r in reasons)
    assert any("aucun pion ne peut faire ce coup" in r and "pion de d2 en d4" in r for r in reasons)
    assert without_sentences(text, [s for s, _ in bad]).startswith("Ton fou en f1 est encore chez lui.")
    # legal suggestions, for either side, pass
    assert not illegal_mentions("Joue ton cavalier de b1 en c3, ou ton fou en c4.", b, chess.WHITE)
    assert not illegal_mentions("Moi, je pourrais jouer mon fou en c5.", b, chess.WHITE)
    # a later step of a plan is not checked against the current position
    assert not illegal_mentions("Sors ton fou en c4 pour pouvoir faire le petit roque.", b, chess.WHITE)


def test_analysis_answer_is_checked_and_rewritten(ollama):
    answers = ["Fais le petit roque, c'est le plus sûr.", "Développe ton fou en c4, puis roque ensuite."]
    ollama.replies = lambda payload: [answers.pop(0) if len(answers) > 1 else answers[0]]
    partner = make_partner(ollama)
    lines = []
    partner.debug = lines.append
    board = board_after("e4", "e5", "Nf3", "Nc6")           # Chessmate plays Black: White (the player) to move
    out = "".join(partner.ask("Je joue quoi ?", board, chess.BLACK))
    assert out == "Développe ton fou en c4, puis roque ensuite."
    retry = ollama.requests[-1]["messages"]
    assert retry[-2] == {"role": "assistant", "content": "Fais le petit roque, c'est le plus sûr."}
    assert "petit roque impossible : il y a encore des pièces entre le roi et la tour (fou en f1)" in retry[-1]["content"]
    assert lines and "petit roque" in lines[0]
    assert partner.conversation.history[-1]["content"] == out      # only the checked answer is remembered

    # still wrong after the retry: the bad sentences go, and if nothing is left, a safe sentence
    ollama.replies = lambda payload: ["Fais le petit roque."]
    out = "".join(partner.ask("Je joue quoi ?", board, chess.BLACK))
    assert out == "Je préfère ne pas te dire de bêtise : regarde bien quelles pièces peuvent vraiment bouger."
