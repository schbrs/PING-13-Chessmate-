import json

import chess
import pytest

from chess_game import french, truth
from chess_game.analysis import Analyzer, quality, side_better, win_percent
from chess_game.commentator import Commentator, GameChat, load_config, make_llm, parse_json, position_context
from chess_game.game import Game, StockfishEngine, find_stockfish
from chess_game.score import score_comment, score_quiz
from chessmate_chat.llm import OllamaChat


def board_after(*sans, fen=chess.STARTING_FEN):
    b = chess.Board(fen)
    for s in sans:
        b.push_san(s)
    return b


# ---------- French descriptions ----------
def test_move_words():
    b = chess.Board()
    assert french.move_words(b, b.parse_san("Nf3")) == "cavalier de g1 en f3"
    b = board_after("e4", "d5")
    assert french.move_words(b, b.parse_san("exd5")) == "pion de e4 prend le pion en d5"
    b = board_after("e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6")
    assert french.move_words(b, b.parse_san("O-O")) == "petit roque"
    b = board_after("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6")
    assert french.move_words(b, b.parse_san("Qxf7#")) == "dame de h5 prend le pion en f7, échec et mat"
    b = chess.Board("8/4P3/8/8/8/8/k7/4K3 w - - 0 1")
    assert french.move_words(b, b.parse_san("e8=Q")) == "pion de e7 en e8, promu en dame"
    b = board_after("e4", "e5", "Nf3", "Nc6", "d4", "exd4", "Qxd4")
    assert french.move_words(b, b.parse_san("Nxd4")) == "cavalier de c6 prend la dame en d4"
    b = board_after("e4", "a6", "e5", "d5")
    assert french.move_words(b, b.parse_san("exd6")) == "pion de e5 prend le pion en passant, en d6"


def test_pieces_moves_and_material():
    b = board_after("e4", "e5", "Nf3")
    text = french.pieces_text(b)
    assert "Blancs : roi e1, dame d1, tours a1 et h1, fous c1 et f1, cavaliers b1 et f3" in text
    assert text.splitlines()[1].startswith("Noirs : roi e8")
    assert french.moves_text(b) == "1. e4 e5 2. Nf3"
    assert french.moves_text(chess.Board()) == ""
    b = board_after("Kd7", fen="4k3/8/8/8/8/8/8/R3K3 b - - 0 1")
    assert french.moves_text(b) == "1... Kd7"
    assert french.material_words(board_after("e4", "d5", "exd5")) == "les Blancs ont un pion de plus"
    assert french.material_words(chess.Board()) == "matériel égal"
    assert french.material_words(board_after("e4", "d5", "exd5"), chess.BLACK) == "le joueur (Blancs) a un pion de plus"
    assert french.material_words(board_after("e4", "d5", "exd5"), chess.WHITE) == "tu (Blancs) as un pion de plus"


def test_every_move_says_who_played_it():
    # Chessmate plays Black: White's moves are the player's, Black's are "toi" (chosen by Stockfish for Chessmate)
    b = board_after("e4", "e5", "Nf3")
    assert french.owned_moves_text(b, chess.BLACK).splitlines() == [
        "1. le joueur (Blancs) : pion de e2 en e4",
        "1... toi (Noirs) : pion de e7 en e5",
        "2. le joueur (Blancs) : cavalier de g1 en f3"]
    assert french.last_moves_text(b, chess.BLACK) == ("Ton dernier coup : pion de e7 en e5.\n"
                                                     "Dernier coup du joueur : cavalier de g1 en f3.")
    assert french.last_moves_text(board_after("e4"), chess.BLACK) == (
        "Ton dernier coup : tu n'as pas encore joué.\nDernier coup du joueur : pion de e2 en e4.")
    pieces = french.owned_pieces_text(b, chess.BLACK).splitlines()
    assert pieces[0].startswith("Tes pièces (Noirs) : roi e8") and pieces[1].startswith("Pièces du joueur (Blancs) : roi e1")
    long_game = board_after(*["Nf3", "Nf6", "Ng1", "Ng8"] * 6)
    lines = french.owned_moves_text(long_game, chess.WHITE, last=4).splitlines()
    assert lines[0] == "(les 20 premiers coups ne sont pas détaillés)" and len(lines) == 5
    assert lines[-1] == "12... le joueur (Noirs) : cavalier de f6 en g8"


