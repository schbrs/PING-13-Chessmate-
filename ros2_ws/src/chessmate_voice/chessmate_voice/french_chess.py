"""French chess phrase parser. Pure Python + python-chess, no ROS: unit-test it on any PC."""
import re

import chess

PIECES = {"roi": chess.KING, "dame": chess.QUEEN, "reine": chess.QUEEN, "tour": chess.ROOK,
          "fou": chess.BISHOP, "cavalier": chess.KNIGHT, "pion": chess.PAWN}

# Spoken / mis-transcribed forms of the file letters. "de" and "ce" are deliberately
# absent: they are common French words. A letter only counts if a number follows it.
LETTERS = {"a": "a", "ah": "a", "b": "b", "bé": "b", "c": "c", "cé": "c", "d": "d", "dé": "d",
           "e": "e", "eu": "e", "f": "f", "ef": "f", "effe": "f", "g": "g", "gé": "g",
           "h": "h", "ache": "h", "hache": "h"}
NUMBERS = {"1": 1, "un": 1, "2": 2, "deux": 2, "3": 3, "trois": 3, "4": 4, "quatre": 4,
           "5": 5, "cinq": 5, "6": 6, "six": 6, "7": 7, "sept": 7, "8": 8, "huit": 8}
CAPTURE = {"prend", "prends", "mange", "manges", "capture", "x"}

# (name, regex on the lower-cased text). First match wins.
COMMANDS = [
    ("stop", r"\b(stop|arrête|tais-toi)\b"),
    ("undo", r"\b(annule|annuler|reviens en arrière|retour en arrière)\b"),
    ("resign", r"\b(j'abandonne|abandonne|abandon)\b"),
    ("draw", r"\b(nulle|match nul|partie nulle)\b"),
    ("new_game", r"\b(nouvelle partie|on recommence|recommencer)\b"),
    ("hint", r"\b(conseil|indice|aide-moi|aide moi|meilleur coup)\b"),
    ("repeat", r"\b(répète|répéter|pardon)\b"),
    ("yes", r"^\s*(oui|ouais|exactement|d'accord|c'est ça)\b"),
    ("no", r"^\s*(non|pas du tout)\b"),
    ("my_move_done", r"\b(à toi|à ton tour|c'est à toi|j'ai joué|j'ai fini)\b"),
]
PRIORITY_COMMANDS = {"stop", "undo", "resign"}  # win even if the sentence contains a square


def tokenize(text: str) -> list[str]:
    t = text.lower().replace("’", "'")
    t = re.sub(r"\b([a-h])x([a-h][1-8])\b", r"\1 x \2", t)    # "exd5"       -> "e x d5"
    t = re.sub(r"\b([a-h])\s*-?\s*([1-8])\b", r" \1 \2 ", t)  # "E4", "f-3"  -> "e 4", "f 3"
    t = re.sub(r"[^\w\s]", " ", t)                             # punctuation and apostrophes
    return t.split()


def find_squares(tokens: list[str]) -> list[int]:
    squares, i = [], 0
    while i < len(tokens) - 1:
        letter, number = LETTERS.get(tokens[i]), NUMBERS.get(tokens[i + 1])
        if letter and number:
            squares.append(chess.parse_square(f"{letter}{number}"))
            i += 2
        else:
            i += 1
    return squares


def _result(cands: list[chess.Move], board: chess.Board, squares=()) -> dict:
    if not cands:
        return {"type": "illegal", "squares": [chess.square_name(s) for s in squares]}
    if len(cands) == 1:
        return {"type": "move", "uci": cands[0].uci(), "san": board.san(cands[0])}
    return {"type": "ambiguous", "candidates": [m.uci() for m in cands],
            "san": [board.san(m) for m in cands]}


def parse_move(text: str, board: chess.Board) -> dict:
    """Return {"type": "move"|"ambiguous"|"illegal"|"none", ...} for the side to move."""
    toks = tokenize(text)
    legal = list(board.legal_moves)

    if "roque" in toks:
        side = "petit" if "petit" in toks else "grand" if "grand" in toks else None
        cands = [m for m in legal if board.is_castling(m)
                 and (side is None or board.is_kingside_castling(m) == (side == "petit"))]
        return _result(cands, board)

    squares = find_squares(toks)
    if not squares:
        return {"type": "none"}

    pieces = [PIECES[t] for t in toks if t in PIECES]
    mover = pieces[0] if pieces else None
    promo = None
    if any(t.startswith(("promo", "promu")) for t in toks):
        options = [p for p in pieces if p in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT)]
        promo = options[-1] if options else chess.QUEEN
        if len(pieces) == 1 and mover == promo:   # "promotion cavalier e8": the mover is a pawn
            mover = chess.PAWN
    capture = any(t in CAPTURE for t in toks)

    # A long sentence with a single bare square ("il y a 3 pièces") is chat, not a move.
    if mover is None and len(squares) == 1 and not capture and len(toks) > 5:
        return {"type": "none"}

    to_sq = squares[-1]
    from_sq = squares[0] if len(squares) >= 2 else None
    cands = [m for m in legal
             if m.to_square == to_sq
             and (from_sq is None or m.from_square == from_sq)
             and (mover is None or board.piece_type_at(m.from_square) == mover)
             and (not capture or board.is_capture(m))
             and m.promotion in (None, promo or chess.QUEEN)]
    if mover is None and from_sq is None:          # chess convention: "e4" alone = pawn move
        pawn_moves = [m for m in cands if board.piece_type_at(m.from_square) == chess.PAWN]
        cands = pawn_moves or cands
    return _result(cands, board, squares)


def classify(text: str, board: chess.Board) -> dict:
    """Priority command > move > other command > chat (sent to the LLM)."""
    low = text.lower().replace("’", "'")
    cmd = next((name for name, rx in COMMANDS if re.search(rx, low)), None)
    if cmd in PRIORITY_COMMANDS:
        return {"type": "command", "name": cmd}
    move = parse_move(text, board)
    if move["type"] != "none":
        return move
    if cmd:
        return {"type": "command", "name": cmd}
    return {"type": "chat"}
