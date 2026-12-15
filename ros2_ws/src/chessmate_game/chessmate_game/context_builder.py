"""Phrases françaises pour le LLM, événements et annonces fixes (sans ROS).

Le LLM ne voit jamais de FEN, de variante ni le meilleur coup : seulement des
faits courts, avec les pièces en toutes lettres, qui disent toujours qui a joué.

Les faits sont écrits à la 3e personne avec des noms explicites : « Chessmate » (le robot)
et « l'humain » (la personne qui joue et qui parle au robot). Ils arrivent dans le message
de l'humain : écrits avec « tu », un petit modèle confond le robot et l'humain.

Les faits (coup du robot, coup illégal, fin de partie) sont dits avec des
phrases fixes, jamais par le LLM : ils doivent toujours être exacts.
"""
import chess

# Priorités des événements (champ "priority" de /chessmate/llm/event)
SILENT = 0      # rien à dire
NORMAL = 1      # prise, échec, imprécision : commenté si le délai entre commentaires est passé
HIGH = 2        # erreur, gaffe : commenté sans attendre
ALWAYS = 3      # fin de partie, coup illégal : phrase fixe, toujours dite

COLOR_NAMES = {chess.WHITE: "blancs", chess.BLACK: "noirs"}
PIECE_NAMES = {
    chess.PAWN: ("pion", False), chess.KNIGHT: ("cavalier", False), chess.BISHOP: ("fou", False),
    chess.ROOK: ("tour", True), chess.QUEEN: ("dame", True), chess.KING: ("roi", False),
}
FEMININE = {"mon": "ma", "ton": "ta", "son": "sa"}
VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}

# Qui parle de quel coup :
# - "human" / "chessmate" : faits à la 3e personne envoyés au LLM (contexte, événements) ;
# - "announce" : l'annonce que le robot dit lui-même à voix haute ;
# - "player" / "robot" : anciennes formes à la 2e personne ("ton fou"), gardées pour compatibilité.
VOICES = {
    "human": dict(play="L'humain a joué", take="L'humain a pris", castle="L'humain a roqué",
                  promote="L'humain a promu", own="son", other_of="de Chessmate",
                  check=", et met Chessmate en échec", mate=" : échec et mat, l'humain a gagné"),
    "chessmate": dict(play="Chessmate a joué", take="Chessmate a pris", castle="Chessmate a roqué",
                      promote="Chessmate a promu", own="son", other_of="de l'humain",
                      check=", et met l'humain en échec", mate=" : échec et mat, Chessmate a gagné"),
    "player": dict(play="Le joueur a joué", take="Le joueur a pris", castle="Le joueur a roqué",
                   promote="Le joueur a promu", own="son", other="ton",
                   check=", et te met en échec", mate=" : échec et mat, tu as perdu"),
    "robot": dict(play="Tu as joué", take="Tu as pris", castle="Tu as roqué",
                  promote="Tu as promu", own="ton", other="son",
                  check=", et tu le mets en échec", mate=" : échec et mat, tu as gagné"),
    "announce": dict(play="Je joue", take="Je prends", castle="Je roque",
                     promote="Je promeus", own="mon", other="ton",
                     check=", échec", mate=", échec et mat"),
}


def piece_words(possessive, piece_type):
    name, feminine = PIECE_NAMES[piece_type]
    return f"{FEMININE[possessive] if feminine else possessive} {name}"


def other_piece(voice, piece_type):
    """La pièce de l'adversaire : "ton fou" (2e personne) ou "le fou de Chessmate" (3e personne)."""
    if "other_of" in voice:
        name, feminine = PIECE_NAMES[piece_type]
        return f"{'la' if feminine else 'le'} {name} {voice['other_of']}"
    return piece_words(voice["other"], piece_type)


