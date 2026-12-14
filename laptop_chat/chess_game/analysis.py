"""Stockfish review of one move: evaluation before/after, move quality, better moves.

Move quality uses the same idea as lichess: how much the player's chances of winning
dropped. Chances come from the evaluation in centipawns (100 = one pawn).
"""
import math
from dataclasses import asdict, dataclass, field

import chess
import chess.engine

MATE_CP = 10000
# Drop of the player's winning chances (percentage points) -> quality.
THRESHOLDS = ((15, "gaffe"), (10, "erreur"), (5, "imprécision"))
GOOD_MOVE_MARGIN = 3.0    # a move within 3 points of the best one also counts as a good suggestion


def win_percent(cp):
    """Chances of winning (0-100) for the side with this evaluation, as on lichess."""
    cp = max(-MATE_CP, min(MATE_CP, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def score_cp(pov_score, color):
    """Evaluation in centipawns from `color`'s point of view; mates become +-10000."""
    return pov_score.pov(color).score(mate_score=MATE_CP)


def mate_in(pov_score, color):
    """Moves to mate from `color`'s point of view (>0 they mate, <0 they get mated), or None."""
    return pov_score.pov(color).mate()


def quality(loss, played_is_best):
    if played_is_best:
        return "meilleur"
    for limit, label in THRESHOLDS:
        if loss >= limit:
            return label
    return "bon"


def side_better(white_cp):
    """'blancs', 'noirs' or 'egal' from White's evaluation (60/40 chances band)."""
    w = win_percent(white_cp)
    return "blancs" if w >= 60 else "noirs" if w <= 40 else "egal"


@dataclass
class MoveReview:
    player: str                     # "blancs" / "noirs": who played the move
    move_uci: str
    move_san: str
    eval_before: int                # White's point of view, centipawns (mate = +-10000)
    eval_after: int
    mate_before: int | None         # White's point of view
    mate_after: int | None
    best_uci: str
    best_san: str
    good_moves: list = field(default_factory=list)   # SAN of moves as good as the best one
    loss: float = 0.0               # drop of the player's winning chances, points
    quality: str = "bon"            # meilleur / bon / imprécision / erreur / gaffe
    reply_san: str = ""             # opponent's best answer after the move ("" if game over)
    pv_after: list = field(default_factory=list)      # SAN, a few moves of the best line after the move
    better: str = "egal"            # who is better after the move: blancs / noirs / egal

    def to_dict(self):
        return asdict(self)


class Analyzer:
    """Wraps a python-chess engine (StockfishEngine.engine) to review moves."""

    def __init__(self, engine, depth=16, multipv=3):
        self.engine = engine
        self.depth = depth
        self.multipv = multipv

    def review(self, board_before, move):
        mover = board_before.turn
        limit = chess.engine.Limit(depth=self.depth)
        infos = self.engine.analyse(board_before, limit, multipv=self.multipv)
        best = infos[0]
        best_move = best["pv"][0]
        best_cp_mover = score_cp(best["score"], mover)

        after = board_before.copy(stack=True)
        after.push(move)
        if after.is_game_over():
            outcome = after.outcome()
            if outcome.winner is None:
                after_white = 0
                mate_after = None
            else:
                after_white = MATE_CP if outcome.winner == chess.WHITE else -MATE_CP
                mate_after = 0
            pv_after = []
        else:
            info_after = self.engine.analyse(after, limit)
            after_white = score_cp(info_after["score"], chess.WHITE)
            mate_after = mate_in(info_after["score"], chess.WHITE)
            pv_after = self._san_line(after, info_after.get("pv", [])[:4])

        after_mover = after_white if mover == chess.WHITE else -after_white
        loss = max(0.0, win_percent(best_cp_mover) - win_percent(after_mover))
        good = [board_before.san(i["pv"][0]) for i in infos
                if "pv" in i and win_percent(best_cp_mover) - win_percent(score_cp(i["score"], mover)) <= GOOD_MOVE_MARGIN]
        played_is_best = move == best_move or board_before.san(move) in good and loss < 1.0
        return MoveReview(
            player="blancs" if mover == chess.WHITE else "noirs",
            move_uci=move.uci(), move_san=board_before.san(move),
            eval_before=score_cp(best["score"], chess.WHITE), eval_after=after_white,
            mate_before=mate_in(best["score"], chess.WHITE), mate_after=mate_after,
            best_uci=best_move.uci(), best_san=board_before.san(best_move), good_moves=good,
            loss=round(loss, 1), quality=quality(loss, played_is_best),
            reply_san=pv_after[0] if pv_after else "", pv_after=pv_after,
            better=side_better(after_white))

    @staticmethod
    def _san_line(board, moves):
        b = board.copy(stack=False)
        out = []
        for m in moves:
            out.append(b.san(m))
            b.push(m)
        return out
