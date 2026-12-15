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


def pieces_of(board: chess.Board, color: chess.Color) -> str:
    parts = []
    for ptype in ORDER:
        squares = sorted(board.pieces(ptype, color), key=lambda s: (chess.square_file(s), chess.square_rank(s)))
        if not squares:
            continue
        names = [square(s) for s in squares]
        listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " et " + names[-1]
        parts.append(f"{PIECE[ptype] if len(names) == 1 else PIECE_PLURAL[ptype]} {listed}")
    return ", ".join(parts)


def pieces_text(board: chess.Board) -> str:
    return "\n".join(f"{COLOR[color]} : {pieces_of(board, color)}" for color in (chess.WHITE, chess.BLACK))


# ---------- who played what: "toi" = Chessmate (the moves Stockfish chose for it), "le joueur" = the human ----------
def owner(color: chess.Color, chessmate_color: chess.Color) -> str:
    return f"toi ({COLOR[color]})" if color == chessmate_color else f"le joueur ({COLOR[color]})"


def owned_pieces_text(board: chess.Board, chessmate_color: chess.Color) -> str:
    return (f"Tes pièces ({COLOR[chessmate_color]}) : {pieces_of(board, chessmate_color)}\n"
            f"Pièces du joueur ({COLOR[not chessmate_color]}) : {pieces_of(board, not chessmate_color)}")


def owned_moves_text(board: chess.Board, chessmate_color: chess.Color, last: int = 20) -> str:
    replay = board.root()
    lines = []
    for move in board.move_stack:
        number = f"{replay.fullmove_number}." if replay.turn == chess.WHITE else f"{replay.fullmove_number}..."
        lines.append(f"{number} {owner(replay.turn, chessmate_color)} : {move_words(replay, move)}")
        replay.push(move)
    if len(lines) > last:
        lines = [f"(les {len(lines) - last} premiers coups ne sont pas détaillés)"] + lines[-last:]
    return "\n".join(lines)


def last_moves_text(board: chess.Board, chessmate_color: chess.Color) -> str:
    found: dict[bool, str] = {}
    replay = board.copy(stack=True)
    while replay.move_stack and len(found) < 2:
        move = replay.pop()
        found.setdefault(replay.turn == chessmate_color, move_words(replay, move))
    mine = found.get(True, "tu n'as pas encore joué")
    theirs = found.get(False, "il n'a pas encore joué")
    return f"Ton dernier coup : {mine}.\nDernier coup du joueur : {theirs}."


# Added to every game context: who "toi", "je", "mon coup"... refer to. Same convention as Sacha's
# context_builder.py (branch feature/chessmate_game_alienware).
OWNERSHIP_RULE = (
    "Qui est qui : tu es Chessmate. Les coups marqués « toi » sont les tiens : c'est toi qui les as choisis "
    "et joués, parle-en à la première personne (« j'ai joué mon fou »). Quand le joueur dit « mon coup », "
    "« ma dame » ou « j'ai joué », il parle de SES coups et de SES pièces ; quand il dit « ton coup », "
    "« ta tour » ou « tu as joué », il parle des tiens. Ne parle jamais de Stockfish ni d'un moteur d'échecs : "
    "c'est toi qui joues.")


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



# Every legal move of the side to move, in words, so the LLM never suggests an impossible one
# (castling through a piece, a blocked pawn...).
def legal_moves_text(board: chess.Board) -> str:
    moves = sorted(board.legal_moves, key=lambda m: (ORDER.index(board.piece_type_at(m.from_square)),
                                                     m.from_square, m.to_square))
    words = [move_words(board, m) for m in moves]
    castling = any(board.is_castling(m) for m in moves)
    return ("; ".join(words) + "." + ("" if castling else " Le roque n'est pas possible maintenant.")) if words else ""

def material(board: chess.Board) -> tuple[int, int]:
    white, black = (sum(VALUE[p] * len(board.pieces(p, c)) for p in VALUE) for c in (chess.WHITE, chess.BLACK))
    return white, black


def material_words(board: chess.Board, chessmate_color: chess.Color | None = None) -> str:
    white, black = material(board)
    diff = white - black
    if diff == 0:
        return "matériel égal"
    ahead = chess.WHITE if diff > 0 else chess.BLACK
    n = abs(diff)
    what = {1: "un pion", 2: "deux pions", 3: "l'équivalent d'une pièce mineure",
            5: "l'équivalent d'une tour", 9: "l'équivalent d'une dame"}.get(n, f"{n} points de matériel")
    if chessmate_color is None:
        return f"les {COLOR[ahead]} ont {what} de plus"
    if ahead == chessmate_color:
        return f"tu ({COLOR[ahead]}) as {what} de plus"
    return f"le joueur ({COLOR[ahead]}) a {what} de plus"


def phase(board: chess.Board) -> str:
    heavy = sum(VALUE[p] * len(board.pieces(p, c)) for p in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
                for c in (chess.WHITE, chess.BLACK))
    if heavy <= 26:
        return "finale"
    return "ouverture" if board.fullmove_number <= 10 else "milieu de partie"
