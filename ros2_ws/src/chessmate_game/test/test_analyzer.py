"""Niveau 1 : qualité des coups.

Les seuils sont testés sans moteur. Les positions connues (gaffes, bons coups)
utilisent le vrai Stockfish : ces tests sont sautés s'il est introuvable
(définir STOCKFISH_PATH).
"""
import unittest

import _paths  # noqa: F401
import chess

from chessmate_game.analyzer import Evaluation, classify, judge_move


class ClassifyTest(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(classify(35), "gaffe")
        self.assertEqual(classify(25), "erreur")
        self.assertEqual(classify(15), "imprécision")
        self.assertEqual(classify(5), "bon coup")
        self.assertEqual(classify(1), "excellent coup")
        self.assertEqual(classify(0, allowed_mate=True), "gaffe")
        self.assertEqual(classify(50, is_best=True), "excellent coup")

    def test_judge_from_mover_point_of_view(self):
        board = chess.Board()
        board.push_uci("e2e4")                                   # les noirs jouent
        before = Evaluation(win=0.10, draw=0.80, loss=0.10)      # 50 % chacun
        after = Evaluation(win=0.70, draw=0.30, loss=0.0)        # noirs : 15 %
        report = judge_move(board, chess.Move.from_uci("f7f6"), before, after)
        self.assertEqual(report.color, chess.BLACK)
        self.assertAlmostEqual(report.drop, 35.0)
        self.assertEqual(report.quality, "gaffe")
        self.assertEqual(report.san, "f6")


def open_engine():
    from chessmate_game.engine import StockfishEngine, find_stockfish
    try:
        return StockfishEngine(find_stockfish())
    except (FileNotFoundError, OSError, RuntimeError) as error:
        raise unittest.SkipTest(f"Stockfish indisponible : {error}")


# (FEN avant le coup, coup UCI, étiquettes acceptées)
KNOWN_POSITIONS = [
    # Ouverture normale
    (chess.STARTING_FEN, "e2e4", {"excellent coup", "bon coup"}),
    # Dame offerte pour rien : en h5 elle est prise par le cavalier f6 ou le pion g6
    ("rnbqkb1r/pppppp1p/5np1/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 3", "d1h5", {"gaffe"}),
    # Mat en un raté (Dxf7#) et dame laissée en prise au cavalier f6
    ("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4", "a2a3", {"gaffe"}),
    # Le mat lui-même
    ("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4", "h5f7", {"excellent coup"}),
    # Mat du couloir
    ("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1", "a1a8", {"excellent coup"}),
]


class KnownPositionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = open_engine()

    @classmethod
    def tearDownClass(cls):
        cls.engine.close()

    def test_known_positions(self):
        for fen, uci, expected in KNOWN_POSITIONS:
            with self.subTest(fen=fen, move=uci):
                board = chess.Board(fen)
                move = chess.Move.from_uci(uci)
                before = self.engine.analyse(board, 0.3)
                after_board = board.copy()
                after_board.push(move)
                after = self.engine.analyse(after_board, 0.3)
                report = judge_move(board, move, before, after)
                self.assertIn(report.quality, expected, f"baisse {report.drop:.1f} points")

    def test_engine_plays_legal_moves_and_gives_wdl(self):
        board = chess.Board()
        move = self.engine.best_move(board, "Débutant")
        self.assertIn(move, board.legal_moves)
        ev = self.engine.analyse(board, 0.2)
        self.assertAlmostEqual(ev.win + ev.draw + ev.loss, 1.0, places=3)
        self.assertGreater(ev.chances(chess.WHITE), 40)


if __name__ == "__main__":
    unittest.main()
