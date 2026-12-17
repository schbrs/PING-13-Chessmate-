"""Évaluation d'une position et qualité d'un coup (sans ROS).

La qualité vient de la baisse des chances de gain du joueur qui a bougé,
calculée avec le WDL de Stockfish (gain / nulle / perte), pas des centipions bruts :
perdre un pion dans une position déjà gagnée n'est pas une faute.

Chances de gain = gain + nulle / 2, en points de 0 à 100.
"""
from dataclasses import dataclass

import chess
import chess.engine

# Seuils de baisse des chances de gain (points). Point de départ, à calibrer.
GAFFE = 30.0
ERREUR = 20.0
IMPRECISION = 10.0
EXCELLENT = 2.0

QUALITIES = ("excellent coup", "bon coup", "imprécision", "erreur", "gaffe")


@dataclass
class Evaluation:
    """Évaluation d'une position, toujours du point de vue des blancs."""
    cp: int = 0                  # centipions (0 si mat forcé)
    mate: int = 0                # >0 : les blancs matent en N, <0 : les noirs matent en N, 0 : pas de mat
    win: float = 0.0             # 0..1
    draw: float = 1.0
    loss: float = 0.0
    best_move: chess.Move = None

    def chances(self, color):
        """Chances de gain (0..100) pour `color`."""
        if color == chess.WHITE:
            return 100.0 * (self.win + self.draw / 2)
        return 100.0 * (self.loss + self.draw / 2)

    def mate_for(self, color):
        """Mat en N pour `color` (>0), contre lui (<0), ou 0."""
        return self.mate if color == chess.WHITE else -self.mate


def evaluation_of_outcome(board):
    """Évaluation exacte d'une partie terminée (mat, pat, nulle)."""
    outcome = board.outcome(claim_draw=False)
    if outcome is None:
        return None
    if outcome.winner == chess.WHITE:
        return Evaluation(cp=0, mate=1, win=1.0, draw=0.0, loss=0.0)
    if outcome.winner == chess.BLACK:
        return Evaluation(cp=0, mate=-1, win=0.0, draw=0.0, loss=1.0)
    return Evaluation()


def evaluate(engine, board, movetime=0.3):
    """Analyse pleine force. `engine` est un chess.engine.SimpleEngine déjà ouvert."""
    final = evaluation_of_outcome(board)
    if final is not None:
        return final
    info = engine.analyse(
        board, chess.engine.Limit(time=movetime),
        options={"UCI_LimitStrength": False, "Skill Level": 20, "UCI_ShowWDL": True},
    )
    score = info["score"].white()
    wdl = info.get("wdl")
    wdl = wdl.white() if wdl is not None else score.wdl(model="sf", ply=board.ply())
    total = max(1, wdl.total())
    pv = info.get("pv") or []
    return Evaluation(
        cp=score.score() if not score.is_mate() else 0,
        mate=score.mate() or 0,
        win=wdl.wins / total,
        draw=wdl.draws / total,
        loss=wdl.losses / total,
        best_move=pv[0] if pv else None,
    )


def classify(drop, missed_mate=False, allowed_mate=False, is_best=False):
    """Baisse des chances de gain (points) -> étiquette française."""
    if is_best:
        return "excellent coup"          # le meilleur coup n'est jamais une faute
    if missed_mate or allowed_mate or drop >= GAFFE:
        return "gaffe"
    if drop <= EXCELLENT:
        return "excellent coup"
    if drop >= ERREUR:
        return "erreur"
    if drop >= IMPRECISION:
        return "imprécision"
    return "bon coup"


@dataclass
class MoveReport:
    """Résultat de l'analyse d'un coup."""
    color: bool                  # couleur de celui qui a joué
    move: chess.Move
    san: str
    before: Evaluation
    after: Evaluation
    drop: float                  # baisse des chances de gain, 0..100
    quality: str

    @property
    def chances_after(self):
        return self.after.chances(self.color)


def judge_move(board_before, move, before, after):
    """Compare les évaluations avant / après `move`, du point de vue de celui qui le joue."""
    color = board_before.turn
    drop = max(0.0, before.chances(color) - after.chances(color))
    mate_before = before.mate_for(color)
    mate_after = after.mate_for(color)
    # Mat raté : un mat court existait et il n'existe plus (le coup ne mate pas lui-même).
    missed_mate = 0 < mate_before <= 3 and mate_after <= 0 and not _is_mate_after(board_before, move)
    # Mat concédé : l'adversaire a maintenant un mat forcé qu'il n'avait pas.
    allowed_mate = mate_after < 0 and mate_before >= 0
    is_best = before.best_move is not None and move == before.best_move
    return MoveReport(
        color=color, move=move, san=board_before.san(move),
        before=before, after=after, drop=drop,
        quality=classify(drop, missed_mate, allowed_mate, is_best),
    )


def _is_mate_after(board_before, move):
    board = board_before.copy(stack=False)
    board.push(move)
    return board.is_checkmate()
