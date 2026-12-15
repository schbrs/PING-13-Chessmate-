"""Game state and Stockfish opponent.

Taken from the team's prototype (branch `motor`, CHESSMATE/chessmate.py, GPL-3.0-or-later),
without the Tkinter part, so the LLM commentator and the benchmark can use it too.
Changes: Stockfish is also searched in the usual Linux places, and Game keeps the
position before the last move (needed to comment that move).
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import chess
import chess.engine


LEVELS = {                 # Stockfish "Skill Level" and thinking time (s), as in the prototype
    "Débutant": (0, 0.30),
    "Intermédiaire": (5, 0.65),
    "Avancé": (12, 1.0),
    "Expert": (20, 1.5),
}


class Game:
    """Official game state, independent of the interface and of the engine."""

    def __init__(self, human_color: chess.Color = chess.WHITE) -> None:
        self.board = chess.Board()
        self.human_color = human_color
        self.history: list[str] = []          # SAN of every move

    @property
    def human_turn(self) -> bool:
        return self.board.turn == self.human_color

    def play(self, move: chess.Move) -> chess.Board:
        if move not in self.board.legal_moves:
            raise ValueError(f"Coup illégal : {move.uci()}")
        before = self.board.copy(stack=True)
        self.history.append(self.board.san(move))
        self.board.push(move)
        return before

    def possible_moves(self, square: chess.Square) -> list[chess.Move]:
        return [move for move in self.board.legal_moves if move.from_square == square]

    def outcome(self) -> chess.Outcome | None:
        return self.board.outcome(claim_draw=False)


def find_stockfish() -> Path:
    override = os.environ.get("STOCKFISH_PATH")
    if override:
        path = Path(override).expanduser()
        if path.is_file():
            return path
        raise FileNotFoundError(f"STOCKFISH_PATH introuvable : {path}")
    found = shutil.which("stockfish")
    if found:
        return Path(found)
    for candidate in ("/usr/games/stockfish", "/usr/local/bin/stockfish"):
        if Path(candidate).is_file():
            return Path(candidate)
    raise FileNotFoundError(
        "Stockfish introuvable : sudo apt install stockfish, ou définir STOCKFISH_PATH.")


class StockfishEngine:
    """UCI connection to the real Stockfish executable."""

    def __init__(self, executable: str | Path | None = None, threads: int = 2, hash_mb: int = 64) -> None:
        executable = Path(executable or find_stockfish()).resolve()
        self.engine = chess.engine.SimpleEngine.popen_uci(str(executable), cwd=str(executable.parent), timeout=15.0)
        self.name = self.engine.id.get("name", "Stockfish")
        if "stockfish" not in self.name.lower():
            self.engine.close()
            raise RuntimeError(f"Le moteur trouvé est {self.name}, et non Stockfish.")
        self.engine.configure({"Threads": max(1, min(threads, os.cpu_count() or 1)), "Hash": hash_mb})

    def best_move(self, board: chess.Board, level: str, game_id: object | None = None) -> chess.Move:
        skill, time_budget = LEVELS[level]
        if board.is_game_over():
            raise ValueError("La partie est terminée.")
        result = self.engine.play(board, chess.engine.Limit(time=time_budget), game=game_id,
                                  options={"Skill Level": skill, "UCI_LimitStrength": False})
        if result.move not in board.legal_moves:
            raise RuntimeError("Stockfish a renvoyé un coup non valide.")
        return result.move

    def close(self) -> None:
        try:
            self.engine.quit()
        except (chess.engine.EngineError, TimeoutError, OSError):
            self.engine.close()
