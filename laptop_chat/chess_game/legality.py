"""Checks that the moves Chessmate suggests in an analysis are legal (python-chess, exact).

The LLM writes moves in French words ("ton cavalier en f3", "fou de c1 en g5", "le petit roque").
find_mentions() picks them out of each sentence; illegal_mentions() keeps those that no piece can
play in the current position. A sentence that only describes the position ("ton fou en f1 bloque le
roque"), talks about the past ("tu aurais dû jouer...") or says a move is impossible is not checked, nor what
comes after "puis", "ensuite", "prépare"... (a later step of a plan, legal only once the first step is played).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import chess

from chess_game import french

PIECE_WORDS = {"pion": chess.PAWN, "cavalier": chess.KNIGHT, "fou": chess.BISHOP, "tour": chess.ROOK,
               "dame": chess.QUEEN, "reine": chess.QUEEN, "roi": chess.KING}
SQUARE = r"([a-h][1-8])"
PIECE_MOVE = re.compile(
    r"\b(pion|cavalier|fou|tour|dame|reine|roi)s?\b"
    r"(?:\s+(?:de|du|en|sur)\s+" + SQUARE + r"\b)?"
    r"[^.;:!?]{0,30}?\b(?:en|sur|vers|à|jusqu'en|prend\b[^.;:!?]{0,25}?\ben)\s+" + SQUARE + r"\b")
CASTLE = re.compile(r"\b(petit|grand)?\s*roqu(?:e|er|es|ez|ons)\b")
# A sentence with one of these does not suggest a move now: a negation, an impossibility, the past.
NOT_A_SUGGESTION = re.compile(
    r"\b(?:ne|n'|pas|jamais|impossible|bloqu\w*|empêch\w*|interdit\w*|aurai[st]?|aurait|aviez|avais|"
    r"avait|as joué|a joué|ai joué|avez joué|était|déjà)\b")
# What comes after one of these is a later step of a plan ("développe ton fou, puis roque"): not checked.
LATER = re.compile(r"\b(?:puis|ensuite|après|apres|plus tard|bientôt|prépar\w*|pour pouvoir|avant de|une fois)\b")
SENTENCE = re.compile(r"[^.!?]+[.!?]?")


@dataclass(frozen=True)
class Mention:
    text: str                       # as written, e.g. "cavalier de g1 en f3" or "petit roque"
    piece: chess.PieceType          # chess.KING for castling
    to: chess.Square | None         # None for castling
    origin: chess.Square | None     # the "de g1" part, if any
    castle: str | None = None       # "petit", "grand" or "" (just "roquer"); None for a piece move


def find_mentions(text: str) -> list[tuple[str, Mention]]:
    found = []
    for sentence in SENTENCE.findall(text.replace("’", "'")):
        low = LATER.split(sentence.casefold())[0]
        if NOT_A_SUGGESTION.search(low):
            continue
        for m in PIECE_MOVE.finditer(low):
            origin = chess.parse_square(m.group(2)) if m.group(2) else None
            found.append((sentence.strip(), Mention(m.group(0), PIECE_WORDS[m.group(1)],
                                                    chess.parse_square(m.group(3)), origin)))
        for m in CASTLE.finditer(low):
            found.append((sentence.strip(), Mention(m.group(0).strip(), chess.KING, None, None, m.group(1) or "")))
    return found


# The position with `color` to move (a null move if it is the other side's turn).
def side_to_move(board: chess.Board, color: chess.Color) -> chess.Board:
    b = board.copy(stack=False)
    if b.turn != color:
        b.push(chess.Move.null())
    return b


def is_legal_for(board: chess.Board, color: chess.Color, mention: Mention) -> bool:
    b = side_to_move(board, color)
    for move in b.legal_moves:
        if mention.castle is not None:
            if b.is_castling(move) and (mention.castle == ""
                                        or (mention.castle == "petit") == b.is_kingside_castling(move)):
                return True
            continue
        if (b.piece_type_at(move.from_square) == mention.piece and move.to_square == mention.to
                and mention.origin in (None, move.from_square)):
            return True
    return False


# Only describes where a piece already stands ("ton fou en f1"), not a move.
def describes_position(board: chess.Board, mention: Mention) -> bool:
    if mention.castle is not None or mention.to is None:
        return False
    piece = board.piece_at(mention.to)
    return piece is not None and piece.piece_type == mention.piece and mention.origin is None


def illegal_mentions(text: str, board: chess.Board, player_color: chess.Color) -> list[tuple[str, Mention]]:
    bad = []
    for sentence, mention in find_mentions(text):
        if describes_position(board, mention):
            continue
        if is_legal_for(board, player_color, mention) or is_legal_for(board, not player_color, mention):
            continue
        bad.append((sentence, mention))
    return bad


def castle_reason(board: chess.Board, color: chess.Color, kingside: bool) -> str:
    rights = board.has_kingside_castling_rights(color) if kingside else board.has_queenside_castling_rights(color)
    if not rights:
        return "le roi ou cette tour a déjà bougé"
    rank = 0 if color == chess.WHITE else 7
    files = range(5, 7) if kingside else range(1, 4)
    blockers = [board.piece_at(chess.square(f, rank)) for f in files]
    in_between = [f"{french.PIECE[p.piece_type]} en {french.square(chess.square(f, rank))}"
                  for f, p in zip(files, blockers) if p is not None]
    if in_between:
        return "il y a encore des pièces entre le roi et la tour (" + ", ".join(in_between) + ")"
    return "le roi est en échec ou passerait par une case attaquée"


# Why a mention is impossible, and what that piece can do instead, in French for the retry prompt.
def why_illegal(board: chess.Board, player_color: chess.Color, mention: Mention) -> str:
    b = side_to_move(board, player_color)
    if mention.castle is not None:
        sides = [True, False] if mention.castle == "" else [mention.castle == "petit"]
        reasons = [("petit roque" if k else "grand roque") + " impossible : " + castle_reason(b, player_color, k)
                   for k in sides]
        return "« " + mention.text + " » : " + " ; ".join(reasons) + "."
    moves = sorted((m for m in b.legal_moves if b.piece_type_at(m.from_square) == mention.piece),
                   key=lambda m: (m.from_square, m.to_square))
    name = french.PIECE[mention.piece]
    options = "; ".join(french.move_words(b, m) for m in moves) or "aucun"
    return f"« {mention.text} » : aucun {name} ne peut faire ce coup. Coups possibles de ce type de pièce : {options}."


def without_sentences(text: str, sentences: list[str]) -> str:
    kept = [s.strip() for s in SENTENCE.findall(text) if s.strip() and s.strip().replace("’", "'") not in sentences]
    return " ".join(kept)
