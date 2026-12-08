"""CHESSMATE – Premier prototype de jeu contre Stockfish.

Le gestionnaire Game et la classe StockfishEngine restent indépendants de
Tkinter pour faciliter une future connexion avec la vision et ROS 2.
"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import shutil
import sys
import tkinter as tk
from tkinter import font, messagebox, ttk

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR / "vendor"))
import chess
import chess.engine


LEVELS = {
    "Débutant": (0, 0.30),
    "Intermédiaire": (5, 0.65),
    "Avancé": (12, 1.0),
    "Expert": (20, 1.5),
}


class Game:
    """État officiel du jeu, indépendant de l'interface et du moteur."""

    def __init__(self, human_color=chess.WHITE):
        self.board = chess.Board()
        self.human_color = human_color
        self.history = []

    @property  
    def human_turn(self): #permet de transformer une methode en un attribut
        return self.board.turn == self.human_color

    def play(self, move):
        if move not in self.board.legal_moves:
            raise ValueError(f"Coup illégal : {move.uci()}")
        san = self.board.san(move)
        self.board.push(move)
        self.history.append(san)

    def possible_moves(self, square):
        return [move for move in self.board.legal_moves if move.from_square == square]

    def outcome(self):
        return self.board.outcome(claim_draw=False)


class StockfishEngine:
    """Communication UCI avec le véritable exécutable Stockfish."""

    def __init__(self, executable):
        executable = Path(executable).resolve()
        self.engine = chess.engine.SimpleEngine.popen_uci(
            str(executable), cwd=str(executable.parent), timeout=15.0
        )
        self.name = self.engine.id.get("name", "Stockfish")
        if "stockfish" not in self.name.lower():
            self.engine.close()
            raise RuntimeError(f"Le moteur trouvé est {self.name}, et non Stockfish.")
        try:
            self.engine.configure({"Threads": min(2, os.cpu_count() or 1), "Hash": 64})
        except Exception:
            self.engine.close()
            raise

    def best_move(self, board, level, game_id):
        skill, time_budget = LEVELS[level]
        if board.is_game_over():
            raise ValueError("La partie est terminée.")
        result = self.engine.play(
            board,
            chess.engine.Limit(time=time_budget),
            game=game_id,
            options={"Skill Level": skill, "UCI_LimitStrength": False},
        )
        if result.move not in board.legal_moves:
            raise RuntimeError("Stockfish a renvoyé un coup non valide.")
        return result.move

    def close(self):
        try:
            self.engine.quit()
        except (chess.engine.EngineError, TimeoutError, OSError):
            self.engine.close()


def find_stockfish():
    override = os.environ.get("STOCKFISH_PATH")
    if override:
        path = Path(override).expanduser()
        if path.is_file():
            return path
        raise FileNotFoundError(f"STOCKFISH_PATH introuvable : {path}")
    if sys.platform == "win32":
        bundled = APP_DIR / "stockfish" / "stockfish-windows-x86-64-universal.exe"
        if bundled.is_file():
            return bundled
    available = shutil.which("stockfish")
    if available:
        return Path(available)
    raise FileNotFoundError("Exécutable Stockfish introuvable dans le dossier du jeu ou le PATH.")


BG = "#172a27"
PANEL = "#203733"
LIGHT = "#efdfbf"
DARK = "#799785"
SELECT = "#e4be66"
LAST_LIGHT = "#f4d893"
LAST_DARK = "#b3b76d"
TEXT = "#f1f3ea"
MUTED = "#a5b8af"
ACCENT = "#a8c9a8"


