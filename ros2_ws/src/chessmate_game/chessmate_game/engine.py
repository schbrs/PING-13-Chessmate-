"""Stockfish via python-chess, dans ses deux rôles (sans ROS).

- best_move() : jeu affaibli (Skill Level des niveaux PING 13) pour choisir le coup du robot ;
- analyse()   : pleine force avec WDL, pour juger les coups du joueur.

Un seul processus sert les deux rôles : python-chess applique les options
(Skill Level...) à une seule requête. Appeler toujours depuis le même thread
de travail, jamais depuis l'interface ou l'exécuteur ROS.
"""
import os
import shutil
import sys
from pathlib import Path

import chess
import chess.engine

from chessmate_game.analyzer import evaluate

# Niveaux du prototype PING 13 : (Skill Level, secondes par coup)
LEVELS = {
    "Débutant": (0, 0.30),
    "Intermédiaire": (5, 0.65),
    "Avancé": (12, 1.0),
    "Expert": (20, 1.5),
}


def find_stockfish(search_dirs=()):
    """$STOCKFISH_PATH, sinon stockfish-windows-x86-64-universal.exe dans search_dirs, sinon le PATH."""
    override = os.environ.get("STOCKFISH_PATH")
    if override:
        path = Path(override).expanduser()
        if path.is_file():
            return path
        raise FileNotFoundError(f"STOCKFISH_PATH introuvable : {path}")
    if sys.platform == "win32":
        for folder in search_dirs:
            bundled = Path(folder) / "stockfish-windows-x86-64-universal.exe"
            if bundled.is_file():
                return bundled
    for name in ("stockfish", "/usr/games/stockfish"):
        found = shutil.which(name)
        if found:
            return Path(found)
    raise FileNotFoundError("Exécutable Stockfish introuvable (définir STOCKFISH_PATH).")


class StockfishEngine:
    def __init__(self, executable, threads=1, hash_mb=64):
        executable = Path(executable).resolve()
        self.engine = chess.engine.SimpleEngine.popen_uci(
            str(executable), cwd=str(executable.parent), timeout=15.0)
        self.name = self.engine.id.get("name", "Stockfish")
        if "stockfish" not in self.name.lower():
            self.engine.close()
            raise RuntimeError(f"Le moteur trouvé est {self.name}, et non Stockfish.")
        try:
            self.engine.configure({"Threads": threads, "Hash": hash_mb})
        except Exception:
            self.engine.close()
            raise

    def best_move(self, board, level="Débutant", game_id=None):
        skill, time_budget = LEVELS[level]
        if board.is_game_over():
            raise ValueError("La partie est terminée.")
        result = self.engine.play(
            board, chess.engine.Limit(time=time_budget), game=game_id,
            options={"Skill Level": skill, "UCI_LimitStrength": False},
        )
        if result.move not in board.legal_moves:
            raise RuntimeError("Stockfish a renvoyé un coup non valide.")
        return result.move

    def analyse(self, board, movetime=0.3):
        return evaluate(self.engine, board, movetime)

    def close(self):
        try:
            self.engine.quit()
        except (chess.engine.EngineError, TimeoutError, OSError):
            self.engine.close()
