"""Approach 2: the LLM gets Stockfish's review of the move as French facts."""
import json

import chess
import pytest

from chess_game import truth
from chess_game.analysis import Analyzer, MoveReview
from chess_game.commentator import Commentator, load_config, make_llm
from chess_game.facts import eval_words, facts_text
from chess_game.game import StockfishEngine, find_stockfish


def stored(entry_id):
    e = next(e for e in truth.load() if e["id"] == entry_id)
    return e["board"], e["move"], MoveReview(**e["truth"])


def test_eval_words():
    assert eval_words(20) == "la partie est équilibrée"
    assert eval_words(80) == "les Blancs sont légèrement mieux (environ 0,8 pion d'avance)"
    assert eval_words(-250) == "les Noirs sont nettement mieux (environ 2,5 pions d'avance)"
    assert eval_words(10000, 2) == "les Blancs peuvent faire échec et mat en 2 coups"
    assert eval_words(-10000, -1) == "les Noirs peuvent faire échec et mat en 1 coup"
    assert eval_words(10000, 0) == "la partie est finie par échec et mat"
    # with Chessmate's colour: "tu" = Chessmate, "le joueur" = the human
    assert eval_words(80, None, chess.WHITE) == "tu (Blancs) es légèrement mieux (environ 0,8 pion d'avance)"
    assert eval_words(80, None, chess.BLACK) == "le joueur (Blancs) est légèrement mieux (environ 0,8 pion d'avance)"
    assert eval_words(-10000, -1, chess.BLACK) == "tu (Noirs) peux faire échec et mat en 1 coup"
    assert eval_words(10000, None, chess.BLACK) == "le joueur (Blancs) a gagné"


def test_facts_for_a_blunder():
    board, move, review = stored("berger-defense-ratee")
    text = facts_text(review, board, move)
    assert "une gaffe" in text
    # the player (Black) blundered: Chessmate (White) is the one who can mate
    assert "Qualité du coup du joueur : une gaffe" in text
    assert "Après son coup : tu (Blancs) peux faire échec et mat en 1 coup." in text
    assert "Le meilleur coup du joueur aurait été : pion de g7 en g6." in text
    assert "Ta meilleure réponse possible maintenant" in text and "dame de h5 prend le pion en f7, échec et mat" in text
    assert "adversaire" not in text and "les Blancs" not in text


def test_facts_for_a_good_move_and_a_stalemate():
    board, move, review = stored("italienne-fou-c4")
    text = facts_text(review, board, move)
    assert "le meilleur coup de la position" in text and "aurait été" not in text
    board, move, review = stored("finale-pat")
    text = facts_text(review, board, move)
    assert "la partie est nulle par pat" in text and "dame de f7 en h7, échec et mat" in text


def test_stockfish_mode_gives_facts_and_analyses_once(ollama):
    def replies(payload):
        return ['{"avantage": "blancs", "qualite": "gaffe", "meilleur_coup": "g6"}'] if payload.get("format") else ["Aïe !"]
    ollama.replies = replies
    board, move, review = stored("berger-defense-ratee")
    calls = []

    def fake_review(b, m):
        calls.append(m)
        return review
    llm = make_llm(load_config(None, {("ollama", "host"): ollama.url}), "commentator")
    c = Commentator(llm, "SYS", mode="stockfish", review=fake_review)
    assert "".join(c.comment(board, move, chess.WHITE)) == "Aïe !"
    prompt = ollama.requests[-1]["messages"][1]["content"]
    assert "Ton analyse de ce coup" in prompt and "une gaffe" in prompt and "cavalier de g8 en f6" in prompt
    assert "moteur Stockfish" not in prompt
    c.quiz(board, move, chess.WHITE)
    assert "une gaffe" in ollama.requests[-1]["messages"][1]["content"] and len(calls) == 1
    alone = Commentator(llm, "SYS", mode="alone")
    assert "Ton analyse" not in alone.context(board, move, chess.WHITE)
    with pytest.raises(ValueError):
        Commentator(llm, "SYS", mode="stockfish")          # no analysis given


def test_live_analysis_with_real_stockfish():
    try:
        find_stockfish()
    except FileNotFoundError:
        pytest.skip("Stockfish not installed")
    engine = StockfishEngine(threads=1)
    try:
        board, move = truth.build({"moves": ["e4", "e5", "Nf3", "Nc6", "d4", "exd4", "Qxd4"]})
        text = facts_text(Analyzer(engine.engine, depth=10).review(board, move), board, move)
        assert "une gaffe" in text and "cavalier de c6 prend la dame en d4" in text
    finally:
        engine.close()


def test_bench_compares_both_modes(ollama, tmp_path):
    from chess_game import bench

    def replies(payload):
        if payload.get("format") == "json":
            return [json.dumps({"avantage": "blancs", "qualite": "bon", "meilleur_coup": "Bc4"})]
        return ["Bon développement !"]
    ollama.replies = replies
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'[ollama]\nhost = "{ollama.url}"\n', encoding="utf-8")
    assert bench.main(["--config", str(cfg), "--limit", "2", "--out", str(tmp_path)]) == 0
    raw = json.loads(next(tmp_path.glob("*-chess-bench.json")).read_text(encoding="utf-8"))
    assert [r["mode"] for r in raw] == ["alone", "stockfish"]
    stockfish_prompt = next(r for r in ollama.requests if "Ton analyse de ce coup" in str(r.get("messages")))
    assert stockfish_prompt