# ---------- Stockfish review helpers ----------
def test_quality_and_win_chances():
    assert win_percent(0) == 50 and win_percent(300) > 70 and abs(win_percent(-300) + win_percent(300) - 100) < 1e-9
    assert quality(0, True) == "meilleur" and quality(4.9, False) == "bon"
    assert quality(5, False) == "imprécision" and quality(10, False) == "erreur" and quality(15, False) == "gaffe"
    assert side_better(0) == "egal" and side_better(200) == "blancs" and side_better(-10000) == "noirs"


def test_truth_file_is_complete_and_legal():
    entries = truth.load()
    assert len(entries) == 30
    for e in entries:
        assert e["move"] in e["board"].legal_moves, e["id"]
        t = e["truth"]
        assert t["quality"] in ("meilleur", "bon", "imprécision", "erreur", "gaffe")
        assert t["best_san"] in t["good_moves"] and t["better"] in ("blancs", "noirs", "egal")
    by_id = {e["id"]: e["truth"] for e in entries}
    assert by_id["berger-defense-ratee"]["quality"] == "gaffe"       # allows mate in one
    assert by_id["mat-du-berger"]["quality"] == "meilleur"


def stockfish_or_skip():
    try:
        find_stockfish()
    except FileNotFoundError:
        pytest.skip("Stockfish not installed")


