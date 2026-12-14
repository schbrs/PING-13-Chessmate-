"""Stockfish's review of a move turned into short French facts for the LLM.

The LLM never has to calculate: it gets the evaluation, the quality of the move, the better
move and the opponent's threat, already written in words ("cavalier de g1 en f3").
"""
import chess

from chess_game import french
from chess_game.analysis import MATE_CP, MoveReview

QUALITY_WORDS = {
    "meilleur": "le meilleur coup de la position",
    "bon": "un bon coup",
    "imprécision": "une imprécision (un peu moins bon que le meilleur coup)",
    "erreur": "une erreur (le joueur perd une bonne partie de son avantage ou de ses chances)",
    "gaffe": "une gaffe (une grosse erreur qui change le cours de la partie)",
}


def eval_words(white_cp, white_mate=None):
    """Evaluation in words, e.g. 'les Blancs sont nettement mieux (environ 2 pions d'avance)'."""
    if white_mate is not None:
        if white_mate == 0:
            return "la partie est finie par échec et mat"
        side = "Blancs" if white_mate > 0 else "Noirs"
        n = abs(white_mate)
        return f"les {side} peuvent faire échec et mat en {n} coup{'s' if n > 1 else ''}"
    if abs(white_cp) >= MATE_CP:
        return f"les {'Blancs' if white_cp > 0 else 'Noirs'} ont gagné"
    side = "Blancs" if white_cp > 0 else "Noirs"
    pawns = abs(white_cp) / 100
    if pawns < 0.5:
        return "la partie est équilibrée"
    level = ("légèrement mieux" if pawns < 1.5 else "nettement mieux" if pawns < 3 else "en train de gagner")
    amount = f"{pawns:.1f}".replace(".", ",")
    return f"les {side} sont {level} (environ {amount} pion{'s' if pawns >= 2 else ''} d'avance)"


def facts_text(review: MoveReview, board_before: chess.Board, move: chess.Move):
    after = board_before.copy(stack=False)
    after.push(move)
    lines = [
        f"Qualité du coup joué : {QUALITY_WORDS[review.quality]}.",
        f"Avant le coup : {eval_words(review.eval_before, review.mate_before)}.",
        "Après le coup : " + ("la partie est nulle par pat (l'adversaire ne peut plus bouger sans être en échec)"
                              if after.is_stalemate() else eval_words(review.eval_after, review.mate_after)) + ".",
    ]
    if review.quality not in ("meilleur", "bon"):
        best = chess.Move.from_uci(review.best_uci)
        lines.append(f"Le meilleur coup était : {french.move_words(board_before, best)}.")
    if review.reply_san and not after.is_game_over():
        reply = after.parse_san(review.reply_san)
        lines.append(f"Meilleure réponse de l'adversaire maintenant : {french.move_words(after, reply)}.")
    lines.append(f"Matériel après le coup : {french.material_words(after)}.")
    lines.append(f"Phase de jeu : {french.phase(after)}.")
    return "\n".join(lines)
