"""Tkinter game against Chessmate: moves by Stockfish, words by the LLM (partner.py, via Ollama).

The board, side panel and move handling come from the team's prototype (branch `motor`,
CHESSMATE/chessmate.py, GPL-3.0-or-later). Added: the "Chessmate" panel under the board, where
Chessmate talks when it wants (after a move, on its own move, after a silence) and answers questions,
typed or spoken with the push-to-talk button (voice.py: robot microphone + Whisper).
LLM calls run in a background thread and send their text to the window through a queue.
"""
from __future__ import annotations

import queue
import random
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from tkinter import font, messagebox, ttk

import chess

from chess_game.game import LEVELS, Game, StockfishEngine, find_stockfish
from chess_game.clock import CONTROLS, DEFAULT_CONTROL, ChessClock, clock_text, clock_words
from chess_game.partner import (Partner, TalkPolicy, speak_after_own_move, speak_after_player_move,
                                time_out_words)
from chess_game.voice import PushToTalk, make_source, make_transcriber, seconds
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
RECORDING = "#d9776f"
UI_FONT = "DejaVu Sans"            # installed by default on Ubuntu (fonts-dejavu-core)
UI_FONT_MONO = "DejaVu Sans Mono"  # same package, fixed width for the move history


class ChessApp:
    def __init__(self, root: tk.Tk, engine: StockfishEngine, partner: Partner | None = None,
                 policy: TalkPolicy | None = None, level: str = "Débutant", clock: str = DEFAULT_CONTROL,
                 move_delay_s: float = 5.0, voice: dict | None = None) -> None:
        self.root = root
        self.engine = engine
        self.partner = partner              # None = Chessmate does not talk
        self.policy = policy or TalkPolicy()
        self.rng = random.Random()
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.llm_executor = ThreadPoolExecutor(max_workers=1)
        self.llm_queue: queue.Queue[tuple[str, str]] = queue.Queue()     # (kind, text), see write_talk()
        self.llm_ready = False
        self.pending = 0                    # LLM jobs queued or running
        self.turn_seq = 0                   # +1 at every move of the player and every new game
        self.last_spoke = float("-inf")     # time.monotonic() when Chessmate last finished talking
        self.last_activity = time.monotonic()
        self.idle_after = self.policy.idle_delay(self.rng)
        self.idle_asked = False
        self.turn_started = time.monotonic()    # when it became the player's turn
        self.move_delay_s = move_delay_s        # Chessmate waits about this long before playing
        self.engine_started = 0.0
        self.future: Future[chess.Move] | None = None      # Stockfish's move being computed
        self.closed = False
        # push-to-talk: voice = [voice] of chess_config.toml + "asr" (Whisper settings), None = no button
        self.voice = voice if partner and voice and voice.get("source") in ("robot", "local") else None
        self.voice_executor = ThreadPoolExecutor(max_workers=1)    # Whisper: loading, then transcriptions
        self.ptt: PushToTalk | None = None
        self.transcriber = None
        self.voice_ready = False
        self.recording = False
        self.transcribing = False
        self.game = Game()
        self.game_id = object()
        self.selected: chess.Square | None = None
        self.last_move: chess.Move | None = None
        self.engine_error = False
        self.claimed_draw = False
        self.time_loser: chess.Color | None = None     # who ran out of time
        self.control = tk.StringVar(value=clock if clock in CONTROLS else DEFAULT_CONTROL)
        self.clock: ChessClock | None = ChessClock.from_control(self.control.get())
        self.status = tk.StringVar(value="À vous de jouer.")
        self.color = tk.StringVar(value="Blancs")
        self.level = tk.StringVar(value=level if level in LEVELS else "Débutant")
        self.play_level = self.level.get()
        self.square_size = 60
        self.margin = 24
        self.root.title("CHESSMATE | Jouer contre Chessmate")
        self.root.configure(bg=BG)
        self.root.minsize(770, 760)
        self.root.geometry("960x860")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        families = {name.casefold(): name for name in font.families(root)}
        self.piece_font = next((families[name] for name in ("dejavu sans", "noto sans symbols 2") if name in families), "TkDefaultFont")
        if self.partner:
            self.partner.level = self.play_level
            self.partner.clock = self.clock_sentence
            self.partner.debug = lambda text: self.llm_queue.put(("debug", text))
        self.build_ui()
        self.refresh()
        self.root.after(50, self.drain_llm_queue)
        self.root.after(100, self.tick)
        if self.partner:
            self.llm_executor.submit(self.prepare_llm)
            self.root.after(1000, self.check_idle)
        if self.voice:
            self.voice_executor.submit(self.prepare_voice)
        else:
            self.say_info("Chessmate ne parle pas (--no-llm).")

    # ---------- interface ----------
    def build_ui(self) -> None:
        frame = tk.Frame(self.root, bg=BG, padx=24, pady=16)
        frame.pack(fill="both", expand=True)
        header = tk.Frame(frame, bg=BG)
        header.pack(fill="x", pady=(0, 12))
        clocks = tk.Frame(header, bg=BG)            # the two clocks, top right
        clocks.pack(side="right", anchor="n")
        self.bot_clock = tk.Label(clocks, font=(UI_FONT_MONO, 16, "bold"), width=17, anchor="e", padx=8, pady=2)
        self.bot_clock.pack(anchor="e", pady=(0, 4))
        self.you_clock = tk.Label(clocks, font=(UI_FONT_MONO, 16, "bold"), width=17, anchor="e", padx=8, pady=2)
        self.you_clock.pack(anchor="e")
        tk.Label(header, text="CHESSMATE", font=(UI_FONT, 23, "bold"), fg=TEXT, bg=BG).pack(anchor="w")
        tk.Label(header, text="Une partie d'échecs avec Chessmate", font=(UI_FONT, 11),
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
        self.sidebar.rowconfigure(12, weight=1)
        self.status_label = tk.Label(self.sidebar, textvariable=self.status, fg=TEXT, bg=PANEL,
                                     font=(UI_FONT, 15, "bold"), wraplength=225, justify="left", anchor="w")
        self.status_label.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        tk.Label(self.sidebar, text=f"Moteur de jeu : {self.engine.name}", fg=MUTED, bg=PANEL, font=(UI_FONT, 10), wraplength=220,
                 justify="left").grid(row=1, column=0, sticky="w", pady=(0, 14))
        tk.Label(self.sidebar, text="Votre couleur", fg=TEXT, bg=PANEL, font=(UI_FONT, 10, "bold")).grid(row=2, column=0, sticky="w")
        self.color_box = ttk.Combobox(self.sidebar, state="readonly", textvariable=self.color, values=("Blancs", "Noirs"))
        self.color_box.grid(row=3, column=0, sticky="ew", pady=(4, 8))
        tk.Label(self.sidebar, text="Difficulté", fg=TEXT, bg=PANEL, font=(UI_FONT, 10, "bold")).grid(row=4, column=0, sticky="w")
        self.level_box = ttk.Combobox(self.sidebar, state="readonly", textvariable=self.level, values=tuple(LEVELS))
        self.level_box.grid(row=5, column=0, sticky="ew", pady=(4, 8))
        tk.Label(self.sidebar, text="Cadence", fg=TEXT, bg=PANEL, font=(UI_FONT, 10, "bold")).grid(row=6, column=0, sticky="w")
        self.control_box = ttk.Combobox(self.sidebar, state="readonly", textvariable=self.control, values=tuple(CONTROLS))
        self.control_box.grid(row=7, column=0, sticky="ew", pady=(4, 12))
        self.new_button = tk.Button(self.sidebar, text="Nouvelle partie", bg=ACCENT, fg=BG, activebackground="#c9dfc6",
                                    relief="flat", font=(UI_FONT, 11, "bold"), pady=8, command=self.new_game)
        self.new_button.grid(row=8, column=0, sticky="ew", pady=(0, 10))
        self.draw_button = ttk.Button(self.sidebar, text="Réclamer la nulle", command=self.claim_draw, state="disabled")
        self.draw_button.grid(row=9, column=0, sticky="ew", pady=(0, 10))
        self.retry_button = ttk.Button(self.sidebar, text="Réessayer le moteur", command=self.retry_engine)
        self.retry_button.grid(row=10, column=0, sticky="ew", pady=(0, 10))
        self.retry_button.grid_remove()
        tk.Label(self.sidebar, text="Historique des coups", bg=PANEL, fg=TEXT, font=(UI_FONT, 10, "bold")).grid(row=11, column=0, sticky="w", pady=(2, 6))
        history_frame = tk.Frame(self.sidebar, bg=PANEL)
        history_frame.grid(row=12, column=0, sticky="nsew")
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
        if self.voice:
            self.talk_button = tk.Button(talk, bg=PANEL, fg=TEXT, activebackground=RECORDING, relief="flat",
                                         font=(UI_FONT, 11, "bold"), pady=6, cursor="hand2")
            self.talk_button.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))
            self.talk_button.bind("<ButtonPress-1>", lambda _e: self.voice_press())
            self.talk_button.bind("<ButtonRelease-1>", lambda _e: self.voice_release())
            self.update_talk_button()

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
        ongoing = not self.game_over()
        if not ongoing and self.clock:
            self.clock.stop(time.monotonic())
        claimable = ongoing and self.game.human_turn and self.future is None and self.game.board.can_claim_draw()
        self.draw_button.config(state="normal" if claimable else "disabled")
        self.new_button.config(state="disabled" if self.future is not None else "normal")
        if self.time_loser is not None:
            self.status.set("Temps écoulé : " + ("Chessmate a gagné." if self.time_loser == self.game.human_color
                                                 else "vous avez gagné !"))
        elif self.claimed_draw:
            self.status.set("Partie nulle réclamée.")
        elif self.game.outcome() is not None:
            outcome = self.game.outcome()
            if outcome.winner is None:
                self.status.set("Partie nulle.")
            else:
                self.status.set("Vous avez gagné !" if outcome.winner == self.game.human_color else "Chessmate a gagné.")
        elif self.engine_error:
            self.status.set("Erreur du moteur. Réessayez ou relancez le jeu.")
        elif self.future is not None:
            self.status.set("Chessmate réfléchit…")
        elif self.game.human_turn:
            self.status.set("À vous de jouer !" if not self.game.board.is_check() else "À vous de jouer — échec !")
        else:
            self.status.set("Tour de Chessmate.")

    # ---------- moves ----------
    def click_board(self, event: tk.Event) -> None:
        if self.future is not None or not self.game.human_turn or self.game_over() or self.engine_error:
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
        if self.clock:
            self.clock.moved(self.game.human_color, time.monotonic())
        self.last_move = move
        self.selected = None
        self.refresh()
        self.on_player_move(before, move)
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
        self.turn_seq += 1              # drop remarks still waiting for the old game
        self.player_active()
        if self.partner:
            self.submit(self.partner.reset)     # in the LLM thread, after any job still running
        self.play_level = self.level.get()
        self.clock = ChessClock.from_control(self.control.get())
        self.time_loser = None
        self.turn_started = time.monotonic()
        if self.partner:
            self.partner.level = self.play_level      # the tone follows the level
        self.selected = None
        self.last_move = None
        self.claimed_draw = False
        self.engine_error = False
        self.retry_button.grid_remove()
        self.say_info("Nouvelle partie.")
        self.refresh()
        self.request_engine_move()

    def claim_draw(self) -> None:
        if self.game.human_turn and self.future is None and self.game.board.can_claim_draw() and not self.game_over():
            self.claimed_draw = True
            self.refresh()

    def request_engine_move(self) -> None:
        if self.future is not None or self.game.human_turn or self.game_over() or self.closed:
            return
        self.engine_started = time.monotonic()
        self.future = self.executor.submit(self.engine.best_move, self.game.board.copy(stack=True), self.play_level, self.game_id)
        self.refresh()
        self.root.after(70, self.poll_engine)

    def poll_engine(self) -> None:
        if self.closed or self.future is None:
            return
        if not self.future.done() or time.monotonic() - self.engine_started < self.move_delay():
            self.root.after(70, self.poll_engine)
            return
        future = self.future
        self.future = None
        if self.time_loser is not None:
            self.refresh()
            return                          # the game ended on time while Chessmate was thinking
        try:
            move = future.result()
            before = self.game.play(move)
            if self.clock:
                self.clock.moved(not self.game.human_color, time.monotonic())
            self.last_move = move
            self.turn_started = time.monotonic()
            self.on_own_move(before, move)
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

    def game_over(self) -> bool:
        return self.game.outcome() is not None or self.claimed_draw or self.time_loser is not None

    def move_delay(self) -> float:
        if self.clock is None:
            return self.move_delay_s
        # with a short time control, a fixed 5 s per move would lose on time: keep to 1/30 of what is left
        return min(self.move_delay_s, self.clock.left(not self.game.human_color, time.monotonic()) / 30)

    # ---------- clocks ----------
    def tick(self) -> None:
        if self.closed:
            return
        now = time.monotonic()
        me, bot = self.game.human_color, not self.game.human_color
        for label, color, name in ((self.you_clock, me, "Vous"), (self.bot_clock, bot, "Chessmate")):
            shown = clock_text(self.clock.left(color, now)) if self.clock else "—"
            active = self.clock is not None and self.clock.running == color
            low = self.clock is not None and self.clock.left(color, now) < 30
            label.config(text=f"{name}  {shown}", bg=ACCENT if active else PANEL,
                         fg=("#8b1e1e" if low else BG) if active else (TEXT if not low else "#e08080"))
        if self.clock and self.time_loser is None and not self.game_over():
            loser = self.clock.flagged(now)
            if loser is not None:
                self.time_loser = loser
                self.clock.stop(now)
                self.selected = None
                self.refresh()
                if self.partner and self.llm_ready:
                    self.turn_seq += 1
                    self.submit(self.time_out_job, self.turn_seq, self.game.board.copy(stack=True), loser,
                                not self.game.human_color)
        self.root.after(100, self.tick)

    def clock_sentence(self) -> str:
        if self.clock is None:
            return ""
        now = time.monotonic()
        me, player = not self.game.human_color, self.game.human_color
        return (f"Pendule : il te reste {clock_words(self.clock.left(me, now))}, "
                f"il reste {clock_words(self.clock.left(player, now))} au joueur.")

    def time_out_job(self, seq: int, board: chess.Board, loser: chess.Color, color: chess.Color) -> None:
        if seq == self.turn_seq:
            self.speak(self.partner.time_out(board, loser, color))

    # ---------- Chessmate (LLM) ----------
    # All LLM jobs run one after another in llm_executor; their text reaches the window through llm_queue.
    # turn_seq changes at every move of the player and every new game, so a remark that comes too late is dropped.
    def prepare_llm(self) -> None:
        try:
            self.partner.llm.check_model()
            self.partner.llm.warmup()
            self.llm_ready = True
            self.llm_queue.put(("info", f"Chessmate est prêt ({self.partner.llm.model}, mode {self.partner.mode})."))
        except LlmError as e:
            self.llm_queue.put(("info", f"Chessmate ne peut pas parler : {e}"))

    def submit(self, job: Callable[..., None], *args: object) -> None:
        self.pending += 1

        def run() -> None:
            try:
                job(*args)
            except Exception as e:  # noqa: BLE001 - show any LLM or analysis failure instead of losing it
                self.llm_queue.put(("info", f"Erreur : {e}"))
            finally:
                self.pending -= 1
        self.llm_executor.submit(run)

    def player_active(self) -> None:
        self.last_activity = time.monotonic()
        self.idle_asked = False
        self.idle_after = self.policy.idle_delay(self.rng)

    def on_player_move(self, before: chess.Board, move: chess.Move) -> None:
        self.turn_seq += 1
        self.player_active()
        if self.partner:
            self.submit(self.player_move_job, self.turn_seq, before, move, not self.game.human_color)

    def player_move_job(self, seq: int, before: chess.Board, move: chess.Move, color: chess.Color) -> None:
        if seq != self.turn_seq or not self.llm_ready:
            return
        try:
            quality, facts = self.partner.analyse(before, move)
        except Exception as e:  # noqa: BLE001 - Stockfish analysis failed: Chessmate can still talk without it
            self.llm_queue.put(("info", f"Erreur de l'analyse : {e}"))
            quality, facts = None, ""
        since = time.monotonic() - self.last_spoke
        if not speak_after_player_move(self.policy, before, move, quality, since, self.rng):
            self.llm_queue.put(("debug", f"se tait après votre coup ({quality or 'qualité inconnue'})"))
            return
        self.speak(self.partner.player_move(before, move, color, quality, facts))

    def on_own_move(self, before: chess.Board, move: chess.Move) -> None:
        if self.partner:
            self.submit(self.own_move_job, self.turn_seq, before, move, not self.game.human_color)

    def own_move_job(self, seq: int, before: chess.Board, move: chess.Move, color: chess.Color) -> None:
        if seq != self.turn_seq or not self.llm_ready:
            return
        since = time.monotonic() - self.last_spoke
        if speak_after_own_move(self.policy, before, move, since, self.rng):    # rarely, or when it ends the game
            self.speak(self.partner.own_move(before, move, color))

    def check_idle(self) -> None:
        if self.closed:
            return
        quiet = time.monotonic() - max(self.last_activity, self.last_spoke, self.turn_started)
        if (self.partner and self.llm_ready and not self.idle_asked and self.pending == 0 and self.future is None
                and self.game.human_turn and not self.game_over() and quiet >= self.idle_after):
            self.idle_asked = True        # once per silence: the next one waits for the player to do something
            if self.rng.random() < self.policy.idle_chance:
                board = self.game.board.copy(stack=True)
                self.submit(self.idle_job, self.turn_seq, board, not self.game.human_color, quiet)
            else:
                self.llm_queue.put(("debug", "laisse le joueur réfléchir en silence"))
        self.root.after(1000, self.check_idle)

    def idle_job(self, seq: int, board: chess.Board, color: chess.Color, quiet: float) -> None:
        if seq == self.turn_seq:
            self.speak(self.partner.start_topic(board, color, quiet))

    def ask(self) -> None:
        question = self.question.get().strip()
        self.question.set("")
        self.ask_text(question)

    def ask_text(self, question: str) -> None:
        if not question or not self.partner:
            return
        if not self.llm_ready:
            self.say_info("Chessmate n'est pas encore prêt.")
            return
        self.player_active()
        board, color = self.game.board.copy(stack=True), not self.game.human_color
        self.llm_queue.put(("you", question))
        status = time_out_words(self.time_loser, color) if self.time_loser is not None else ""
        self.submit(self.ask_job, question, board, color, status)

    def ask_job(self, question: str, board: chess.Board, color: chess.Color, status: str) -> None:
        self.speak(self.partner.ask(question, board, color, status))

    # ---------- push-to-talk ----------
    # The microphone stream runs in PushToTalk's thread; Whisper runs in voice_executor;
    # what was heard comes back through llm_queue as ("heard", text) and is asked like a typed question.
    def mic_name(self) -> str:
        return "micro du robot" if self.voice["source"] == "robot" else "micro du PC"

    def prepare_voice(self) -> None:
        log = lambda text: self.llm_queue.put(("info", text))     # noqa: E731
        try:
            source = make_source(self.voice, log)
            self.ptt = PushToTalk(source, max_s=float(self.voice["max_press_s"]), log=log)
            self.ptt.start()
            log(f"Chargement de Whisper ({self.voice['asr']['model']}) ...")
            self.transcriber = make_transcriber(self.voice["asr"], log)
            self.voice_ready = True
            log(f"Micro prêt : {source.describe()}. Maintenez le bouton pour parler.")
        except Exception as e:  # noqa: BLE001 - no voice, but the game and the typed questions still work
            log(f"Micro indisponible : {e}")
        self.llm_queue.put(("voice", ""))

    def update_talk_button(self) -> None:
        b = self.talk_button
        if self.recording:
            b.config(text="Je vous écoute… relâchez pour envoyer", bg=RECORDING, fg=BG)
        elif self.transcribing:
            b.config(text="Transcription…", bg=PANEL, fg=MUTED)
        elif self.voice_ready:
            b.config(text=f"Maintenir pour parler ({self.mic_name()})", bg=ACCENT, fg=BG)
        else:
            b.config(text=f"Micro en préparation ({self.mic_name()})…", bg=PANEL, fg=MUTED)

    def voice_press(self) -> None:
        if self.recording or self.closed:
            return
        if not self.voice_ready:
            self.say_info("Le micro n'est pas prêt.")
            return
        if self.transcribing:
            self.say_info("Attendez la fin de la transcription.")
            return
        if not self.ptt.connected():
            self.say_info("Le micro du robot n'envoie rien : lancez robot/mic_streamer.py sur le robot."
                          if self.voice["source"] == "robot" else "Le micro du PC n'envoie rien.")
            return
        self.recording = True
        self.player_active()
        self.ptt.press()
        self.update_talk_button()

    def voice_release(self) -> None:
        if not self.recording:
            return
        self.recording = False
        pcm = self.ptt.release()
        if seconds(pcm) < float(self.voice["min_press_s"]):
            self.say_info("Trop court : maintenez le bouton pendant que vous parlez.")
        else:
            self.transcribing = True
            self.voice_executor.submit(self.transcribe_job, pcm)
        self.update_talk_button()

    def transcribe_job(self, pcm: bytes) -> None:
        try:
            text, confidence, spent = self.transcriber.transcribe(pcm)
            self.llm_queue.put(("debug", f"a entendu {seconds(pcm):.1f} s de parole "
                                         f"(Whisper {spent:.2f} s, confiance {confidence:.2f})"))
            if text:
                self.llm_queue.put(("heard", text))
            else:
                self.llm_queue.put(("info", "Je n'ai rien compris, réessayez."))
        except Exception as e:  # noqa: BLE001
            self.llm_queue.put(("info", f"Erreur de Whisper : {e}"))
        finally:
            self.transcribing = False
            self.llm_queue.put(("voice", ""))

    def speak(self, pieces: Iterator[str]) -> None:
        t0 = time.monotonic()
        first = None
        try:
            for piece in pieces:
                if first is None:
                    first = time.monotonic()
                    self.llm_queue.put(("start", ""))
                self.llm_queue.put(("piece", piece))
        except LlmError as e:
            self.llm_queue.put(("info", f"Erreur du LLM : {e}"))
            return
        finally:
            self.last_spoke = time.monotonic()
        if first is not None:
            end = time.monotonic()
            self.llm_queue.put(("end", f"1er mot {first - t0:.2f} s, réponse {end - t0:.2f} s"))

    def say_info(self, text: str) -> None:
        self.llm_queue.put(("info", text))

    def drain_llm_queue(self) -> None:
        if self.closed:
            return
        try:
            while True:
                kind, text = self.llm_queue.get_nowait()
                if kind == "heard":
                    self.ask_text(text)
                elif kind == "voice":
                    if self.voice:
                        self.update_talk_button()
                else:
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
        elif kind == "debug":                   # terminal only: why Chessmate stayed quiet
            print(f"[Chessmate {text}]", flush=True)
            t.configure(state="disabled")
            return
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
        self.voice_executor.shutdown(wait=False, cancel_futures=True)
        if self.ptt:
            self.ptt.close()
        self.executor.shutdown(wait=True, cancel_futures=True)
        self.engine.close()