def test_analyzer_with_real_stockfish():
    stockfish_or_skip()
    engine = StockfishEngine(threads=1)
    try:
        review = Analyzer(engine.engine, depth=10).review(*truth.build(
            {"moves": ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"]}))
        assert review.quality == "gaffe" and review.reply_san == "Qxf7#" and review.better == "blancs"
    finally:
        engine.close()


def test_game_play_returns_position_before():
    g = Game()
    before = g.play(chess.Move.from_uci("e2e4"))
    assert before.fen() == chess.STARTING_FEN and g.history == ["e4"] and not g.human_turn
    with pytest.raises(ValueError):
        g.play(chess.Move.from_uci("e2e4"))


# ---------- scoring ----------
TRUTH = {"quality": "gaffe", "better": "blancs", "best_san": "g6", "best_uci": "g7g6", "good_moves": ["g6", "Qe7"]}


def test_score_quiz():
    b, _ = truth.build({"moves": ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"]})
    s = score_quiz(TRUTH, {"avantage": "Blancs", "qualite": "gaffe", "meilleur_coup": "g6"}, b)
    assert s["advantage_ok"] and s["quality_ok"] and s["blunder_found"] and s["move_legal"] and s["move_ok"]
    s = score_quiz(TRUTH, {"avantage": "égal", "qualite": "bon", "meilleur_coup": "Nf3"}, b)
    assert not s["advantage_ok"] and s["blunder_found"] is False and s["false_alarm"] is None
    assert not s["move_legal"]                       # no black knight can go to f3: illegal suggestion
    assert score_quiz(TRUTH, None, b)["json_ok"] is False


def test_score_comment():
    b, move = truth.build({"moves": ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"]})
    s = score_comment("Aïe, ton cavalier en f6 laisse le mat avec Qxf7 !", b, move, TRUTH)
    assert s["warned"] and s["notation"] == ["Qxf7"] and s["wrong_pieces"] == []
    s = score_comment("Joli coup, ta tour en d4 est bien placée.", b, move, TRUTH)
    assert s["warned"] is False and s["wrong_pieces"] == ["tour en d4"]
    good = dict(TRUTH, quality="bon")
    assert score_comment("C'est une erreur.", b, move, good)["false_alarm"] is True
    assert score_comment("Un. Deux. Trois.", b, move, good)["too_long"] is True


# ---------- LLM roles (fake Ollama) ----------
def cfg_for(ollama):
    return load_config(None, {("ollama", "host"): ollama.url})


def test_position_context_gives_moves_fen_and_words():
    b, move = truth.build({"moves": ["e4", "e5", "Nf3"]})
    text = position_context(b, move, chess.WHITE)
    assert "Tu es Chessmate et tu joues les Blancs ; le joueur joue les Noirs." in text
    assert "1. toi (Blancs) : pion de e2 en e4\n1... le joueur (Noirs) : pion de e7 en e5" in text
    assert "Tes pièces (Blancs)" in text and "Qui est qui" in text
    assert b.fen() in text and "Nf3 (cavalier de g1 en f3)" in text


def test_commentator_comment_and_quiz(ollama):
    def replies(payload):
        if payload.get("format") == "json":
            return ['{"avantage": "blancs", ', '"qualite": "gaffe", "meilleur_coup": "g6"}']
        return ["Aïe, ", "ça laisse le mat !"]
    ollama.replies = replies
    c = Commentator(make_llm(cfg_for(ollama), "commentator"), "SYS")
    b, move = truth.build({"moves": ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"]})
    assert "".join(c.comment(b, move, chess.WHITE)) == "Aïe, ça laisse le mat !"
    sent = ollama.requests[-1]
    assert sent["messages"][0]["content"] == "SYS" and "cavalier de g8 en f6" in sent["messages"][1]["content"]
    quiz, _ = c.quiz(b, move, chess.WHITE)
    assert quiz == {"avantage": "blancs", "qualite": "gaffe", "meilleur_coup": "g6"}
    assert ollama.requests[-1]["format"] == "json" and ollama.requests[-1]["options"]["temperature"] == 0
    with pytest.raises(ValueError):
        Commentator(None, "SYS", mode="unknown")


def test_parse_json_tolerates_text_around():
    assert parse_json('Voici : {"a": 1} merci') == {"a": 1}
    assert parse_json("pas de json") is None and parse_json("[1, 2]") is None


def test_game_chat_knows_the_game(ollama):
    ollama.answer("Tu ", "mènes.")
    chat = GameChat(make_llm(cfg_for(ollama), "conversation"), system_prompt="PERSONA")
    b = board_after("e4", "e5")
    assert "".join(chat.ask("Qui gagne ?", b, chess.BLACK, "Joli !")) == "Tu mènes."
    system = ollama.requests[-1]["messages"][0]["content"]
    assert system.startswith("PERSONA") and "Ton dernier commentaire : Joli !" in system
    # Chessmate plays Black: e5 is its own move, e4 the player's
    assert "1. le joueur (Blancs) : pion de e2 en e4\n1... toi (Noirs) : pion de e7 en e5" in system
    assert "Ton dernier coup : pion de e7 en e5." in system and "Dernier coup du joueur : pion de e2 en e4." in system
    assert "C'est au joueur de jouer." in system and "« mon coup »" in system
    assert chat.conversation.history[-1]["content"] == "Tu mènes."


def test_ollama_loaded_models_and_options(ollama):
    ollama.loaded = [{"name": "m", "size": 10, "size_vram": 5}]
    llm = OllamaChat(host=ollama.url, model="m", options={"temperature": 0.3, "num_predict": 9})
    assert llm.loaded_models() == [{"name": "m", "size": 10, "size_vram": 5}]
    ollama.answer("{}")
    list(llm.stream([], fmt="json", options={"temperature": 0}))
    assert ollama.requests[-1]["options"] == {"temperature": 0, "num_predict": 9}


def test_bench_end_to_end(ollama, tmp_path):
    from chess_game import bench

    def replies(payload):
        if payload.get("format") == "json":
            return [json.dumps({"avantage": "blancs", "qualite": "gaffe", "meilleur_coup": "Nf3"})]
        return ["Attention, ce coup est risqué."]
    ollama.replies = replies
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'[ollama]\nhost = "{ollama.url}"\n[commentator]\nmodel = "mistral-small3.2:24b"\n', encoding="utf-8")
    assert bench.main(["--config", str(cfg), "--limit", "3", "--out", str(tmp_path)]) == 0
    report = next(tmp_path.glob("*-chess-bench.md")).read_text(encoding="utf-8")
    assert "| `mistral-small3.2:24b` | alone |" in report and "italienne-fou-c4" in report
    raw = json.loads(next(tmp_path.glob("*-chess-bench.json")).read_text(encoding="utf-8"))
    assert raw[0]["n"] == 3 and raw[0]["rows"][0]["comment"] == "Attention, ce coup est risqué."
