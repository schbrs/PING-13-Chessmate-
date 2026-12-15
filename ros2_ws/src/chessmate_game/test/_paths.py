"""Rend les tests lançables sans ROS ni installation (Windows) :
ajoute le paquet chessmate_game au chemin, et python-chess de CHESSMATE/vendor s'il n'est pas installé."""
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = PACKAGE_DIR.parents[2]

if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))
try:
    import chess  # noqa: F401
except ImportError:
    sys.path.insert(0, str(REPO_DIR / "CHESSMATE" / "vendor"))
