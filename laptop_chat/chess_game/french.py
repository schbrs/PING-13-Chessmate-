"""Chess positions and moves described in French words (no engine, no LLM).

Used to build the prompts: the LLM receives "cavalier de g1 en f3" next to the
notation, so it does not have to decode the notation itself.
"""
from __future__ import annotations

import chess

PIECE = {chess.PAWN: "pion", chess.KNIGHT: "cavalier", chess.BISHOP: "fou",
         chess.ROOK: "tour", chess.QUEEN: "dame", chess.KING: "roi"}
PIECE_PLURAL = {chess.PAWN: "pions", chess.KNIGHT: "cavaliers", chess.BISHOP: "fous",
                chess.ROOK: "tours", chess.QUEEN: "dames", chess.KING: "rois"}
ARTICLE = {chess.QUEEN: "la", chess.ROOK: "la"}          # feminine pieces; the others take "le"
COLOR = {chess.WHITE: "Blancs", chess.BLACK: "Noirs"}
VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
ORDER = (chess.KING, chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN)


def square(sq: chess.Square) -> str:
    return chess.square_name(sq)


def move_words(board: chess.Board, move: chess.Move) -> str:
    piece = board.piece_at(move.from_square)
    if piece is None:
        raise ValueError(f"no piece on {square(move.from_square)}")
    if board.is_castling(move):
        text = "petit roque" if chess.square_file(move.to_square) > chess.square_file(move.from_square) else "grand roque"
    else:
        name = PIECE[piece.piece_type]
        src, dst = square(move.from_square), square(move.to_square)
        if board.is_en_passant(move):
            text = f"pion de {src} prend le pion en passant, en {dst}"
        elif board.is_capture(move):
            taken = board.piece_at(move.to_square)
            text = f"{name} de {src} prend {ARTICLE.get(taken.piece_type, 'le')} {PIECE[taken.piece_type]} en {dst}"
        else:
            text = f"{name} de {src} en {dst}"
        if move.promotion:
            text += f", promu en {PIECE[move.promotion]}"
    after = board.copy(stack=False)
    after.push(move)
    if after.is_checkmate():
        text += ", échec et mat"
    elif after.is_check():
        text += ", échec"
    elif after.is_stalemate():
        text += ", pat"
    return text


def pieces_text(board: chess.Board) -> str:
    lines = []
    for color in (chess.WHITE, chess.BLACK):
        parts = []
        for ptype in ORDER:
            squares = sorted(board.pieces(ptype, color), key=lambda s: (chess.square_file(s), chess.square_rank(s)))
            if not squares:
                continue
            names = [square(s) for s in squares]
            listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " et " + names[-1]
            parts.append(f"{PIECE[ptype] if len(names) == 1 else PIECE_PLURAL[ptype]} {listed}")
        lines.append(f"{COLOR[color]} : " + ", ".join(parts))
    return "\n".join(lines)


def moves_text(board: chess.Board) -> str:
    replay = board.root()
    out = []
    for move in board.move_stack:
        if replay.turn == chess.WHITE:
            out.append(f"{replay.fullmove_number}. {replay.san(move)}")
        else:
            prefix = f"{replay.fullmove_number}... " if not out else ""
            out.append(prefix + replay.san(move))
        replay.push(move)
    return " ".join(out)


def material(board: chess.Board) -> tuple[int, int]:
    white, black = (sum(VALUE[p] * len(board.pieces(p, c)) for p in VALUE) for c in (chess.WHITE, chess.BLACK))
    return white, black


def material_words(board: chess.Board) -> str:
    white, black = material(board)
    diff = white - black
    if diff == 0:
        return "matériel égal"
    leader = COLOR[chess.WHITE if diff > 0 else chess.BLACK]
    n = abs(diff)
    what = {1: "un pion", 2: "deux pions", 3: "l'équivalent d'une pièce mineure",
            5: "l'équivalent d'une tour", 9: "l'équivalent d'une dame"}.get(n, f"{n} points de matériel")
    return f"les {leader} ont {what} de plus"


def phase(board: chess.Board) -> str:
    heavy = sum(VALUE[p] * len(board.pieces(p, c)) for p in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
                for c in (chess.WHITE, chess.BLACK))
    if heavy <= 26:
        return "finale"
    return "ouverture" if board.fullmove_number <= 10 else "milieu de partie"
