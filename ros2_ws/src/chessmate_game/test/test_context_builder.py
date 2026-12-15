"""Niveau 1 : phrases françaises envoyées au LLM. Pas de Stockfish, pas de ROS."""
import unittest

import _paths  # noqa: F401
import chess

from chessmate_game import context_builder as cb
from chessmate_game.analyzer import Evaluation


def move_text(fen, uci, voice="player"):
    board = chess.Board(fen)
    return cb.describe_move(board, chess.Move.from_uci(uci), voice)


class DescribeMoveTest(unittest.TestCase):
    def test_quiet_move(self):
        self.assertEqual(move_text(chess.STARTING_FEN, "g1f3"),
                         "Le joueur a joué son cavalier de g1 en f3.")

    def test_capture_says_who_took_what(self):
        fen = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
        self.assertEqual(move_text(fen, "e4d5"), "Le joueur a pris ton pion en d5 avec son pion.")
        self.assertEqual(move_text(fen, "e4d5", "robot"), "Tu as pris son pion en d5 avec ton pion.")

    def test_feminine_pieces(self):
        fen = "4k3/8/8/8/8/8/8/R3K2Q w - - 0 1"
        self.assertEqual(move_text(fen, "h1h4"), "Le joueur a joué sa dame de h1 en h4.")
        self.assertEqual(move_text(fen, "a1a4", "announce"), "Je joue ma tour de a1 en a4.")

    def test_castling(self):
        fen = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"
        self.assertEqual(move_text(fen, "e1g1"), "Le joueur a roqué côté roi.")
        self.assertEqual(move_text(fen, "e1c1", "announce"), "Je roque côté dame.")

    def test_en_passant(self):
        text = move_text("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5d6")
        self.assertIn("en passant", text)
        self.assertIn("ton pion", text)

    def test_promotion(self):
        self.assertEqual(move_text("8/4P3/8/8/8/8/k7/4K3 w - - 0 1", "e7e8q"),
                         "Le joueur a promu son pion en dame en e8.")

    def test_check_and_mate(self):
        fen = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2"
        self.assertEqual(move_text(fen, "d8h4", "announce"), "Je joue ma dame de d8 en h4, échec et mat !")
        self.assertTrue(move_text(fen, "d8h4", "player").endswith("échec et mat, tu as perdu."))
        check = move_text("4k3/8/8/8/8/8/8/R3K3 w - - 0 1", "a1a8")
        self.assertTrue(check.endswith("et te met en échec."))


class ContextTest(unittest.TestCase):
    def test_context_never_contains_fen_or_notation(self):
        board = chess.Board()
        board.push_uci("e2e4")
        ev = Evaluation(cp=30, win=0.30, draw=0.60, loss=0.10, best_move=chess.Move.from_uci("c7c5"))
        text = cb.build_context(board, chess.BLACK, ev, ["Le joueur a joué son pion de e2 en e4."], "bon coup")
        self.assertTrue(text.startswith("Tu joues les noirs. Coup 1."))
        self.assertIn("Qualité du dernier coup du joueur : bon coup.", text)
        self.assertIn("Le joueur a un léger avantage", text)
        self.assertNotIn(board.fen().split()[0], text)
        self.assertNotIn("c5", text)                      # jamais le meilleur coup
        self.assertIn("C'est à toi de jouer.", text)

    def test_material(self):
        board = chess.Board("4k3/8/8/8/8/8/8/R3K3 w - - 0 1")
        self.assertEqual(cb.material_sentence(board, chess.WHITE), "Matériel : tu as 5 points d'avance.")
        self.assertEqual(cb.material_sentence(board, chess.BLACK), "Matériel : le joueur a 5 points d'avance.")
        self.assertEqual(cb.material_sentence(chess.Board(), chess.WHITE), "Matériel : égalité.")


class EventTest(unittest.TestCase):
    def test_blunder_is_high_priority(self):
        text, priority = cb.player_move_event(chess.Board(), chess.Move.from_uci("f2f3"), "gaffe")
        self.assertEqual(priority, cb.HIGH)
        self.assertIn("gaffe", text)

    def test_quiet_good_move_is_silent(self):
        _, priority = cb.player_move_event(chess.Board(), chess.Move.from_uci("e2e4"), "bon coup")
        self.assertEqual(priority, cb.SILENT)

    def test_queen_capture_is_commented(self):
        board = chess.Board("4k3/8/8/3q4/4P3/8/8/4K3 w - - 0 1")
        text, priority = cb.player_move_event(board, chess.Move.from_uci("e4d5"), "excellent coup")
        self.assertEqual(priority, cb.NORMAL)
        self.assertIn("ta dame", text)

    def test_game_over_texts(self):
        board = chess.Board()
        for uci in ("f2f3", "e7e5", "g2g4", "d8h4"):
            board.push_uci(uci)
        self.assertIn("J'ai gagné", cb.game_over_text(board, chess.BLACK))
        self.assertIn("tu as gagné", cb.game_over_text(board, chess.WHITE))
        self.assertEqual(cb.game_over_text(chess.Board(), chess.WHITE), "")
        stalemate = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
        self.assertIn("nulle", cb.game_over_text(stalemate, chess.WHITE))


if __name__ == "__main__":
    unittest.main()
