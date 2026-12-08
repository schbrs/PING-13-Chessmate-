CHESSMATE — Premier prototype, ESIGELEC
======================================

Jouer contre Stockfish 19 sur un ordinateur Windows x86-64 (Intel/AMD).
Python 3.10 ou supérieur, avec Tkinter, doit être installé. Aucun pip install
n'est nécessaire : python-chess 1.11.2 et Stockfish 19 sont inclus.

1. Extraire entièrement le ZIP dans un dossier de votre choix.
2. Double-cliquer sur LANCER_CHESSMATE.bat.
3. Cliquer sur une pièce, puis sur une case de destination légale.
4. Stockfish répond automatiquement. Pour modifier la couleur ou la difficulté,
   sélectionner les options puis cliquer sur Nouvelle partie.

Pour lancer depuis VS Code / un terminal : python chessmate.py
Si Python manque : https://www.python.org/downloads/windows/

Organisation du code :
- Game : état de l'échiquier, validation des coups et historique.
- StockfishEngine : échange UCI avec le moteur, calcul du meilleur coup.
- ChessApp : interface graphique et alternance humain / ordinateur.

Ces trois éléments permettront de remplacer la saisie graphique par le module
de vision et de transmettre ensuite les coups à la commande robotique.

Sources et licences :
- Stockfish 19 : https://github.com/official-stockfish/Stockfish/releases/tag/sf_19
  Distribution officielle incluse dans stockfish/, avec sources et Copying.txt.
  Les instructions de compilation et les réseaux correspondants sont référencés
  dans le dossier wiki/ et dans le code source officiel.
- python-chess 1.11.2 : https://github.com/niklasf/python-chess
  Code source inclus dans vendor/chess/ et licence GPL dans vendor/LICENSE-python-chess.txt.
- Le code du prototype est distribué sous GPL-3.0-or-later (voir LICENSE-chessmate.txt).

Linux / macOS : utiliser un exécutable Stockfish adapté au système installé dans
le PATH, ou définir STOCKFISH_PATH avec son chemin absolu, puis lancer chessmate.py.
