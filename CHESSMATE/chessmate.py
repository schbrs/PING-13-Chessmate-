"""CHESSMATE – Premier prototype de jeu contre Stockfish.

Le gestionnaire Game et la classe StockfishEngine restent indépendants de
Tkinter pour faciliter une future connexion avec la vision et ROS 2.

Modes :
    python chessmate.py                          le prototype PING 13, comme avant
    python chessmate.py --llm [--model ...]      + analyse des coups et commentaires du LLM
                                                 (Ollama, sans ROS ; voir docs/tests/GAME_TEST_PC_WINDOWS.md)
"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import os
import queue
import re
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


# ---------------------------------------------------------------------------
# Mode --llm : analyse des coups (chessmate_game) + conversation (chessmate_llm), sans ROS
# ---------------------------------------------------------------------------
REPO_DIR = APP_DIR.parent
ROS_SRC = REPO_DIR / "ros2_ws" / "src"
DEFAULT_PARAMS = ROS_SRC / "chessmate_llm" / "config" / "llm_params.yaml"


def enable_llm_imports():
    """Rend importables chessmate_game et chessmate_llm du dépôt, sans installation ni ROS."""
    for package in ("chessmate_game", "chessmate_llm"):
        folder = ROS_SRC / package
        if not (folder / package).is_dir():
            raise FileNotFoundError(f"Paquet {package} introuvable dans {ROS_SRC}")
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    sys.dont_write_bytecode = True          # pas de __pycache__ dans les paquets ROS


def _yaml_scalar(text):
    text = text.strip()
    if text[:1] in ('"', "'"):
        end = text.find(text[0], 1)
        return text[1:end] if end > 0 else text[1:]
    text = text.split(" #")[0].strip()
    if text.lower() in ("true", "false"):
        return text.lower() == "true"
    for cast in (int, float):
        try:
            return cast(text)
        except ValueError:
            pass
    return text


def read_llm_params(path):
    """Lecteur minimal de llm_params.yaml (valeurs simples et bloc « | »), sans PyYAML."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    params, i = {}, 0
    while i < len(lines):
        match = re.match(r"^(\s+)(\w+):\s*(.*)$", lines[i])
        i += 1
        if not match or match.group(2) == "ros__parameters":
            continue
        indent, key, value = len(match.group(1)), match.group(2), match.group(3)
        if value.strip().startswith("|"):
            block = []
            while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > indent):
                block.append(lines[i])
                i += 1
            margin = min((len(l) - len(l.lstrip()) for l in block if l.strip()), default=0)
            params[key] = "\n".join(l[margin:] for l in block).strip() + "\n"
        elif value.strip():
            params[key] = _yaml_scalar(value)
    return params


