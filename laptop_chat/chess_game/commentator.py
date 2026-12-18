"""The commentator (benchmark) and the settings shared with the game's partner (partner.py).

Two modes, to compare the two approaches:
- "alone":     the LLM only receives the position and the move, and must understand the game by itself;
- "stockfish": it also receives Stockfish's review of the move, written as French facts (facts.py),
               and only has to put them into words.
"""
from __future__ import annotations

import copy
import json
import os
import re
import tomllib
from collections.abc import Callable, Iterator

import chess

from chessmate_chat.config import DEFAULT_CONFIG as CHAT_CONFIG, load_config as load_chat_config
from chessmate_chat.llm import LlmError, OllamaChat
from chess_game import french
from chess_game.analysis import MoveReview
from chess_game.facts import facts_text

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.normpath(os.path.join(HERE, "..", "chess_config.toml"))
MODES = ("alone", "stockfish")

DEFAULTS: dict[str, dict] = {
    "ollama": {"host": "http://localhost:11434", "keep_alive": "30m", "timeout_s": 120.0},
    "partner": {"model": "mistral-small3.2:24b", "temperature": 0.7, "num_predict": 120, "num_ctx": 4096,
                "rules": "Tu joues une partie d'échecs contre ton interlocuteur, comme un ami. Parle brièvement."},
    "talk": {},
    "commentator": {"model": "mistral-small3.2:24b", "temperature": 0.4, "num_predict": 120, "num_ctx": 4096,
                    "system_prompt": "Tu es Chessmate, un robot qui joue aux échecs. "
                                     "Commente le coup du joueur en français, en une phrase."},
    "game": {"level": "Débutant", "clock": "10 min", "move_delay_s": 5.0},
    "analysis": {"depth": 14},
    "voice": {"source": "robot", "listen_host": "0.0.0.0", "listen_port": 5005, "input_device": "",
              "min_press_s": 0.3, "max_press_s": 30.0},
}

QUIZ_SYSTEM = ("Tu es un analyste d'échecs précis. Tu réponds UNIQUEMENT avec un objet JSON valide, "
               "sans texte autour.")
QUIZ_QUESTION = """Réponds avec cet objet JSON :
{"avantage": "blancs" ou "noirs" ou "egal" (qui est mieux placé APRÈS le coup joué),
 "qualite": "bon" ou "imprecision" ou "erreur" ou "gaffe" (qualité du coup joué),
 "meilleur_coup": "le coup que le joueur aurait dû jouer, en notation anglaise standard comme Nf3 ; le coup joué lui-même s'il était le meilleur"}"""


def load_config(path: str | None = DEFAULT_CONFIG, overrides: dict[tuple[str, str], object] | None = None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    if path and os.path.isfile(path):
        with open(path, "rb") as f:
            for section, values in tomllib.load(f).items():
                cfg.setdefault(section, {}).update(values)
    for (section, key), value in (overrides or {}).items():
        if value is not None:
            cfg[section][key] = value
    return cfg


def make_llm(cfg: dict, role: str) -> OllamaChat:
    r, o = cfg[role], cfg["ollama"]
    return OllamaChat(host=o["host"], model=r["model"], keep_alive=o["keep_alive"], timeout=float(o["timeout_s"]),
                      options={"temperature": float(r["temperature"]), "num_predict": int(r["num_predict"]),
                               "num_ctx": int(r["num_ctx"])})


def position_context(board_before: chess.Board, move: chess.Move, chessmate_color: chess.Color) -> str:
    player = not chessmate_color
    history = (french.owned_moves_text(board_before, chessmate_color)
               or "aucun (la position ci-dessous est le point de départ)")
    return (f"Tu es Chessmate et tu joues les {french.COLOR[chessmate_color]} ; "
            f"le joueur joue les {french.COLOR[player]}.\n"
            f"{french.OWNERSHIP_RULE}\n"
            f"Coups joués avant ce coup :\n{history}\n"
            f"Position avant le coup (FEN) : {board_before.fen()}\n"
            f"Pièces avant le coup :\n{french.owned_pieces_text(board_before, chessmate_color)}\n"
            f"Le joueur ({french.COLOR[board_before.turn]}) vient de jouer : "
            f"{board_before.san(move)} ({french.move_words(board_before, move)}).")


STOCKFISH_INTRO = ("\n\nTon analyse de ce coup (calculs fiables : appuie-toi dessus, ne les contredis pas, "
                   "ne cite pas de chiffres inutiles) :\n")


class Commentator:
    """Comments one move.

    mode "alone":     only the position and the move are given to the LLM.
    mode "stockfish": review(board_before, move) -> analysis.MoveReview is also given, as French facts.
                      In the game it is a live Stockfish analysis; in the benchmark, the stored one.
    """

    def __init__(self, llm: OllamaChat, system_prompt: str, mode: str = "alone",
                 review: Callable[[chess.Board, chess.Move], MoveReview] | None = None) -> None:
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}, expected one of {MODES}")
        if mode == "stockfish" and review is None:
            raise ValueError('mode "stockfish" needs a review function (Stockfish analysis)')
        self.llm = llm
        self.system_prompt = system_prompt.strip()
        self.mode = mode
        self.review = review
        self._cache: dict[tuple[str, str], str] = {}     # (fen, move) -> facts, so the comment and the quiz analyse once

    def facts(self, board_before: chess.Board, move: chess.Move) -> str:
        key = (board_before.fen(), move.uci())
        if key not in self._cache:
            self._cache[key] = facts_text(self.review(board_before, move), board_before, move)
        return self._cache[key]

    def context(self, board_before: chess.Board, move: chess.Move, chessmate_color: chess.Color) -> str:
        text = position_context(board_before, move, chessmate_color)
        if self.mode == "stockfish":
            text += STOCKFISH_INTRO + self.facts(board_before, move)
        return text

    def comment_messages(self, board_before: chess.Board, move: chess.Move,
                         chessmate_color: chess.Color) -> list[dict[str, str]]:
        return [{"role": "system", "content": self.system_prompt},
                {"role": "user", "content": self.context(board_before, move, chessmate_color)
                 + "\n\nCommente ce coup pour le joueur."}]

    def comment(self, board_before: chess.Board, move: chess.Move, chessmate_color: chess.Color) -> Iterator[str]:
        yield from self.llm.stream(self.comment_messages(board_before, move, chessmate_color))

    def quiz(self, board_before: chess.Board, move: chess.Move,
             chessmate_color: chess.Color) -> tuple[dict | None, str]:
        messages = [{"role": "system", "content": QUIZ_SYSTEM},
                    {"role": "user", "content": self.context(board_before, move, chessmate_color)
                     + "\n\n" + QUIZ_QUESTION}]
        raw = "".join(self.llm.stream(messages, fmt="json", options={"temperature": 0}))
        return parse_json(raw), raw


def parse_json(raw: str) -> dict | None:
    try:
        data = json.loads(raw)
    except ValueError:
        match = re.search(r"\{.*\}", raw, re.S)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except ValueError:
            return None
    return data if isinstance(data, dict) else None


def persona() -> str:
    return load_chat_config(CHAT_CONFIG)["llm"]["system_prompt"]      # same persona as the voice chat
