"""État officiel de la partie (sans ROS, sans interface).

Repris de la classe Game du prototype PING 13 (branche motor, CHESSMATE/chessmate.py).
"""
import chess


class Game:
    """Partie en cours : échiquier python-chess, couleur du joueur humain, historique SAN."""

    def __init__(self, human_color=chess.WHITE, fen=None):
        self.board = chess.Board(fen) if fen else chess.Board()
        self.human_color = human_color
        self.history = []

    @property
    def robot_color(self):
        return not self.human_color

    @property
    def human_turn(self):
        return self.board.turn == self.human_color

    @property
    def move_number(self):
        return self.board.fullmove_number

    def parse(self, uci):
        """Coup UCI (texte) -> chess.Move légal, sinon ValueError."""
        try:
            move = chess.Move.from_uci(uci.strip())
        except (ValueError, AttributeError) as error:
            raise ValueError(f"Coup illisible : {uci!r}") from error
        if move not in self.board.legal_moves:
            raise ValueError(f"Coup illégal : {uci}")
        return move

    def play(self, move):
        if isinstance(move, str):
            move = self.parse(move)
        if move not in self.board.legal_moves:
            raise ValueError(f"Coup illégal : {move.uci()}")
        san = self.board.san(move)
        self.board.push(move)
        self.history.append(san)
        return san

    def possible_moves(self, square):
        return [move for move in self.board.legal_moves if move.from_square == square]

    def outcome(self, claim_draw=False):
        return self.board.outcome(claim_draw=claim_draw)
