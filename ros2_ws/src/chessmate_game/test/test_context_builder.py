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
        move = cb.describe_move(chess.Board(), chess.Move.from_uci("e2e4"), "human")
        text = cb.build_context(board, chess.BLACK, ev, [move], "bon coup")
        lines = text.split("\n")
        self.assertEqual(lines[0], "- Couleurs : Chessmate a les noirs, l'humain a les blancs.")
        self.assertEqual(lines[1], "- Coup numéro 1.")
        self.assertIn("- L'humain a joué son pion de e2 en e4.", lines)
        self.assertIn("- Qualité du dernier coup de l'humain selon Stockfish : bon coup.", lines)
        self.assertIn("Qui gagne selon Stockfish : l'humain, avec un léger avantage. "
                      "Chances de gagner : Chessmate 40 %, l'humain 60 %.", text)
        self.assertEqual(lines[-1], "- C'est à Chessmate de jouer.")
        self.assertNotIn(board.fen().split()[0], text)
        self.assertNotIn("c5", text)                      # jamais le meilleur coup
        for word in ("tu ", "ton ", "ta ", "toi"):        # 3e personne seulement : pas de confusion robot / humain
            self.assertNotIn(word, text.lower())

    def test_robot_move_in_third_person(self):
        fen = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 2"
        self.assertEqual(cb.describe_move(chess.Board(fen), chess.Move.from_uci("d5e4"), "chessmate"),
                         "Chessmate a pris le pion de l'humain en e4 avec son pion.")

    def test_lost_pieces(self):
        board = chess.Board("r1bq1b1r/ppp3pp/4k3/3np3/1nB5/2N2Q2/PPPP1PPP/R1B1K2R w KQ - 4 9")
        self.assertEqual(cb.lost_pieces(board, chess.WHITE), "un cavalier et un pion")
        self.assertEqual(cb.lost_pieces(board, chess.BLACK), "deux pions")
        self.assertEqual(cb.lost_pieces(chess.Board(), chess.WHITE), "")
        self.assertEqual(cb.captured_sentence(board, chess.BLACK),
                         "Pièces perdues par Chessmate : deux pions. Pièces perdues par l'humain : un cavalier et un pion.")

    def test_winner_is_from_stockfish_not_material(self):
        board = chess.Board("r1bq1b1r/ppp3pp/4k3/3np3/1nB5/2N2Q2/PPPP1PPP/R1B1K2R w KQ - 4 9")
        ev = Evaluation(cp=110, win=0.75, draw=0.20, loss=0.05)
        text = cb.build_context(board, chess.BLACK, ev)
        self.assertIn("Matériel : Chessmate a 2 points de plus", text)          # Chessmate a plus de matériel...
        self.assertIn("Qui gagne selon Stockfish : l'humain, avec un net avantage", text)   # ...mais l'humain gagne

    def test_check_is_stated(self):
        board = chess.Board("4k3/8/8/8/8/8/8/R3K3 w - - 0 1")
        board.push_uci("e1d1"); board.push_uci("e8d8"); board.push_uci("a1a8")
        self.assertIn("- Le roi de Chessmate est en échec.", cb.build_context(board, chess.BLACK))

    def test_material(self):
        board = chess.Board("4k3/8/8/8/8/8/8/R3K3 w - - 0 1")
        self.assertTrue(cb.material_sentence(board, chess.WHITE).startswith("Matériel : Chessmate a 5 points de plus"))
        self.assertTrue(cb.material_sentence(board, chess.BLACK).startswith("Matériel : l'humain a 5 points de plus"))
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
        self.assertIn("L'humain a pris la dame de Chessmate en d5", text)
        self.assertIn("Selon Stockfish", text)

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
