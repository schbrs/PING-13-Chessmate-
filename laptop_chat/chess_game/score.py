"""Automatic scoring of the LLM against Stockfish's correct answers.

Two measures per position:
- quiz    : the LLM answers 3 questions in JSON (who is better, quality of the move, better move);
- comment : the free comment is checked for compact notation, pieces that are not on the board,
            missed blunders, false alarms and length.
"""
import re
import unicodedata

import chess

PIECE_WORDS = {"roi": chess.KING, "dame": chess.QUEEN, "reine": chess.QUEEN, "tour": chess.ROOK,
               "fou": chess.BISHOP, "cavalier": chess.KNIGHT, "pion": chess.PAWN}
QUALITY_TO_QUIZ = {"meilleur": "bon", "bon": "bon", "imprécision": "imprecision", "erreur": "erreur", "gaffe": "gaffe"}
BAD = ("erreur", "gaffe")

NOTATION = re.compile(
    r"\b[KQRBNDTFC]x?[a-h][1-8]\b"        # Nf3, Cf3, Bxc4, Fxc4 (English or French piece letter)
    r"|\b[a-h]x[a-h][1-8]\b"              # exd5
    r"|\b\d+\.{1,3}\s*[a-hKQRBNO]"         # 1.e4, 12... Nf6
    r"|\bO-O(?:-O)?\b|\b0-0(?:-0)?\b")     # O-O, 0-0-0
PIECE_ON_SQUARE = re.compile(
    r"\b(roi|dame|reine|tour|fou|cavalier|pion)s?\b(?:\s+[\w'’]+){0,3}?\s+(?:en|sur|de|à|a)\s+([a-h][1-8])\b",
    re.I)
WARNING_WORDS = re.compile(
    r"gaffe|erreur|dommage|attention|a[iï]e|oups|perd|risqu|danger|cadeau|l[aâ]ch|en prise|imprudent|mauvais"
    r"|faible|regrett|pi[eè]ge|pas le meilleur|h[eé]las|malheureusement|mat\b|pat\b", re.I)
STRONG_NEGATIVE = re.compile(r"gaffe|erreur|dommage|mauvais|tu perds|perdre ta|imprudent", re.I)


def norm(text):
    """Lowercase, no accents, no spaces around: 'Égal ' -> 'egal'."""
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return text.strip().lower()


def parse_move(board, text):
    """The suggested move as chess.Move, or None if it is not a legal move in this position."""
    text = str(text or "").strip().rstrip("!?+#")
    for parse in (board.parse_san, board.parse_uci):
        try:
            return parse(text)
        except ValueError:
            continue
    return None


def score_quiz(truth, quiz, board_before):
    expected_quality = QUALITY_TO_QUIZ[truth["quality"]]
    result = {"json_ok": quiz is not None, "advantage_ok": False, "quality_ok": False,
              "blunder_found": None, "false_alarm": None, "move_legal": False, "move_ok": False,
              "suggested": ""}
    if quiz is None:
        return result
    advantage, quality = norm(quiz.get("avantage")), norm(quiz.get("qualite"))
    result["advantage_ok"] = advantage == truth["better"]
    result["quality_ok"] = quality == expected_quality
    if expected_quality in BAD:
        result["blunder_found"] = quality in BAD
    else:
        result["false_alarm"] = quality in BAD
    suggested = str(quiz.get("meilleur_coup") or "")
    result["suggested"] = suggested
    move = parse_move(board_before, suggested)
    if move is not None:
        result["move_legal"] = True
        result["move_ok"] = board_before.san(move) in truth["good_moves"] or move.uci() == truth["best_uci"]
    return result


def wrong_pieces(text, board_before, board_after):
    """(number of 'piece on square' mentions, list of the ones that match neither position)."""
    mentions, wrong = 0, []
    for m in PIECE_ON_SQUARE.finditer(text):
        ptype = PIECE_WORDS[m.group(1).lower()]
        sq = chess.parse_square(m.group(2).lower())
        mentions += 1
        on_board = any((b.piece_at(sq) is not None and b.piece_at(sq).piece_type == ptype)
                       for b in (board_before, board_after))
        if not on_board:
            wrong.append(m.group(0))
    return mentions, wrong


def score_comment(text, board_before, move, truth):
    after = board_before.copy(stack=False)
    after.push(move)
    mentions, wrong = wrong_pieces(text, board_before, after)
    sentences = [s for s in re.split(r"[.!?…]+", text) if s.strip()]
    bad_move = truth["quality"] in BAD
    return {
        "notation": NOTATION.findall(text),
        "piece_mentions": mentions,
        "wrong_pieces": wrong,
        "warned": bool(WARNING_WORDS.search(text)) if bad_move else None,
        "false_alarm": bool(STRONG_NEGATIVE.search(text)) if not bad_move else None,
        "sentences": len(sentences),
        "too_long": len(sentences) > 2,
    }
