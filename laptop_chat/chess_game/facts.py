"""Stockfish's review of a move turned into short French facts for the LLM.

The LLM never has to calculate: it gets the evaluation, the quality of the move, the better
move and the opponent's threat, already written in words ("cavalier de g1 en f3").
"""
from __future__ import annotations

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


# Subject and verbs for a side: by colour ("les Blancs sont"), or by person when Chessmate's colour is known
# ("tu (Noirs) es", "le joueur (Blancs) est").
def subject(color: chess.Color, me: chess.Color | None) -> tuple[str, str, str, str]:
    name = french.COLOR[color]
    if me is None:
        return f"les {name}", "sont", "peuvent", "ont"
    if color == me:
        return f"tu ({name})", "es", "peux", "as"
    return f"le joueur ({name})", "est", "peut", "a"


def eval_words(white_cp: int, white_mate: int | None = None, me: chess.Color | None = None) -> str:
    if white_mate is not None:
        if white_mate == 0:
            return "la partie est finie par échec et mat"
        who, _, can, _ = subject(chess.WHITE if white_mate > 0 else chess.BLACK, me)
        n = abs(white_mate)
        return f"{who} {can} faire échec et mat en {n} coup{'s' if n > 1 else ''}"
    if abs(white_cp) >= MATE_CP:
        who, _, _, has = subject(chess.WHITE if white_cp > 0 else chess.BLACK, me)
        return f"{who} {has} gagné"
    pawns = abs(white_cp) / 100
    if pawns < 0.5:
        return "la partie est équilibrée"
    who, is_, _, _ = subject(chess.WHITE if white_cp > 0 else chess.BLACK, me)
    level = ("légèrement mieux" if pawns < 1.5 else "nettement mieux" if pawns < 3 else "en train de gagner")
    amount = f"{pawns:.1f}".replace(".", ",")
    return f"{who} {is_} {level} (environ {amount} pion{'s' if pawns >= 2 else ''} d'avance)"


def facts_text(review: MoveReview, board_before: chess.Board, move: chess.Move, reply: bool = True) -> str:
    me = not board_before.turn            # the move reviewed is the player's: Chessmate has the other colour
    after = board_before.copy(stack=False)
    after.push(move)
    lines = [
        f"Qualité du coup du joueur : {QUALITY_WORDS[review.quality]}.",
        f"Avant son coup : {eval_words(review.eval_before, review.mate_before, me)}.",
        "Après son coup : " + ("la partie est nulle par pat (tu ne peux plus bouger sans te mettre en échec)"
                               if after.is_stalemate() else eval_words(review.eval_after, review.mate_after, me)) + ".",
    ]
    if review.quality not in ("meilleur", "bon"):
        best = chess.Move.from_uci(review.best_uci)
        lines.append(f"Le meilleur coup du joueur aurait été : {french.move_words(board_before, best)}.")
    if reply and review.reply_san and not after.is_game_over():
        answer = after.parse_san(review.reply_san)
        lines.append(f"Ta meilleure réponse possible maintenant (ne promets pas de la jouer) : "
                     f"{french.move_words(after, answer)}.")
    lines.append(f"Matériel après son coup : {french.material_words(after, me)}.")
    lines.append(f"Phase de jeu : {french.phase(after)}.")
    return "\n".join(lines)


# Extra facts when the player asks for an analysis: the other good moves, and the likely continuation.
def deep_facts_text(review: MoveReview, board_before: chess.Board, move: chess.Move) -> str:
    lines = []
    if review.quality in ("meilleur", "bon") and review.best_uci != move.uci():
        best = chess.Move.from_uci(review.best_uci)
        lines.append(f"Le coup le plus précis aurait été : {french.move_words(board_before, best)}.")
    others = [san for san in review.good_moves if san != review.move_san]
    if others:
        words = [french.move_words(board_before, board_before.parse_san(san)) for san in others]
        label = "Autres bons coups qu'il avait" if review.move_san in review.good_moves else "Les bons coups étaient"
        lines.append(f"{label} : " + " ; ".join(words) + ".")
    if review.pv_after:
        line = board_before.copy(stack=False)
        line.push(move)
        steps = []
        for san in review.pv_after:
            who = "tu joues" if line.turn != board_before.turn else "le joueur joue"
            played = line.parse_san(san)
            steps.append(f"{who} {french.move_words(line, played)}")
            line.push(played)
        lines.append("Suite probable (si chacun joue au mieux) : " + ", puis ".join(steps) + ".")
    return "\n".join(lines)


# The position now, from the review of Chessmate's last move: who is better, the player's best move, the likely line.
def now_facts_text(review: MoveReview, board_before: chess.Board, move: chess.Move) -> str:
    me = board_before.turn                # the move reviewed is Chessmate's
    after = board_before.copy(stack=False)
    after.push(move)
    lines = [f"Position maintenant : {eval_words(review.eval_after, review.mate_after, me)}."]
    if review.pv_after:
        line = after.copy(stack=False)
        steps = []
        for i, san in enumerate(review.pv_after):
            played = line.parse_san(san)
            words = french.move_words(line, played)
            if i == 0:
                lines.append(f"Le meilleur coup du joueur maintenant : {words}.")
            steps.append(f"{'le joueur joue' if line.turn != me else 'tu joues'} {words}")
            line.push(played)
        lines.append("Suite probable (si chacun joue au mieux) : " + ", puis ".join(steps) + ".")
    lines.append(f"Matériel : {french.material_words(after, me)}.")
    lines.append(f"Phase de jeu : {french.phase(after)}.")
    return "\n".join(lines)
