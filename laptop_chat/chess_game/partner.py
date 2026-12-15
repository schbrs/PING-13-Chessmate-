"""Chessmate as a chess partner: one voice and one memory for the whole game.

It is not a commentator. It decides when to talk (TalkPolicy, fixed rules + a little chance):
- after the player's move: always on a blunder, a check, a mate, a big capture or the end of the game;
  otherwise only sometimes, and it may then talk about something else entirely;
- after its own move (chosen by Stockfish, presented as its own): sometimes, in the first person;
- after a silence of 30 to 60 s: it starts a conversation about anything, once.
Everything it says, and the player's questions, go into the same Conversation, so it remembers
what it asked and what was answered.

Messages starting with [Partie] or [Silence] are information for the LLM, not the player's words.
In mode "stockfish" the player's move also comes with Stockfish's review as French facts (facts.py).
"""
from __future__ import annotations

import random
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import chess

from chessmate_chat.llm import Conversation, OllamaChat
from chess_game import french
from chess_game.analysis import MoveReview
from chess_game.commentator import MODES
from chess_game.facts import facts_text

BAD = ("gaffe", "erreur")


@dataclass
class TalkPolicy:
    ordinary_chance: float = 0.3        # chance to say something after an ordinary move of the player
    inaccuracy_chance: float = 0.6      # ... after an inaccuracy (mode stockfish only)
    own_move_chance: float = 0.15       # chance to talk about its own ordinary move
    own_notable_chance: float = 0.5     # ... about its own capture, check, castling or promotion
    min_gap_s: float = 20.0             # no optional remark this soon after the last one
    idle_min_s: float = 30.0            # silence before Chessmate starts a conversation:
    idle_max_s: float = 60.0            # a random time between these two

    @classmethod
    def from_config(cls, section: dict) -> TalkPolicy:
        return cls(**{k: float(v) for k, v in section.items() if k in cls.__dataclass_fields__})

    def idle_delay(self, rng: random.Random) -> float:
        return rng.uniform(self.idle_min_s, self.idle_max_s)


# What makes a move worth a word: "fin", "échec", "grosse prise", "promotion", "prise", "roque" or None.
def event_of(board_before: chess.Board, move: chess.Move) -> str | None:
    after = board_before.copy(stack=False)
    after.push(move)
    if after.is_game_over():
        return "fin"
    if after.is_check():
        return "échec"
    taken = board_before.piece_at(move.to_square)
    if taken is not None and taken.piece_type in (chess.QUEEN, chess.ROOK):
        return "grosse prise"
    if move.promotion:
        return "promotion"
    if board_before.is_capture(move):
        return "prise"
    if board_before.is_castling(move):
        return "roque"
    return None


MUST_TALK = ("fin", "échec", "grosse prise", "promotion")


def speak_after_player_move(policy: TalkPolicy, board_before: chess.Board, move: chess.Move,
                            quality: str | None, since_last_s: float, rng: random.Random) -> bool:
    event = event_of(board_before, move)
    if event in MUST_TALK or quality in BAD:
        return True
    if quality == "imprécision":
        return rng.random() < policy.inaccuracy_chance
    if since_last_s < policy.min_gap_s:
        return False
    chance = policy.ordinary_chance * (1.5 if event else 1.0)
    return rng.random() < chance


def speak_after_own_move(policy: TalkPolicy, board_before: chess.Board, move: chess.Move,
                         spoke_this_turn: bool, since_last_s: float, rng: random.Random) -> bool:
    event = event_of(board_before, move)
    if event == "fin":
        return True
    if spoke_this_turn or since_last_s < policy.min_gap_s:
        return False
    return rng.random() < (policy.own_notable_chance if event else policy.own_move_chance)


def result_words(board: chess.Board, chessmate_color: chess.Color) -> str:
    outcome = board.outcome(claim_draw=False)
    if outcome is None:
        return ""
    if outcome.winner is None:
        return "La partie est finie : match nul."
    how = "échec et mat" if outcome.termination == chess.Termination.CHECKMATE else "fin de partie"
    return f"La partie est finie ({how}) : {'tu as gagné' if outcome.winner == chessmate_color else 'le joueur a gagné'}."


def game_context(board: chess.Board, chessmate_color: chess.Color) -> str:
    moves = french.owned_moves_text(board, chessmate_color) or "aucun"
    if board.is_game_over():
        turn = result_words(board, chessmate_color)
    else:
        turn = "C'est à toi de jouer." if board.turn == chessmate_color else "C'est au joueur de jouer."
    return (f"État de la partie en cours : tu joues les {french.COLOR[chessmate_color]}, "
            f"le joueur (ton interlocuteur) joue les {french.COLOR[not chessmate_color]}.\n"
            f"{french.OWNERSHIP_RULE}\n"
            f"Coups de la partie, du premier au dernier :\n{moves}\n"
            f"{french.last_moves_text(board, chessmate_color)}\n"
            f"{french.owned_pieces_text(board, chessmate_color)}\n"
            f"{turn}\n"
            f"Position actuelle (FEN) : {board.fen()}")


