"""Phrases françaises pour le LLM, événements et annonces fixes (sans ROS).

Le LLM ne voit jamais de FEN, de variante ni le meilleur coup : seulement des
phrases courtes, avec les pièces en toutes lettres, qui disent toujours qui a joué.
Le contexte est écrit pour le robot ("tu" = le robot, "le joueur" = l'humain).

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

# Qui parle de quel coup : le coup du joueur (pour le robot), le coup du robot (pour le robot),
# et l'annonce que le robot dit lui-même à voix haute.
VOICES = {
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


def describe_move(board_before, move, voice="player"):
    """Une phrase qui décrit `move` (joué dans `board_before`), avec des mots."""
    v = VOICES[voice]
    piece = board_before.piece_at(move.from_square)
    src, dst = chess.square_name(move.from_square), chess.square_name(move.to_square)
    if board_before.is_castling(move):
        side = "roi" if board_before.is_kingside_castling(move) else "dame"
        text = f"{v['castle']} côté {side}"
    elif board_before.is_en_passant(move):
        text = f"{v['take']} {v['other']} pion en passant avec {v['own']} pion, qui arrive en {dst}"
    elif board_before.is_capture(move):
        victim = board_before.piece_at(move.to_square)
        text = (f"{v['take']} {piece_words(v['other'], victim.piece_type)} en {dst} "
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


def material_sentence(board, robot_color):
    diff = material_balance(board) * (1 if robot_color == chess.WHITE else -1)
    if diff == 0:
        return "Matériel : égalité."
    n = abs(diff)
    points = f"{n} point{'s' if n > 1 else ''}"
    return f"Matériel : tu as {points} d'avance." if diff > 0 else f"Matériel : le joueur a {points} d'avance."


def advantage_sentence(evaluation, robot_color):
    c = evaluation.chances(robot_color)
    if c >= 90:
        text = "Tu as une position gagnante"
    elif c >= 70:
        text = "Tu as un net avantage"
    elif c >= 57:
        text = "Tu as un léger avantage"
    elif c > 43:
        text = "La position est équilibrée"
    elif c > 30:
        text = "Le joueur a un léger avantage"
    elif c > 10:
        text = "Le joueur a un net avantage"
    else:
        text = "Le joueur a une position gagnante"
    return f"{text} (tes chances de gagner : {c:.0f} %)."


def build_context(board, robot_color, evaluation=None, last_moves=(), player_quality=None):
    """Résumé français de la position pour /chessmate/llm/context (ajouté au dernier message envoyé au LLM)."""
    parts = [f"Tu joues les {COLOR_NAMES[robot_color]}.", f"Coup {board.fullmove_number}."]
    parts += [s for s in last_moves if s]
    parts.append(material_sentence(board, robot_color))
    if evaluation is not None and not board.is_game_over():
        parts.append(advantage_sentence(evaluation, robot_color))
    if player_quality:
        parts.append(f"Qualité du dernier coup du joueur : {player_quality}.")
    if board.is_game_over():
        parts.append("La partie est terminée.")
    elif board.turn == robot_color:
        parts.append("C'est à toi de jouer.")
    else:
        parts.append("C'est au joueur de jouer.")
    return " ".join(parts)


def player_move_event(board_before, move, quality=None):
    """Événement à commenter après un coup du joueur : (texte, priorité). Priorité SILENT = rien."""
    after = board_before.copy(stack=False)
    after.push(move)
    if after.is_game_over():
        return "", SILENT                      # la fin de partie a sa phrase fixe
    text = describe_move(board_before, move, "player")
    captured = board_before.piece_at(move.to_square)
    big_capture = captured is not None and captured.piece_type in (chess.QUEEN, chess.ROOK)
    if quality == "gaffe":
        return f"{text} C'est une gaffe : le joueur perd beaucoup de chances de gagner.", HIGH
    if quality == "erreur":
        return f"{text} C'est une erreur du joueur.", HIGH
    if quality == "imprécision":
        return f"{text} C'est une petite imprécision du joueur.", NORMAL
    if big_capture or after.is_check() or board_before.is_castling(move) or move.promotion:
        suffix = " C'est un excellent coup." if quality == "excellent coup" else ""
        return text + suffix, NORMAL
    if quality == "excellent coup" and board_before.is_capture(move):
        return f"{text} C'est un excellent coup.", NORMAL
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