class ChessApp:
    def __init__(self, root, engine):
        self.root = root
        self.engine = engine
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.closed = False
        self.game = Game()
        self.game_id = object()
        self.selected = None
        self.last_move = None
        self.engine_error = False
        self.claimed_draw = False
        self.status = tk.StringVar(value="À vous de jouer.")
        self.color = tk.StringVar(value="Blancs")
        self.level = tk.StringVar(value="Débutant")
        self.play_level = self.level.get()
        self.square_size = 60
        self.margin = 24
        self.root.title("CHESSMATE | Jouer contre Stockfish")
        self.root.configure(bg=BG)
        self.root.minsize(770, 630)
        self.root.geometry("940x710")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        families = {name.casefold(): name for name in font.families(root)}
        self.piece_font = next((families[name] for name in ("dejavu sans", "segoe ui symbol", "arial unicode ms", "noto sans symbols 2") if name in families), "TkDefaultFont")
        self.build_ui()
        self.refresh()

    def build_ui(self):
        frame = tk.Frame(self.root, bg=BG, padx=24, pady=20)
        frame.pack(fill="both", expand=True)
        header = tk.Frame(frame, bg=BG)
        header.pack(fill="x", pady=(0, 18))
        tk.Label(header, text="CHESSMATE", font=("Segoe UI", 23, "bold"), fg=TEXT, bg=BG).pack(anchor="w")
        tk.Label(header, text="Jouer contre Stockfish", font=("Segoe UI", 11), fg=MUTED, bg=BG).pack(anchor="w")
        main = tk.Frame(frame, bg=BG)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)
        main.columnconfigure(1, weight=0)
        main.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(main, bg=BG, highlightthickness=0, cursor="hand2", width=520, height=520)
        self.canvas.grid(row=0, column=0, sticky="nsew", padx=(0, 18))
        self.canvas.bind("<Configure>", lambda _event: self.draw_board())
        self.canvas.bind("<Button-1>", self.click_board)
        self.sidebar = tk.Frame(main, bg=PANEL, width=260, padx=18, pady=18)
        self.sidebar.grid(row=0, column=1, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.columnconfigure(0, weight=1)
        self.sidebar.rowconfigure(10, weight=1)
        self.status_label = tk.Label(self.sidebar, textvariable=self.status, fg=TEXT, bg=PANEL,
                                     font=("Segoe UI", 15, "bold"), wraplength=225, justify="left", anchor="w")
        self.status_label.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        tk.Label(self.sidebar, text=self.engine.name, fg=MUTED, bg=PANEL, font=("Segoe UI", 10), wraplength=220, justify="left").grid(row=1, column=0, sticky="w", pady=(0, 14))
        tk.Label(self.sidebar, text="Votre couleur", fg=TEXT, bg=PANEL, font=("Segoe UI", 10, "bold")).grid(row=2, column=0, sticky="w")
        self.color_box = ttk.Combobox(self.sidebar, state="readonly", textvariable=self.color, values=("Blancs", "Noirs"))
        self.color_box.grid(row=3, column=0, sticky="ew", pady=(4, 12))
        tk.Label(self.sidebar, text="Difficulté", fg=TEXT, bg=PANEL, font=("Segoe UI", 10, "bold")).grid(row=4, column=0, sticky="w")
        self.level_box = ttk.Combobox(self.sidebar, state="readonly", textvariable=self.level, values=tuple(LEVELS))
        self.level_box.grid(row=5, column=0, sticky="ew", pady=(4, 12))
        self.new_button = tk.Button(self.sidebar, text="Nouvelle partie", bg=ACCENT, fg=BG, activebackground="#c9dfc6", relief="flat", font=("Segoe UI", 11, "bold"), pady=8, command=self.new_game)
        self.new_button.grid(row=6, column=0, sticky="ew", pady=(0, 10))
        self.draw_button = ttk.Button(self.sidebar, text="Réclamer la nulle", command=self.claim_draw, state="disabled")
        self.draw_button.grid(row=7, column=0, sticky="ew", pady=(0, 10))
        self.retry_button = ttk.Button(self.sidebar, text="Réessayer le moteur", command=self.retry_engine)
        self.retry_button.grid(row=8, column=0, sticky="ew", pady=(0, 10))
        self.retry_button.grid_remove()
        tk.Label(self.sidebar, text="Historique des coups", bg=PANEL, fg=TEXT, font=("Segoe UI", 10, "bold")).grid(row=9, column=0, sticky="w", pady=(2, 6))
        history_frame = tk.Frame(self.sidebar, bg=PANEL)
        history_frame.grid(row=10, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(history_frame)
        scrollbar.pack(side="right", fill="y")
        self.history = tk.Listbox(history_frame, bg=BG, fg=TEXT, relief="flat", highlightthickness=0, borderwidth=0, selectbackground="#496257", font=("Consolas", 11), yscrollcommand=scrollbar.set)
        self.history.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.history.yview)
        tk.Label(self.sidebar, text="Cliquez sur une pièce, puis sur sa case de destination.", font=("Segoe UI", 9), fg=MUTED, bg=PANEL, wraplength=220, justify="left").grid(row=11, column=0, sticky="ew", pady=(12, 0))

    def square_at(self, col, row):
        if self.game.human_color == chess.WHITE:
            return chess.square(col, 7 - row)
        return chess.square(7 - col, row)

    def draw_board(self):
        self.canvas.delete("all")
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.square_size = max(1, min((width - 2 * self.margin) // 8, (height - 2 * self.margin) // 8))
        size = self.square_size
        self.origin_x = (width - 8 * size) // 2
        self.origin_y = (height - 8 * size) // 2
        legal_targets = {move.to_square for move in self.game.possible_moves(self.selected)} if self.selected is not None else set()
        last_squares = {self.last_move.from_square, self.last_move.to_square} if self.last_move else set()
        for row in range(8):
            for col in range(8):
                square = self.square_at(col, row)
                x = self.origin_x + col * size
                y = self.origin_y + row * size
                light = (row + col) % 2 == 0
                fill = LIGHT if light else DARK
                if square in last_squares:
                    fill = LAST_LIGHT if light else LAST_DARK
                if square == self.selected:
                    fill = SELECT
                self.canvas.create_rectangle(x, y, x + size, y + size, fill=fill, outline="")
                piece = self.game.board.piece_at(square)
                if square in legal_targets:
                    radius = size * (0.41 if piece else 0.12)
                    middle_x, middle_y = x + size / 2, y + size / 2
                    if piece:
                        self.canvas.create_oval(middle_x-radius, middle_y-radius, middle_x+radius, middle_y+radius, outline="#526d52", width=3)
                    else:
                        self.canvas.create_oval(middle_x-radius, middle_y-radius, middle_x+radius, middle_y+radius, fill="#526d52", outline="")
                if piece:
                    # Une police de symboles échecs est fournie par Windows (Segoe UI Symbol).
                    symbol = piece.unicode_symbol()
                    self.canvas.create_text(x + size / 2, y + size / 2, text=symbol, fill="#202c29", font=(self.piece_font, max(8, int(size * 0.59))))
        for col in range(8):
            file_name = chess.FILE_NAMES[chess.square_file(self.square_at(col, 7))]
            self.canvas.create_text(self.origin_x + (col + 0.5) * size, self.origin_y + 8 * size + 12, text=file_name, fill=MUTED, font=("Segoe UI", 10))
        for row in range(8):
            rank = chess.square_rank(self.square_at(0, row)) + 1
            self.canvas.create_text(self.origin_x - 12, self.origin_y + (row + 0.5) * size, text=str(rank), fill=MUTED, font=("Segoe UI", 10))

    def refresh(self):
        self.draw_board()
        self.history.delete(0, "end")
        for index in range(0, len(self.game.history), 2):
            white = self.game.history[index]
            black = self.game.history[index + 1] if index + 1 < len(self.game.history) else ""
            self.history.insert("end", f"{index // 2 + 1:>3}. {white:<8} {black}")
        if self.game.history:
            self.history.see("end")
        ongoing = self.game.outcome() is None and not self.claimed_draw
        claimable = ongoing and self.game.human_turn and self.future is None and self.game.board.can_claim_draw()
        self.draw_button.config(state="normal" if claimable else "disabled")
        self.new_button.config(state="disabled" if self.future is not None else "normal")
        if self.claimed_draw:
            self.status.set("Partie nulle réclamée.")
        elif self.game.outcome() is not None:
            outcome = self.game.outcome()
            if outcome.winner is None:
                self.status.set("Partie nulle.")
            else:
                self.status.set("Vous avez gagné !" if outcome.winner == self.game.human_color else "Stockfish a gagné.")
        elif self.engine_error:
            self.status.set("Erreur du moteur. Réessayez ou relancez le jeu.")
        elif self.future is not None:
            self.status.set("Stockfish réfléchit…")
        elif self.game.human_turn:
            self.status.set("À vous de jouer !" if not self.game.board.is_check() else "À vous de jouer — échec !")
        else:
            self.status.set("Tour de Stockfish.")

    def click_board(self, event):
        if self.future is not None or not self.game.human_turn or self.game.outcome() or self.claimed_draw or self.engine_error:
            return
        col = (event.x - self.origin_x) // self.square_size
        row = (event.y - self.origin_y) // self.square_size
        if not (0 <= col < 8 and 0 <= row < 8):
            return
        square = self.square_at(col, row)
        piece = self.game.board.piece_at(square)
        if piece and piece.color == self.game.human_color:
            self.selected = None if self.selected == square else square
            self.draw_board()
            return
        if self.selected is None:
            return
        moves = [move for move in self.game.possible_moves(self.selected) if move.to_square == square]
        if not moves:
            self.selected = None
            self.draw_board()
            return
        move = self.choose_promotion(moves) if len(moves) > 1 else moves[0]
        if move is None:
            return
        self.game.play(move)
        self.last_move = move
        self.selected = None
        self.refresh()
        self.request_engine_move()

    def choose_promotion(self, moves):
        dialog = tk.Toplevel(self.root)
        dialog.title("Promotion du pion")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)
        selection = []
        tk.Label(dialog, text="Choisissez la pièce de promotion", padx=20, pady=12).pack()
        for piece_type, label in ((chess.QUEEN, "Dame"), (chess.ROOK, "Tour"), (chess.BISHOP, "Fou"), (chess.KNIGHT, "Cavalier")):
            chosen = next(move for move in moves if move.promotion == piece_type)
            def finish(move=chosen):
                selection.append(move)
                dialog.destroy()
            ttk.Button(dialog, text=label, command=finish).pack(fill="x", padx=20, pady=4)
        ttk.Button(dialog, text="Annuler", command=dialog.destroy).pack(fill="x", padx=20, pady=10)
        self.root.wait_window(dialog)
        return selection[0] if selection else None

    def new_game(self):
        if self.future is not None:
            return
        self.game = Game(chess.WHITE if self.color.get() == "Blancs" else chess.BLACK)
        self.game_id = object()
        self.play_level = self.level.get()
        self.selected = None
        self.last_move = None
        self.claimed_draw = False
        self.engine_error = False
        self.retry_button.grid_remove()
        self.refresh()
        self.request_engine_move()

    def claim_draw(self):
        if self.game.human_turn and self.future is None and self.game.board.can_claim_draw() and not self.game.outcome():
            self.claimed_draw = True
            self.refresh()

    def request_engine_move(self):
        if self.future is not None or self.game.human_turn or self.game.outcome() or self.claimed_draw or self.closed:
            return
        self.future = self.executor.submit(self.engine.best_move, self.game.board.copy(stack=True), self.play_level, self.game_id)
        self.refresh()
        self.root.after(70, self.poll_engine)

    def poll_engine(self):
        if self.closed or self.future is None:
            return
        if not self.future.done():
            self.root.after(70, self.poll_engine)
            return
        future = self.future
        self.future = None
        try:
            move = future.result()
            self.game.play(move)
            self.last_move = move
        except Exception as error:
            self.engine_error = True
            self.retry_button.grid()
            messagebox.showerror("Stockfish", str(error), parent=self.root)
        self.refresh()

    def retry_engine(self):
        if self.future is not None:
            return
        try:
            self.engine.close()
            self.engine = StockfishEngine(find_stockfish())
        except Exception as error:
            messagebox.showerror("Stockfish", str(error), parent=self.root)
            return
        self.engine_error = False
        self.retry_button.grid_remove()
        self.request_engine_move()
        self.refresh()

    def close(self):
        self.closed = True
        self.root.destroy()
        # Le moteur en cours de recherche est laissé terminer avant de fermer UCI.
        self.executor.shutdown(wait=True, cancel_futures=True)
        self.engine.close()


def main():
    root = tk.Tk()
    root.withdraw()
    try:
        engine = StockfishEngine(find_stockfish())
    except Exception as error:
        messagebox.showerror("CHESSMATE – lancement impossible", str(error), parent=root)
        root.destroy()
        return 1
    try:
        ChessApp(root, engine)
    except Exception:
        engine.close()
        root.destroy()
        raise
    root.deiconify()
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
