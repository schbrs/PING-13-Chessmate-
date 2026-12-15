"""Chessmate as a chess partner: one voice and one memory for the whole game.

It is not a commentator, and it does not comment its own moves: it just plays them.
It decides when to talk about the player's moves (TalkPolicy + the analysis style):
- "Partenaire": always on a blunder, a check, a mate, a big capture or the end of the game;
  otherwise only sometimes, and it may then talk about something else entirely;
- "Coach": more often, and explains why a move is good or bad (and the better move after a mistake);
- "Analyste": after every move, a deeper analysis (other good moves, likely continuation).
While the player thinks and nothing happens for 30 to 60 s, it sometimes starts a conversation about anything.
Its tone follows the level of the game (TONES: Débutant ... Expert), and it knows the clocks.

Everything it says, and the player's messages, go into the same Conversation, so it remembers
what it asked and what was answered. Messages starting with [Partie] or [Silence] are information
for the LLM, not the player's words. In mode "stockfish" the player's move also comes with
Stockfish's review as French facts (facts.py).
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
from chess_game.facts import deep_facts_text, facts_text

BAD = ("gaffe", "erreur")


@dataclass
class TalkPolicy:
    ordinary_chance: float = 0.3        # chance to say something after an ordinary move of the player ("Partenaire")
    inaccuracy_chance: float = 0.6      # ... after an inaccuracy (mode stockfish only)
    min_gap_s: float = 20.0             # no optional remark this soon after the last one
    idle_min_s: float = 30.0            # while the player thinks, silence before Chessmate may start a
    idle_max_s: float = 60.0            # conversation: a random time between these two...
    idle_chance: float = 0.7            # ...and then it does so only with this chance

    @classmethod
    def from_config(cls, section: dict) -> TalkPolicy:
        return cls(**{k: float(v) for k, v in section.items() if k in cls.__dataclass_fields__})

    def idle_delay(self, rng: random.Random) -> float:
        return rng.uniform(self.idle_min_s, self.idle_max_s)


@dataclass(frozen=True)
class Style:
    chance: float | None     # chance to talk after an ordinary move; None = TalkPolicy.ordinary_chance
    always: bool             # talk after every move of the player
    deep: bool               # add deep_facts_text() to the facts (mode stockfish)
    must: str                # instruction when Chessmate has to react (blunder, check, ...)
    may: str                 # instruction for an ordinary move
    num_predict: int         # maximum answer length (tokens)


STYLES = {
    "Partenaire": Style(
        chance=None, always=False, deep=False, num_predict=120,
        must="Réagis à ce coup en une phrase, naturellement, comme un ami qui joue contre lui.",
        may=("Dis une phrase naturelle si tu en as envie : réagis à ce coup, ou parle de tout autre chose, "
             "comme un ami pendant une partie. Ne décris pas le coup.")),
    "Coach": Style(
        chance=0.6, always=False, deep=False, num_predict=160,
        must=("Réagis à ce coup en deux phrases au plus : explique simplement pourquoi il est bon ou mauvais "
              "et, si c'est une erreur, quel coup était meilleur et pourquoi."),
        may=("En une ou deux phrases, dis ce que ce coup change dans la partie ou donne une idée utile pour la "
             "suite, avec bienveillance.")),
    "Analyste": Style(
        chance=1.0, always=True, deep=True, num_predict=280,
        must=("Analyse ce coup en trois ou quatre phrases, à l'oral : sa qualité, ce qu'il change dans la "
              "position, le meilleur coup s'il y en avait un meilleur, et la suite probable. Reste naturel."),
        may=("Analyse ce coup en trois ou quatre phrases, à l'oral : sa qualité, ce qu'il change dans la "
             "position, les autres bons coups et la suite probable. Reste naturel.")),
}
DEFAULT_STYLE = "Partenaire"

# Chessmate's tone follows the level of the game (game.LEVELS).
TONES = {
    "Débutant": ("Le joueur débute. Sois très patient et encourageant, utilise des mots simples, sans jargon, "
                 "et rappelle les idées de base quand c'est utile (protéger ses pièces, sortir ses pièces, roquer). "
                 "Félicite ses progrès."),
    "Intermédiaire": ("Le joueur a de bonnes bases. Sois amical et un peu taquin ; tu peux employer les termes "
                      "d'échecs courants (développement, clouage, fourchette, colonne ouverte)."),
    "Avancé": ("Le joueur est solide. Parle-lui d'égal à égal, de façon plus précise et technique (structure de "
               "pions, initiative, cases faibles), avec un humour taquin."),
    "Expert": ("Le joueur est fort. Sois concis, technique et compétitif, avec une pointe de défi fair-play ; "
               "ne t'attarde jamais sur les bases."),
}
DEFAULT_TONE = "Débutant"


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


def speak_after_player_move(policy: TalkPolicy, style: Style, board_before: chess.Board, move: chess.Move,
                            quality: str | None, since_last_s: float, rng: random.Random) -> bool:
    event = event_of(board_before, move)
    if style.always or event in MUST_TALK or quality in BAD:
        return True
    if quality == "imprécision":
        return rng.random() < max(policy.inaccuracy_chance, style.chance or 0.0)
    if since_last_s < policy.min_gap_s:
        return False
    chance = policy.ordinary_chance if style.chance is None else style.chance
    return rng.random() < chance * (1.5 if event else 1.0)


def result_words(board: chess.Board, chessmate_color: chess.Color) -> str:
    outcome = board.outcome(claim_draw=False)
    if outcome is None:
        return ""
    if outcome.winner is None:
        return "La partie est finie : match nul."
    how = "échec et mat" if outcome.termination == chess.Termination.CHECKMATE else "fin de partie"
    return f"La partie est finie ({how}) : {'tu as gagné' if outcome.winner == chessmate_color else 'le joueur a gagné'}."


def time_out_words(loser: chess.Color, chessmate_color: chess.Color) -> str:
    if loser == chessmate_color:
        return "La partie est finie : ton temps est écoulé, le joueur a gagné au temps."
    return "La partie est finie : le temps du joueur est écoulé, tu as gagné au temps."


def game_context(board: chess.Board, chessmate_color: chess.Color, status: str = "", clock: str = "") -> str:
    moves = french.owned_moves_text(board, chessmate_color) or "aucun"
    if status:
        turn = status
    elif board.is_game_over():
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
            + (f"{clock}\n" if clock else "")
            + f"Position actuelle (FEN) : {board.fen()}")


FACTS_INTRO = "Ton analyse de ce coup (calculs fiables : ne les contredis pas, ne cite pas de chiffres) :\n"
IDLE = ("Le joueur réfléchit à son coup et personne n'a rien dit depuis {seconds} secondes. Lance une petite "
        "question courte sur un sujet de ton choix, pas forcément les échecs (sa journée, ses goûts, une "
        "curiosité…). Ne repose pas une question déjà posée.")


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
        self.level = DEFAULT_TONE                     # set by the window at each new game: chooses the tone
        self.style = DEFAULT_STYLE                    # set by the window, may change during the game
        self.clock: Callable[[], str] | None = None   # set by the window: the clocks, in words
        self.conversation = Conversation(self.system_prompt, max_turns=max_turns, timeout_s=3600)

    def current_style(self) -> Style:
        return STYLES.get(self.style, STYLES[DEFAULT_STYLE])

    def analyse(self, board_before: chess.Board, move: chess.Move) -> tuple[str | None, str]:
        if self.mode != "stockfish":
            return None, ""
        review = self.review(board_before, move)
        facts = facts_text(review, board_before, move)
        if self.current_style().deep:
            extra = deep_facts_text(review, board_before, move)
            facts += ("\n" + extra) if extra else ""
        return review.quality, facts

    def system_text(self, board: chess.Board, chessmate_color: chess.Color, status: str = "") -> str:
        tone = TONES.get(self.level, TONES[DEFAULT_TONE])
        clock = self.clock() if self.clock else ""
        return (f"{self.system_prompt}\n\nTon à adopter (niveau {self.level}) : {tone}\n\n"
                + game_context(board, chessmate_color, status, clock))

    def _say(self, prompt: str, memory: str, board: chess.Board, chessmate_color: chess.Color,
             status: str = "", num_predict: int | None = None) -> Iterator[str]:
        messages = self.conversation.messages(prompt)
        messages[0] = {"role": "system", "content": self.system_text(board, chessmate_color, status)}
        options = {"num_predict": num_predict} if num_predict else None
        parts = []
        for piece in self.llm.stream(messages, options=options):
            parts.append(piece)
            yield piece
        self.conversation.add(memory, "".join(parts).strip())   # the memory keeps a short version, not the facts

    def player_move(self, board_before: chess.Board, move: chess.Move, chessmate_color: chess.Color,
                    quality: str | None = None, facts: str = "") -> Iterator[str]:
        style = self.current_style()
        after = board_before.copy(stack=True)
        after.push(move)
        words = french.move_words(board_before, move)
        prompt = f"[Partie] Le joueur vient de jouer : {words}."
        if after.is_game_over():
            prompt += " " + result_words(after, chessmate_color)
        if facts:
            prompt += "\n" + FACTS_INTRO + facts
        must = event_of(board_before, move) in MUST_TALK or quality in BAD
        prompt += "\n" + (style.must if must else style.may)
        memory = f"[Partie] Le joueur a joué : {words}" + (f" ({quality})" if quality else "") + "."
        yield from self._say(prompt, memory, after, chessmate_color, num_predict=style.num_predict)

    def own_move_ends_game(self, board_before: chess.Board, move: chess.Move,
                           chessmate_color: chess.Color) -> Iterator[str]:
        after = board_before.copy(stack=True)
        after.push(move)
        words = french.move_words(board_before, move)
        prompt = f"[Partie] Tu viens de jouer : {words}. {result_words(after, chessmate_color)} Réagis en une phrase."
        yield from self._say(prompt, f"[Partie] Tu as joué : {words}. Fin de la partie.", after, chessmate_color)

    def time_out(self, board: chess.Board, loser: chess.Color, chessmate_color: chess.Color) -> Iterator[str]:
        status = time_out_words(loser, chessmate_color)
        yield from self._say(f"[Partie] {status} Réagis en une phrase.", f"[Partie] {status}",
                             board, chessmate_color, status=status)

    def start_topic(self, board: chess.Board, chessmate_color: chess.Color, seconds: float) -> Iterator[str]:
        prompt = "[Silence] " + IDLE.format(seconds=int(seconds))
        yield from self._say(prompt, "[Silence] Tu poses une petite question.", board, chessmate_color)

    def ask(self, question: str, board: chess.Board, chessmate_color: chess.Color, status: str = "") -> Iterator[str]:
        num_predict = max(self.current_style().num_predict, 150)
        yield from self._say(question, question, board, chessmate_color, status, num_predict=num_predict)

    def reset(self) -> None:
        self.conversation.reset()
