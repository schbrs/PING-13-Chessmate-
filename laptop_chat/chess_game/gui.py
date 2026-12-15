"""Tkinter game against Stockfish, with Chessmate's comments and questions (LLM via Ollama).

The board, side panel and move handling come from the team's prototype (branch `motor`,
CHESSMATE/chessmate.py, GPL-3.0-or-later). Added: the "Chessmate" panel under the board.
LLM calls run in a background thread and send their text to the window through a queue.
"""
from __future__ import annotations

import queue
import time
import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from tkinter import font, messagebox, ttk

import chess

from chess_game.commentator import Commentator, GameChat
from chess_game.game import LEVELS, Game, StockfishEngine, find_stockfish
from chessmate_chat.llm import LlmError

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
UI_FONT = "DejaVu Sans"            # installed by default on Ubuntu (fonts-dejavu-core)
UI_FONT_MONO = "DejaVu Sans Mono"  # same package, fixed width for the move history


class ChessApp:
    def __init__(self, root: tk.Tk, engine: StockfishEngine, commentator: Commentator | None = None,
                 chat: GameChat | None = None, level: str = "Débutant") -> None:
        self.root = root
        self.engine = engine
        self.commentator = commentator      # None = no LLM comments
        self.chat = chat                    # None = no questions
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.llm_executor = ThreadPoolExecutor(max_workers=1)
        self.llm_queue: queue.Queue[tuple[str, str]] = queue.Queue()     # (kind, text), see write_talk()
        self.llm_ready = False
        self.comment_seq = 0
        self.last_comment = ""
        self.future: Future[chess.Move] | None = None      # Stockfish's move being computed
        self.closed = False
        self.game = Game()
        self.game_id = object()
        self.selected: chess.Square | None = None
        self.last_move: chess.Move | None = None
        self.engine_error = False
        self.claimed_draw = False
        self.status = tk.StringVar(value="À vous de jouer.")
        self.color = tk.StringVar(value="Blancs")
        self.level = tk.StringVar(value=level if level in LEVELS else "Débutant")
        self.play_level = self.level.get()
        self.square_size = 60
        self.margin = 24
        self.root.title("CHESSMATE | Jouer contre Stockfish avec les commentaires de Chessmate")
        self.root.configure(bg=BG)
        self.root.minsize(770, 760)
        self.root.geometry("960x860")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        families = {name.casefold(): name for name in font.families(root)}
        self.piece_font = next((families[name] for name in ("dejavu sans", "noto sans symbols 2") if name in families), "TkDefaultFont")
        self.build_ui()
        self.refresh()
        self.root.after(50, self.drain_llm_queue)
        if self.commentator or self.chat:
            self.llm_executor.submit(self.prepare_llm)
        else:
            self.say_info("Commentaires désactivés.")

    # ---------- interface ----------
    def build_ui(self) -> None:
        frame = tk.Frame(self.root, bg=BG, padx=24, pady=16)
        frame.pack(fill="both", expand=True)
        header = tk.Frame(frame, bg=BG)
        header.pack(fill="x", pady=(0, 12))
        tk.Label(header, text="CHESSMATE", font=(UI_FONT, 23, "bold"), fg=TEXT, bg=BG).pack(anchor="w")
        tk.Label(header, text="Jouer contre Stockfish, commenté par Chessmate", font=(UI_FONT, 11),
                 fg=MUTED, bg=BG).pack(anchor="w")
        main = tk.Frame(frame, bg=BG)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)
        main.columnconfigure(1, weight=0)
        main.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(main, bg=BG, highlightthickness=0, cursor="hand2", width=480, height=480)
        self.canvas.grid(row=0, column=0, sticky="nsew", padx=(0, 18))
        self.canvas.bind("<Configure>", lambda _event: self.draw_board())
        self.canvas.bind("<Button-1>", self.click_board)
        self.sidebar = tk.Frame(main, bg=PANEL, width=260, padx=18, pady=18)
        self.sidebar.grid(row=0, column=1, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.columnconfigure(0, weight=1)
        self.sidebar.rowconfigure(10, weight=1)
        self.status_label = tk.Label(self.sidebar, textvariable=self.status, fg=TEXT, bg=PANEL,
                                     font=(UI_FONT, 15, "bold"), wraplength=225, justify="left", anchor="w")
        self.status_label.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        tk.Label(self.sidebar, text=self.engine.name, fg=MUTED, bg=PANEL, font=(UI_FONT, 10), wraplength=220,
                 justify="left").grid(row=1, column=0, sticky="w", pady=(0, 14))
        tk.Label(self.sidebar, text="Votre couleur", fg=TEXT, bg=PANEL, font=(UI_FONT, 10, "bold")).grid(row=2, column=0, sticky="w")
        self.color_box = ttk.Combobox(self.sidebar, state="readonly", textvariable=self.color, values=("Blancs", "Noirs"))
        self.color_box.grid(row=3, column=0, sticky="ew", pady=(4, 12))
        tk.Label(self.sidebar, text="Difficulté", fg=TEXT, bg=PANEL, font=(UI_FONT, 10, "bold")).grid(row=4, column=0, sticky="w")
        self.level_box = ttk.Combobox(self.sidebar, state="readonly", textvariable=self.level, values=tuple(LEVELS))
        self.level_box.grid(row=5, column=0, sticky="ew", pady=(4, 12))
        self.new_button = tk.Button(self.sidebar, text="Nouvelle partie", bg=ACCENT, fg=BG, activebackground="#c9dfc6",
                                    relief="flat", font=(UI_FONT, 11, "bold"), pady=8, command=self.new_game)
        self.new_button.grid(row=6, column=0, sticky="ew", pady=(0, 10))
        self.draw_button = ttk.Button(self.sidebar, text="Réclamer la nulle", command=self.claim_draw, state="disabled")
        self.draw_button.grid(row=7, column=0, sticky="ew", pady=(0, 10))
        self.retry_button = ttk.Button(self.sidebar, text="Réessayer le moteur", command=self.retry_engine)
        self.retry_button.grid(row=8, column=0, sticky="ew", pady=(0, 10))
        self.retry_button.grid_remove()
        tk.Label(self.sidebar, text="Historique des coups", bg=PANEL, fg=TEXT, font=(UI_FONT, 10, "bold")).grid(row=9, column=0, sticky="w", pady=(2, 6))
        history_frame = tk.Frame(self.sidebar, bg=PANEL)
        history_frame.grid(row=10, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(history_frame)
        scrollbar.pack(side="right", fill="y")
        self.history = tk.Listbox(history_frame, bg=BG, fg=TEXT, relief="flat", highlightthickness=0, borderwidth=0,
                                  selectbackground="#496257", font=(UI_FONT_MONO, 11), yscrollcommand=scrollbar.set)
        self.history.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.history.yview)

        # Chessmate panel: comments and questions
        talk = tk.Frame(frame, bg=PANEL, padx=14, pady=10)
        talk.pack(fill="x", pady=(12, 0))
        talk.columnconfigure(0, weight=1)
        tk.Label(talk, text="Chessmate", bg=PANEL, fg=TEXT, font=(UI_FONT, 10, "bold")).grid(row=0, column=0, sticky="w")
        self.talk_text = tk.Text(talk, height=7, wrap="word", bg=BG, fg=TEXT, relief="flat", font=(UI_FONT, 11),
                                 padx=8, pady=6, state="disabled")
        self.talk_text.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 8))
        self.talk_text.tag_configure("bot", foreground="#9fe0a8", font=(UI_FONT, 11, "bold"))
        self.talk_text.tag_configure("you", foreground="#8fd3e8", font=(UI_FONT, 11, "bold"))
        self.talk_text.tag_configure("info", foreground=MUTED, font=(UI_FONT, 9))
        self.question = tk.StringVar()
        entry = ttk.Entry(talk, textvariable=self.question)
        entry.grid(row=2, column=0, sticky="ew", padx=(0, 8))
        entry.bind("<Return>", lambda _e: self.ask())
        self.ask_button = ttk.Button(talk, text="Demander à Chessmate", command=self.ask)
        self.ask_button.grid(row=2, column=1)

    def square_at(self, col: int, row: int) -> chess.Square:
        if self.game.human_color == chess.WHITE:
            return chess.square(col, 7 - row)
        return chess.square(7 - col, row)

    def draw_board(self) -> None:
        self.canvas.delete("all")
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.square_size = max(1, min((width - 2 * self.margin) // 8, (height - 2 * self.margin) // 8))
        size = self.square_size
        self.origin_x = (width - 8 * size) // 2
        self.origin_y = (height - 8 * size) // 2
        legal_targets = ({move.to_square for move in self.game.possible_moves(self.selected)}
                         if self.selected is not None else set())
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
                    mx, my = x + size / 2, y + size / 2
                    if piece:
                        self.canvas.create_oval(mx - radius, my - radius, mx + radius, my + radius, outline="#526d52", width=3)
                    else:
                        self.canvas.create_oval(mx - radius, my - radius, mx + radius, my + radius, fill="#526d52", outline="")
                if piece:
                    self.canvas.create_text(x + size / 2, y + size / 2, text=piece.unicode_symbol(), fill="#202c29",
                                            font=(self.piece_font, max(8, int(size * 0.59))))
        for col in range(8):
            file_name = chess.FILE_NAMES[chess.square_file(self.square_at(col, 7))]
            self.canvas.create_text(self.origin_x + (col + 0.5) * size, self.origin_y + 8 * size + 12, text=file_name,
                                    fill=MUTED, font=(UI_FONT, 10))
        for row in range(8):
            rank = chess.square_rank(self.square_at(0, row)) + 1
            self.canvas.create_text(self.origin_x - 12, self.origin_y + (row + 0.5) * size, text=str(rank),
                                    fill=MUTED, font=(UI_FONT, 10))

    def refresh(self) -> None:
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

    # ---------- moves ----------
    def click_board(self, event: tk.Event) -> None:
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
        before = self.game.play(move)
        self.last_move = move
        self.selected = None
        self.refresh()
        self.request_comment(before, move)
        self.request_engine_move()

    def choose_promotion(self, moves: list[chess.Move]) -> chess.Move | None:
        dialog = tk.Toplevel(self.root)
        dialog.title("Promotion du pion")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)
        selection = []
        tk.Label(dialog, text="Choisissez la pièce de promotion", padx=20, pady=12).pack()
        for piece_type, label in ((chess.QUEEN, "Dame"), (chess.ROOK, "Tour"), (chess.BISHOP, "Fou"), (chess.KNIGHT, "Cavalier")):
            chosen = next(move for move in moves if move.promotion == piece_type)

            def finish(move: chess.Move = chosen) -> None:
                selection.append(move)
                dialog.destroy()
            ttk.Button(dialog, text=label, command=finish).pack(fill="x", padx=20, pady=4)
        ttk.Button(dialog, text="Annuler", command=dialog.destroy).pack(fill="x", padx=20, pady=10)
        self.root.wait_window(dialog)
        return selection[0] if selection else None

    def new_game(self) -> None:
        if self.future is not None:
            return
        self.game = Game(chess.WHITE if self.color.get() == "Blancs" else chess.BLACK)
        self.game_id = object()
        self.comment_seq += 1           # drop comments still waiting for the old game
        self.last_comment = ""
        self.play_level = self.level.get()
        self.selected = None
        self.last_move = None
        self.claimed_draw = False
        self.engine_error = False
        self.retry_button.grid_remove()
        self.say_info("Nouvelle partie.")
        self.refresh()
        self.request_engine_move()

    def claim_draw(self) -> None:
        if self.game.human_turn and self.future is None and self.game.board.can_claim_draw() and not self.game.outcome():
            self.claimed_draw = True
            self.refresh()

    def request_engine_move(self) -> None:
        if self.future is not None or self.game.human_turn or self.game.outcome() or self.claimed_draw or self.closed:
            return
        self.future = self.executor.submit(self.engine.best_move, self.game.board.copy(stack=True), self.play_level, self.game_id)
        self.refresh()
        self.root.after(70, self.poll_engine)

    def poll_engine(self) -> None:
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

    def retry_engine(self) -> None:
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

    # ---------- Chessmate (LLM) ----------
    def prepare_llm(self) -> None:
        names = []
        try:
            for role, obj in (("commentateur", self.commentator), ("conversation", self.chat)):
                if obj is None:
                    continue
                obj.llm.check_model()
                obj.llm.warmup()
                names.append(f"{role} : {obj.llm.model}")
            self.llm_ready = True
            self.llm_queue.put(("info", "Prêt. " + " · ".join(names)))
        except LlmError as e:
            self.llm_queue.put(("info", f"Chessmate ne peut pas parler : {e}"))

    def request_comment(self, before: chess.Board, move: chess.Move) -> None:
        if not self.commentator:
            return
        self.comment_seq += 1
        seq, chessmate_color = self.comment_seq, not self.game.human_color
        self.llm_executor.submit(self.comment_job, seq, before, move, chessmate_color)

    def comment_job(self, seq: int, before: chess.Board, move: chess.Move,
                    chessmate_color: chess.Color) -> None:
        if seq != self.comment_seq or not self.llm_ready:
            return                       # a newer move or a new game: this comment is outdated
        t0 = time.monotonic()
        self.llm_queue.put(("start", f"Sur {before.san(move)} : "))
        parts, first = [], None
        try:
            for piece in self.commentator.comment(before, move, chessmate_color):
                first = first or time.monotonic()
                parts.append(piece)
                self.llm_queue.put(("piece", piece))
        except Exception as e:  # noqa: BLE001 - LLM or Stockfish analysis: show it instead of failing silently
            source = "du LLM" if isinstance(e, LlmError) else "de l'analyse"
            self.llm_queue.put(("info", f"Erreur {source} : {e}"))
            return
        self.last_comment = "".join(parts).strip()
        end = time.monotonic()
        self.llm_queue.put(("end", f"1er mot {(first or end) - t0:.2f} s, commentaire {end - t0:.2f} s"))

    def ask(self) -> None:
        question = self.question.get().strip()
        if not question or not self.chat:
            return
        self.question.set("")
        if not self.llm_ready:
            self.say_info("Chessmate n'est pas encore prêt.")
            return
        board, color = self.game.board.copy(stack=True), not self.game.human_color
        self.llm_queue.put(("you", question))
        self.llm_executor.submit(self.ask_job, question, board, color, self.last_comment)

    def ask_job(self, question: str, board: chess.Board, color: chess.Color, last_comment: str) -> None:
        t0 = time.monotonic()
        self.llm_queue.put(("start", ""))
        try:
            for piece in self.chat.ask(question, board, color, last_comment):
                self.llm_queue.put(("piece", piece))
        except LlmError as e:
            self.llm_queue.put(("info", f"Erreur du LLM : {e}"))
            return
        self.llm_queue.put(("end", f"réponse {time.monotonic() - t0:.2f} s"))

    def say_info(self, text: str) -> None:
        self.llm_queue.put(("info", text))

    def drain_llm_queue(self) -> None:
        if self.closed:
            return
        try:
            while True:
                kind, text = self.llm_queue.get_nowait()
                self.write_talk(kind, text)
        except queue.Empty:
            pass
        self.root.after(50, self.drain_llm_queue)

    def write_talk(self, kind: str, text: str) -> None:
        t = self.talk_text
        t.configure(state="normal")
        if kind == "start":
            t.insert("end", "\nChessmate : ", "bot")
            t.insert("end", text, "info")
            print(f"\nChessmate : {text}", end="", flush=True)
        elif kind == "piece":
            t.insert("end", text)
            print(text, end="", flush=True)
        elif kind == "end":
            t.insert("end", f"  ({text})", "info")
            print(f"   ({text})", flush=True)
        elif kind == "you":
            t.insert("end", "\nVous : ", "you")
            t.insert("end", text)
            print(f"\nVous : {text}", flush=True)
        else:
            t.insert("end", f"\n[{text}]", "info")
            print(f"[info] {text}", flush=True)
        t.see("end")
        t.configure(state="disabled")

    def close(self) -> None:
        self.closed = True
        self.root.destroy()
        self.llm_executor.shutdown(wait=False, cancel_futures=True)
        self.executor.shutdown(wait=True, cancel_futures=True)
        self.engine.close()