FACTS_INTRO = "Ton analyse de ce coup (calculs fiables : ne les contredis pas, ne cite pas de chiffres) :\n"
MUST_REACT = "Réagis à ce coup en une phrase, naturellement, comme un ami qui joue contre lui."
MAY_REACT = ("Dis une phrase naturelle si tu en as envie : réagis à ce coup, ou parle de tout autre chose, "
             "comme un ami pendant une partie. Ne décris pas le coup.")
OWN_MOVE = ("Dis-en un mot naturel, à la première personne (ce que tu tentes, une taquinerie), "
            "ou parle d'autre chose. Ne révèle pas de plan précis.")
IDLE = ("Personne n'a rien dit depuis {seconds} secondes. Relance la conversation avec une question courte "
        "sur un sujet de ton choix, pas forcément les échecs (sa journée, ses goûts, une curiosité…). "
        "Ne repose pas une question déjà posée.")


class Partner:
    """Chessmate's voice during the game. Each method streams one reply and stores it in the memory."""

    def __init__(self, llm: OllamaChat, persona: str, rules: str, mode: str = "alone",
                 review: Callable[[chess.Board, chess.Move], MoveReview] | None = None,
                 max_turns: int = 8) -> None:
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}, expected one of {MODES}")
        if mode == "stockfish" and review is None:
            raise ValueError('mode "stockfish" needs a review function (Stockfish analysis)')
        self.llm = llm
        self.system_prompt = persona.strip() + "\n\n" + rules.strip()
        self.mode = mode
        self.review = review
        self.conversation = Conversation(self.system_prompt, max_turns=max_turns, timeout_s=3600)

    def analyse(self, board_before: chess.Board, move: chess.Move) -> tuple[str | None, str]:
        if self.mode != "stockfish":
            return None, ""
        review = self.review(board_before, move)
        return review.quality, facts_text(review, board_before, move)

    def _say(self, prompt: str, memory: str, board: chess.Board, chessmate_color: chess.Color) -> Iterator[str]:
        messages = self.conversation.messages(prompt)
        messages[0] = {"role": "system",
                       "content": self.system_prompt + "\n\n" + game_context(board, chessmate_color)}
        parts = []
        for piece in self.llm.stream(messages):
            parts.append(piece)
            yield piece
        self.conversation.add(memory, "".join(parts).strip())   # the memory keeps a short version, not the facts

    def player_move(self, board_before: chess.Board, move: chess.Move, chessmate_color: chess.Color,
                    quality: str | None = None, facts: str = "") -> Iterator[str]:
        after = board_before.copy(stack=True)
        after.push(move)
        words = french.move_words(board_before, move)
        prompt = f"[Partie] Le joueur vient de jouer : {words}."
        if after.is_game_over():
            prompt += " " + result_words(after, chessmate_color)
        if facts:
            prompt += "\n" + FACTS_INTRO + facts
        must = event_of(board_before, move) in MUST_TALK or quality in BAD
        prompt += "\n" + (MUST_REACT if must else MAY_REACT)
        memory = f"[Partie] Le joueur a joué : {words}" + (f" ({quality})" if quality else "") + "."
        yield from self._say(prompt, memory, after, chessmate_color)

    def own_move(self, board_before: chess.Board, move: chess.Move, chessmate_color: chess.Color) -> Iterator[str]:
        after = board_before.copy(stack=True)
        after.push(move)
        words = french.move_words(board_before, move)
        prompt = f"[Partie] Tu viens de jouer : {words}."
        if after.is_game_over():
            prompt += " " + result_words(after, chessmate_color) + " Réagis en une phrase."
        else:
            prompt += " " + OWN_MOVE
        yield from self._say(prompt, f"[Partie] Tu as joué : {words}.", after, chessmate_color)

    def start_topic(self, board: chess.Board, chessmate_color: chess.Color, seconds: float) -> Iterator[str]:
        prompt = "[Silence] " + IDLE.format(seconds=int(seconds))
        yield from self._say(prompt, "[Silence] Tu relances la conversation.", board, chessmate_color)

    def ask(self, question: str, board: chess.Board, chessmate_color: chess.Color) -> Iterator[str]:
        yield from self._say(question, question, board, chessmate_color)

    def reset(self) -> None:
        self.conversation.reset()