class LlmBridge:
    """Pont sans ROS (Windows) : mêmes méthodes que RosBridge (Alienware).

    Les réponses arrivent dans `inbox` (file lue par la fenêtre) : tkinter reste dans le thread principal.
    """

    def __init__(self, inbox, host, model, params, timeout=120.0, cooldown=None):
        from chessmate_llm.chat_session import ChatSession
        from chessmate_llm.ollama_client import OllamaClient
        think = str(params.get("think", "auto")).lower()
        self.client = OllamaClient(
            host, model, timeout=timeout, keep_alive=params.get("keep_alive", "30m"),
            options={"temperature": float(params.get("temperature", 0.3)),
                     "num_predict": int(params.get("num_predict", 120))},
            think=None if think == "auto" else think == "true",
        )
        self.inbox = inbox
        self.session = ChatSession(
            self.client, params.get("system_prompt", "Tu es Chessmate. Réponds en français."),
            max_history_turns=params.get("max_history_turns", 6),
            max_event_turns=params.get("max_event_turns", 2),
            history_timeout_s=params.get("history_timeout_s", 300.0),
            comment_cooldown_s=cooldown if cooldown is not None else params.get("comment_cooldown_s", 20.0),
            error_reply=params.get("error_reply", ""),
            on_reply=lambda text, dt, kind: inbox.put(("reply", text, dt, kind)),
            log=self.log,
        )
        self.session.start(warmup=True)

    def log(self, level, message):
        print(f"[LLM {level}] {message}", flush=True)
        if level != "info":
            self.inbox.put(("log", f"[{level}] {message}"))

    def send_context(self, text):
        self.session.set_context(text)

    def send_event(self, text, priority, fixed=False):
        return self.session.on_event(text, priority, fixed)

    def send_user_text(self, text):
        self.session.on_user_text(text)

    def announce(self, text):
        """Phrase fixe du robot (son propre coup) : affichée telle quelle, sans LLM ni historique."""
        self.inbox.put(("reply", text, 0.0, "fixed"))

    def reset(self):
        self.session.reset_history()

    def close(self):
        self.session.stop()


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
    def __init__(self, root, engine, bridge=None, inbox=None, analysis_time=0.3):
        self.root = root
        self.engine = engine
        # Mode --llm : bridge (LlmBridge) + inbox (réponses du LLM). Sans eux, le prototype est inchangé.
        self.bridge = bridge
        self.inbox = inbox
        self.analysis_time = analysis_time
        self.future_kind = None              # "engine" (coup du robot) ou "analysis" (coup du joueur)
        self.evaluation = None               # dernière Evaluation (point de vue des blancs)
        self.eval_fen = None                 # position de self.evaluation
        self.last_sentences = []             # derniers coups décrits en français, pour le contexte
        self.player_quality = None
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
        self.root.title("CHESSMATE | Jouer contre Stockfish" + (" + LLM" if bridge else ""))
        self.root.configure(bg=BG)
        self.root.minsize(1130 if bridge else 770, 630)
        self.root.geometry("1300x710" if bridge else "940x710")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        families = {name.casefold(): name for name in font.families(root)}
        self.piece_font = next((families[name] for name in ("dejavu sans", "segoe ui symbol", "arial unicode ms", "noto sans symbols 2") if name in families), "TkDefaultFont")
        self.build_ui()
        if self.bridge:
            self.build_llm_panel()
            self.publish_context()
            self.root.after(100, self.poll_inbox)
        self.refresh()

    def build_ui(self):
        frame = tk.Frame(self.root, bg=BG, padx=24, pady=20)
        frame.pack(fill="both", expand=True)
        header = tk.Frame(frame, bg=BG)
        header.pack(fill="x", pady=(0, 18))
        tk.Label(header, text="CHESSMATE", font=("Segoe UI", 23, "bold"), fg=TEXT, bg=BG).pack(anchor="w")
        tk.Label(header, text="Jouer contre Stockfish", font=("Segoe UI", 11), fg=MUTED, bg=BG).pack(anchor="w")
        main = self.main_frame = tk.Frame(frame, bg=BG)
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

    # ---------- panneau LLM (mode --llm) ----------
    def build_llm_panel(self):
        panel = tk.Frame(self.main_frame, bg=PANEL, width=340, padx=14, pady=14)
        panel.grid(row=0, column=2, sticky="nsew", padx=(18, 0))
        panel.grid_propagate(False)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(4, weight=1)
        tk.Label(panel, text=f"Chessmate · {self.bridge.client.model}", fg=TEXT, bg=PANEL,
                 font=("Segoe UI", 12, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
        self.eval_text = tk.StringVar(value="Évaluation : —")
        tk.Label(panel, textvariable=self.eval_text, fg=MUTED, bg=PANEL,
                 font=("Segoe UI", 9)).grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 2))
        self.eval_bar = tk.Canvas(panel, height=14, bg=DARK, highlightthickness=0)
        self.eval_bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        self.eval_bar.bind("<Configure>", lambda _event: self.draw_eval_bar())
        tk.Label(panel, text="Journal", fg=TEXT, bg=PANEL,
                 font=("Segoe UI", 10, "bold")).grid(row=3, column=0, columnspan=2, sticky="w")
        log_frame = tk.Frame(panel, bg=PANEL)
        log_frame.grid(row=4, column=0, columnspan=2, sticky="nsew", pady=(4, 8))
        scrollbar = ttk.Scrollbar(log_frame)
        scrollbar.pack(side="right", fill="y")
        self.log_box = tk.Text(log_frame, bg=BG, fg=TEXT, relief="flat", wrap="word", height=10,
                               font=("Segoe UI", 9), yscrollcommand=scrollbar.set, state="disabled")
        self.log_box.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.log_box.yview)
        for tag, color in (("robot", "#f4d893"), ("you", ACCENT), ("info", MUTED), ("event", "#e9a26b")):
            self.log_box.tag_configure(tag, foreground=color)
        tk.Label(panel, text="Parler au robot (texte) :", fg=MUTED, bg=PANEL,
                 font=("Segoe UI", 9)).grid(row=5, column=0, columnspan=2, sticky="w")
        self.user_entry = ttk.Entry(panel)
        self.user_entry.grid(row=6, column=0, sticky="ew", pady=(2, 0))
        self.user_entry.bind("<Return>", lambda _event: self.send_user_text())
        ttk.Button(panel, text="Envoyer", command=self.send_user_text).grid(row=6, column=1, padx=(6, 0))
        self.log("Prêt. Jouez un coup ou écrivez au robot.", "info")

    def log(self, text, tag="info"):
        print(text, flush=True)
        if not self.bridge:
            return
        self.log_box.config(state="normal")
        self.log_box.insert("end", text + "\n", tag)
        self.log_box.see("end")
        self.log_box.config(state="disabled")

    def draw_eval_bar(self):
        if not self.bridge:
            return
        self.eval_bar.delete("all")
        width, height = self.eval_bar.winfo_width(), self.eval_bar.winfo_height()
        white = self.evaluation.chances(chess.WHITE) if self.evaluation else 50.0
        self.eval_bar.create_rectangle(0, 0, width * white / 100, height, fill=LIGHT, outline="")
        self.eval_bar.create_line(width / 2, 0, width / 2, height, fill="#c95b4b")

    def set_evaluation(self, evaluation, board):
        self.evaluation, self.eval_fen = evaluation, board.fen()
        white = evaluation.chances(chess.WHITE)
        self.eval_text.set(f"Évaluation : blancs {white:.0f} % · noirs {100 - white:.0f} %")
        self.draw_eval_bar()

    def send_user_text(self):
        text = self.user_entry.get().strip()
        if not text:
            return
        self.user_entry.delete(0, "end")
        self.log(f"Vous : {text}", "you")
        self.bridge.send_user_text(text)

    def poll_inbox(self):
        if self.closed:
            return
        try:
            while True:
                item = self.inbox.get_nowait()
                if item[0] == "reply":
                    _, text, seconds, kind = item
                    label = "annonce" if kind == "fixed" else f"{seconds:.1f} s"
                    self.log(f"Chessmate ({label}) : {text}", "robot")
                else:
                    self.log(item[1], "info")
        except queue.Empty:
            pass
        self.root.after(100, self.poll_inbox)

    def publish_context(self):
        from chessmate_game.context_builder import build_context
        board = self.game.board
        evaluation = self.evaluation if self.eval_fen == board.fen() else None
        text = build_context(board, not self.game.human_color, evaluation,
                             self.last_sentences, self.player_quality)
        print(f"Contexte : {text}", flush=True)
        self.bridge.send_context(text)

    def announce_game_over(self, claimed=False):
        from chessmate_game.context_builder import ALWAYS, game_over_text
        text = game_over_text(self.game.board, not self.game.human_color, claimed_draw=claimed)
        if text:
            self.bridge.send_event(text, ALWAYS, fixed=True)

    # Travaux du moteur (thread de travail, un seul processus Stockfish)
    def analyse_human_move(self, board_before, move, cached):
        from chessmate_game.analyzer import evaluate, judge_move
        before = cached if cached is not None else evaluate(self.engine.engine, board_before, self.analysis_time)
        board_after = board_before.copy(stack=False)
        board_after.push(move)
        after = evaluate(self.engine.engine, board_after, self.analysis_time)
        return judge_move(board_before, move, before, after), after

    def robot_move_and_analyse(self, board, level, game_id):
        from chessmate_game.analyzer import evaluate
        move = self.engine.best_move(board, level, game_id)
        board_after = board.copy(stack=False)
        board_after.push(move)
        return move, evaluate(self.engine.engine, board_after, self.analysis_time)

    def request_analysis(self, board_before, move):
        cached = self.evaluation if self.eval_fen == board_before.fen() else None
        self.future_kind = "analysis"
        self.future = self.executor.submit(self.analyse_human_move, board_before, move, cached)
        self.refresh()
        self.root.after(70, self.poll_engine)

    def finish_analysis(self, board_before, move, report, after):
        from chessmate_game.context_builder import SILENT, describe_move, player_move_event
        self.set_evaluation(after, self.game.board)
        self.player_quality = report.quality
        self.last_sentences = [describe_move(board_before, move, "human")]
        self.log(f"Coup du joueur : {report.san} · qualité : {report.quality} · "
                 f"chances {report.chances_after:.0f} % (baisse {report.drop:.0f})", "info")
        self.publish_context()
        if self.game.outcome() is not None:
            self.announce_game_over()
            return
        text, priority = player_move_event(board_before, move, report.quality)
        if priority > SILENT:
            said = self.bridge.send_event(text, priority)
            self.log(f"Événement (priorité {priority}{'' if said else ', ignoré : délai'}) : {text}", "event")

    def finish_robot_move(self, board_before, move, evaluation):
        from chessmate_game.context_builder import describe_move, robot_move_announcement
        self.set_evaluation(evaluation, self.game.board)
        self.last_sentences = self.last_sentences[-1:] + [describe_move(board_before, move, "chessmate")]
        self.publish_context()
        if self.game.outcome() is not None:
            self.announce_game_over()
        else:
            self.bridge.announce(robot_move_announcement(board_before, move))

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
            self.status.set("Analyse de votre coup…" if self.future_kind == "analysis" else "Stockfish réfléchit…")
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
        board_before = self.game.board.copy(stack=True)
        self.game.play(move)
        self.last_move = move
        self.selected = None
        self.refresh()
        if self.bridge:
            self.request_analysis(board_before, move)     # analyse, commentaire, puis coup du robot
        else:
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
        if self.bridge:
            self.evaluation = self.eval_fen = self.player_quality = None
            self.last_sentences = []
            self.bridge.reset()
            self.log("— Nouvelle partie —", "info")
            self.publish_context()
        self.refresh()
        self.request_engine_move()

    def claim_draw(self):
        if self.game.human_turn and self.future is None and self.game.board.can_claim_draw() and not self.game.outcome():
            self.claimed_draw = True
            if self.bridge:
                self.announce_game_over(claimed=True)
            self.refresh()

    def request_engine_move(self):
        if self.future is not None or self.game.human_turn or self.game.outcome() or self.claimed_draw or self.closed:
            return
        self.future_kind = "engine"
        job = self.robot_move_and_analyse if self.bridge else self.engine.best_move
        self.future = self.executor.submit(job, self.game.board.copy(stack=True), self.play_level, self.game_id)
        self.refresh()
        self.root.after(70, self.poll_engine)

    def poll_engine(self):
        if self.closed or self.future is None:
            return
        if not self.future.done():
            self.root.after(70, self.poll_engine)
            return
        future, kind = self.future, self.future_kind
        self.future = self.future_kind = None
        if kind == "analysis":
            board_before = self.game.board.copy(stack=True)
            board_before.pop()
            try:
                report, after = future.result()
                self.finish_analysis(board_before, self.game.board.peek(), report, after)
            except Exception as error:
                self.log(f"Analyse impossible : {error}", "info")
            self.refresh()
            self.request_engine_move()
            return
        try:
            result = future.result()
            move, evaluation = result if isinstance(result, tuple) else (result, None)
            board_before = self.game.board.copy(stack=True)
            self.game.play(move)
            self.last_move = move
            if self.bridge:
                self.finish_robot_move(board_before, move, evaluation)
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
        if self.bridge:
            self.bridge.close()
        self.root.destroy()
        # Le moteur en cours de recherche est laissé terminer avant de fermer UCI.
        self.executor.shutdown(wait=True, cancel_futures=True)
        self.engine.close()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="CHESSMATE : jouer contre Stockfish (option : commentaires du LLM)")
    parser.add_argument("--llm", action="store_true",
                        help="analyse chaque coup et fait commenter la partie par le LLM (Ollama, sans ROS)")
    parser.add_argument("--model", default="ministral-3:3b", help="modèle Ollama (défaut : ministral-3:3b)")
    parser.add_argument("--host", default="",
                        help="adresse d'Ollama (défaut : $CHESSMATE_OLLAMA_HOST, sinon http://localhost:11434)")
    parser.add_argument("--params", default=str(DEFAULT_PARAMS),
                        help="fichier YAML de chessmate_llm (prompt système, température...)")
    parser.add_argument("--timeout", type=float, default=120.0, help="délai max d'une réponse du LLM (s)")
    parser.add_argument("--cooldown", type=float, default=None,
                        help="délai min. entre deux commentaires spontanés (s, défaut : celui du YAML)")
    parser.add_argument("--analysis-time", type=float, default=0.3,
                        help="temps d'analyse pleine force par position (s)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    bridge = inbox = None
    if args.llm:
        enable_llm_imports()
        from chessmate_llm.ollama_client import resolve_host
        params = read_llm_params(args.params)
        inbox = queue.Queue()
        host = resolve_host(args.host)
        print(f"Mode LLM : {args.model} sur {host}, prompt de {args.params}", flush=True)
        bridge = LlmBridge(inbox, host, args.model, params, timeout=args.timeout, cooldown=args.cooldown)
    root = tk.Tk()
    root.withdraw()
    try:
        engine = StockfishEngine(find_stockfish())
    except Exception as error:
        messagebox.showerror("CHESSMATE – lancement impossible", str(error), parent=root)
        root.destroy()
        if bridge:
            bridge.close()
        return 1
    try:
        ChessApp(root, engine, bridge=bridge, inbox=inbox, analysis_time=args.analysis_time)
    except Exception:
        engine.close()
        root.destroy()
        raise
    root.deiconify()
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
