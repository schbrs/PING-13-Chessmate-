"""Niveau 1 : règles du jeu (CV04 légalité, CV03 coups spéciaux). Pas de Stockfish, pas de ROS."""
import unittest

import _paths  # noqa: F401
import chess

from chessmate_game.game_manager import Game


class GameTest(unittest.TestCase):
    def test_legal_move_is_played_and_recorded(self):
        game = Game()
        self.assertEqual(game.play("e2e4"), "e4")
        self.assertEqual(game.history, ["e4"])
        self.assertFalse(game.human_turn)

    def test_illegal_move_is_refused(self):
        game = Game()
        with self.assertRaises(ValueError):
            game.play("e2e5")
        with self.assertRaises(ValueError):
            game.play("abcd")
        self.assertEqual(game.history, [])

    def test_castling(self):
        game = Game(fen="r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
        self.assertEqual(game.play("e1g1"), "O-O")
        self.assertEqual(game.play("e8c8"), "O-O-O")

    def test_en_passant(self):
        game = Game(fen="4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
        self.assertEqual(game.play("e5d6"), "exd6")
        self.assertIsNone(game.board.piece_at(chess.D5))

    def test_promotion(self):
        game = Game(fen="8/4P3/8/8/8/8/k7/4K3 w - - 0 1")
        game.play("e7e8q")
        self.assertEqual(game.board.piece_at(chess.E8).piece_type, chess.QUEEN)

    def test_checkmate_and_stalemate(self):
        game = Game()
        for uci in ("f2f3", "e7e5", "g2g4", "d8h4"):
            game.play(uci)
        self.assertTrue(game.outcome().winner is chess.BLACK)
        stalemate = Game(fen="7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
        self.assertEqual(stalemate.outcome().termination, chess.Termination.STALEMATE)

    def test_robot_color(self):
        self.assertEqual(Game(chess.BLACK).robot_color, chess.WHITE)


if __name__ == "__main__":
    unittest.main()