def describe_move(board_before, move, voice="human"):
    """Une phrase qui décrit `move` (joué dans `board_before`), avec des mots."""
    v = VOICES[voice]
    piece = board_before.piece_at(move.from_square)
    src, dst = chess.square_name(move.from_square), chess.square_name(move.to_square)
    if board_before.is_castling(move):
        side = "roi" if board_before.is_kingside_castling(move) else "dame"
        text = f"{v['castle']} côté {side}"
    elif board_before.is_en_passant(move):
        text = f"{v['take']} {other_piece(v, chess.PAWN)} en passant avec {v['own']} pion, qui arrive en {dst}"
    elif board_before.is_capture(move):
        victim = board_before.piece_at(move.to_square)
        text = (f"{v['take']} {other_piece(v, victim.piece_type)} en {dst} "
                f"avec {piece_words(v['own'], piece.piece_type)}")
        if move.promotion:
            text += f", qui devient une {PIECE_NAMES[move.promotion][0]}"
    elif move.promotion:
        text = f"{v['promote']} {v['own']} pion en {PIECE_NAMES[move.promotion][0]} en {dst}"
    else:
        text = f"{v['play']} {piece_words(v['own'], piece.piece_type)} de {src} en {dst}"
    after = board_before.copy(stack=False)
    after.push(move)
    if after.is_checkmate():
        text += v["mate"]
    elif after.is_check():
        text += v["check"]
    return text + ("." if voice != "announce" or not after.is_check() else " !")


def robot_move_announcement(board_before, move):
    """Phrase fixe dite par le robot quand il joue, ex. "Je joue mon fou de f1 en c4."."""
    return describe_move(board_before, move, voice="announce")


def material_balance(board):
    """Avance matérielle des blancs (points : pion 1, pièce mineure 3, tour 5, dame 9)."""
    total = 0
    for piece in board.piece_map().values():
        total += VALUES[piece.piece_type] if piece.color == chess.WHITE else -VALUES[piece.piece_type]
    return total


NUMBERS = {1: "un", 2: "deux", 3: "trois", 4: "quatre", 5: "cinq", 6: "six", 7: "sept", 8: "huit"}
START_COUNT = {chess.QUEEN: 1, chess.ROOK: 2, chess.BISHOP: 2, chess.KNIGHT: 2, chess.PAWN: 8}
PLURALS = {chess.QUEEN: "dames", chess.ROOK: "tours", chess.BISHOP: "fous", chess.KNIGHT: "cavaliers",
           chess.PAWN: "pions"}


def lost_pieces(board, color):
    """Pièces que `color` a perdues depuis le début, ex. "un cavalier et deux pions" ("" si aucune)."""
    words = []
    for piece_type in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN):
        n = START_COUNT[piece_type] - len(board.pieces(piece_type, color))
        if n == 1:
            name, feminine = PIECE_NAMES[piece_type]
            words.append(f"{'une' if feminine else 'un'} {name}")
        elif n > 1:
            words.append(f"{NUMBERS[n]} {PLURALS[piece_type]}")
    if not words:
        return ""
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " et " + words[-1]


def material_sentence(board, robot_color):
    diff = material_balance(board) * (1 if robot_color == chess.WHITE else -1)
    if diff == 0:
        return "Matériel : égalité."
    n = abs(diff)
    points = f"{n} point{'s' if n > 1 else ''}"
    who = "Chessmate" if diff > 0 else "l'humain"
    return f"Matériel : {who} a {points} de plus (pion 1, cavalier ou fou 3, tour 5, dame 9)."


def captured_sentence(board, robot_color):
    lost_robot = lost_pieces(board, robot_color)
    lost_human = lost_pieces(board, not robot_color)
    return (f"Pièces perdues par Chessmate : {lost_robot or 'aucune'}. "
            f"Pièces perdues par l'humain : {lost_human or 'aucune'}.")


def winner_sentence(evaluation, robot_color):
    """Ligne « Qui gagne » : la réponse toute faite, à reprendre telle quelle par le LLM."""
    c = evaluation.chances(robot_color)
    if c >= 90:
        text = "Chessmate, avec une position gagnante"
    elif c >= 70:
        text = "Chessmate, avec un net avantage"
    elif c >= 57:
        text = "Chessmate, avec un léger avantage"
    elif c > 43:
        text = "personne, la position est équilibrée"
    elif c > 30:
        text = "l'humain, avec un léger avantage"
    elif c > 10:
        text = "l'humain, avec un net avantage"
    else:
        text = "l'humain, avec une position gagnante"
    return (f"Qui gagne selon Stockfish : {text}. "
            f"Chances de gagner : Chessmate {c:.0f} %, l'humain {100 - c:.0f} %.")


def build_context(board, robot_color, evaluation=None, last_moves=(), player_quality=None):
    """Faits sur la position pour /chessmate/llm/context (ajoutés au dernier message envoyé au LLM).

    `last_moves` : phrases de describe_move() avec les voix "human" et "chessmate", dans l'ordre joué.
    """
    human_color = not robot_color
    facts = [
        f"Couleurs : Chessmate a les {COLOR_NAMES[robot_color]}, l'humain a les {COLOR_NAMES[human_color]}.",
        f"Coup numéro {board.fullmove_number}.",
    ]
    facts += [sentence for sentence in last_moves if sentence]       # derniers coups, dans l'ordre
    if player_quality:
        facts.append(f"Qualité du dernier coup de l'humain selon Stockfish : {player_quality}.")
    facts.append(material_sentence(board, robot_color))
    facts.append(captured_sentence(board, robot_color))
    if board.is_game_over():
        facts.append("La partie est terminée.")
    else:
        if evaluation is not None:
            facts.append(winner_sentence(evaluation, robot_color))
        if board.is_check():
            owner = "de Chessmate" if board.turn == robot_color else "de l'humain"
            facts.append(f"Le roi {owner} est en échec.")
        facts.append("C'est à Chessmate de jouer." if board.turn == robot_color else "C'est à l'humain de jouer.")
    return "\n".join("- " + f for f in facts)


def player_move_event(board_before, move, quality=None):
    """Événement à commenter après un coup du joueur : (texte, priorité). Priorité SILENT = rien."""
    after = board_before.copy(stack=False)
    after.push(move)
    if after.is_game_over():
        return "", SILENT                      # la fin de partie a sa phrase fixe
    text = describe_move(board_before, move, "human")
    captured = board_before.piece_at(move.to_square)
    big_capture = captured is not None and captured.piece_type in (chess.QUEEN, chess.ROOK)
    if quality == "gaffe":
        return f"{text} Selon Stockfish, c'est une gaffe : l'humain perd beaucoup de chances de gagner.", HIGH
    if quality == "erreur":
        return f"{text} Selon Stockfish, c'est une erreur de l'humain.", HIGH
    if quality == "imprécision":
        return f"{text} Selon Stockfish, c'est une petite imprécision de l'humain.", NORMAL
    if big_capture or after.is_check() or board_before.is_castling(move) or move.promotion:
        suffix = " Selon Stockfish, c'est un excellent coup." if quality == "excellent coup" else ""
        return text + suffix, NORMAL
    if quality == "excellent coup" and board_before.is_capture(move):
        return f"{text} Selon Stockfish, c'est un excellent coup.", NORMAL
    return text, SILENT


def game_over_text(board, robot_color, claimed_draw=False):
    """Phrase fixe de fin de partie, ou "" si la partie continue."""
    if claimed_draw:
        return "Partie nulle, d'accord. Merci pour la partie !"
    outcome = board.outcome(claim_draw=False)
    if outcome is None:
        return ""
    if outcome.winner == robot_color:
        return "Échec et mat ! J'ai gagné, merci pour cette belle partie."
    if outcome.winner is not None:
        return "Échec et mat, tu as gagné ! Bravo, bien joué."
    if outcome.termination == chess.Termination.STALEMATE:
        who = "je n'ai" if board.turn == robot_color else "tu n'as"
        return f"Pat ! {who[0].upper() + who[1:]} plus aucun coup possible, la partie est nulle."
    if outcome.termination == chess.Termination.INSUFFICIENT_MATERIAL:
        return "Il ne reste pas assez de pièces pour mater : la partie est nulle."
    return "La partie est nulle."


def illegal_move_text():
    return "Ce coup n'est pas permis, essaie un autre coup."
