"""Chessmate as a chess partner: one voice and one memory for the whole game.

It is not a commentator: it mostly plays and chats. On its own it:
- sometimes, not often, says a word about the player's move or its own move (TalkPolicy);
- while the player thinks and nothing happens for 30 to 60 s, starts a conversation about anything,
  chess or not.
When the player asks for it ("analyse", "pourquoi", "quel coup jouer"...), it answers like an analyst; in mode
"stockfish" it then gets Stockfish's review of the last moves as French facts (facts.py).
Its tone follows the level of the game (TONES: Débutant ... Expert), and it knows the clocks.

Everything it says, and the player's messages, go into the same Conversation, so it remembers
what it asked and what was answered. Messages starting with [Partie] or [Silence] are information
for the LLM, not the player's words.
"""
from __future__ import annotations

import random
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import chess

from chessmate_chat.llm import Conversation, OllamaChat
from chess_game import french, legality
from chess_game.analysis import MoveReview
from chess_game.commentator import MODES
from chess_game.facts import deep_facts_text, facts_text, now_facts_text

BAD = ("gaffe", "erreur")


@dataclass
class TalkPolicy:
    move_chance: float = 0.12           # chance to say a word after an ordinary move of the player
    notable_chance: float = 0.5         # ... after a notable one: a blunder or mistake (mode stockfish), a check,
                                        #     a big capture or a promotion
    own_move_chance: float = 0.1        # chance to say a word about its own move
    min_gap_s: float = 40.0             # no remark on a move this soon after Chessmate last spoke
    idle_min_s: float = 30.0            # while the player thinks, silence before Chessmate may start a
    idle_max_s: float = 60.0            # conversation: a random time between these two...
    idle_chance: float = 0.7            # ...and then it does so only with this chance

    @classmethod
    def from_config(cls, section: dict) -> TalkPolicy:
        return cls(**{k: float(v) for k, v in section.items() if k in cls.__dataclass_fields__})

    def idle_delay(self, rng: random.Random) -> float:
        return rng.uniform(self.idle_min_s, self.idle_max_s)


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


NOTABLE = ("échec", "grosse prise", "promotion")


# The end of the game always gets a word; anything else only sometimes, and never soon after the last remark.
def speak_after_player_move(policy: TalkPolicy, board_before: chess.Board, move: chess.Move,
                            quality: str | None, since_last_s: float, rng: random.Random) -> bool:
    event = event_of(board_before, move)
    if event == "fin":
        return True
    if since_last_s < policy.min_gap_s:
        return False
    notable = event in NOTABLE or quality in BAD
    return rng.random() < (policy.notable_chance if notable else policy.move_chance)


def speak_after_own_move(policy: TalkPolicy, board_before: chess.Board, move: chess.Move,
                         since_last_s: float, rng: random.Random) -> bool:
    if event_of(board_before, move) == "fin":
        return True
    return since_last_s >= policy.min_gap_s and rng.random() < policy.own_move_chance


ANALYSIS_WORDS = ("analyse", "analyser", "explique", "expliquer", "pourquoi", "conseil", "meilleur coup",
                  "que jouer", "quoi jouer", "je joue quoi", "dois-je", "devrais", "évaluation", "évalue", "position",
                  "stratégie", "plan", "suite", "bien joué", "mauvais coup", "erreur", "gaffe", "qui gagne",
                  "qui est mieux", "aide-moi", "aide moi", "comment je", "coup", "roque", "roquer", "je peux",
                  "puis-je", "possible", "légal", "bouger", "déplacer", "menace", "danger")


def wants_analysis(question: str) -> bool:
    q = question.casefold().replace("’", "'")
    return any(word in q for word in ANALYSIS_WORDS)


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
        "question courte, de toi-même, sur le sujet de ton choix : la partie ou les échecs en général, ou tout "
        "autre chose (sa journée, ses goûts, une curiosité…). Varie les sujets et ne repose pas une question "
        "déjà posée.")
PLAYER_MOVE = {
    True: "Réagis à ce coup en une phrase, naturellement, comme un ami qui joue contre lui.",
    False: ("Dis une petite phrase naturelle sur ce coup ou sur la partie, comme un ami pendant une partie. "
            "Ne décris pas le coup."),
}
OWN_MOVE = ("Dis une petite phrase naturelle sur ton coup, comme un joueur qui parle en jouant (une intention "
            "vague, une taquinerie…), sans dévoiler ton plan précis.")
ANALYST = ("Le joueur te demande une analyse : réponds cette fois comme un analyste, à l'oral, en trois à cinq "
           "phrases. Appuie-toi sur l'analyse fournie (qualité des coups, qui est mieux, meilleurs coups, suite "
           "probable) et réponds précisément à sa question. Reste naturel, sans liste ni chiffres.")
RETRY = ("[Partie] Attention, ta réponse propose des coups impossibles dans la position actuelle :\n{problems}\n"
         "Réécris toute ta réponse pour le joueur, sans ces coups, en ne proposant que des coups possibles. "
         "Ne t'excuse pas et ne parle pas de cette correction.")
FALLBACK = "Je préfère ne pas te dire de bêtise : regarde bien quelles pièces peuvent vraiment bouger."
LEGAL_INTRO = ("Coups possibles du joueur maintenant (ce sont les SEULS coups légaux : si tu lui proposes un coup, "
               "choisis-le dans cette liste, de préférence le meilleur coup de l'analyse ; tout autre coup est "
               "impossible, par exemple une pièce bloquée ou un roque empêché) :\n")
ANALYSIS_INTRO = "Ton analyse (calculs fiables : ne les contredis pas, ne cite pas de chiffres) :\n"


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
        self.clock: Callable[[], str] | None = None   # set by the window: the clocks, in words
        self.debug: Callable[[str], None] | None = None   # set by the window: a line for the terminal
        self.conversation = Conversation(self.system_prompt, max_turns=max_turns, timeout_s=3600)

    def analyse(self, board_before: chess.Board, move: chess.Move) -> tuple[str | None, str]:
        if self.mode != "stockfish":
            return None, ""
        review = self.review(board_before, move)
        return review.quality, facts_text(review, board_before, move)

    # In mode stockfish: the player's last move (quality, better moves) and, if Chessmate has answered it,
    # the position now (who is better, the player's best move, the likely line).
    def position_facts(self, board: chess.Board, chessmate_color: chess.Color) -> str:
        if self.mode != "stockfish" or not board.move_stack:
            return ""
        parts = []
        before = board.copy(stack=True)
        last = before.pop()
        if board.turn == chessmate_color:          # the last move is the player's
            review = self.review(before, last)
            parts.append("Le dernier coup du joueur :\n" + facts_text(review, before, last))
            extra = deep_facts_text(review, before, last)
        else:                                      # the last move is Chessmate's
            if before.move_stack:
                earlier = before.copy(stack=True)
                theirs = earlier.pop()
                review = self.review(earlier, theirs)
                parts.append("Le dernier coup du joueur (avant ta réponse) :\n"
                             + facts_text(review, earlier, theirs, reply=False))
            extra = now_facts_text(self.review(before, last), before, last)
        if extra:
            parts.append(extra)
        return "\n".join(parts)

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
        after = board_before.copy(stack=True)
        after.push(move)
        words = french.move_words(board_before, move)
        prompt = f"[Partie] Le joueur vient de jouer : {words}."
        if after.is_game_over():
            prompt += " " + result_words(after, chessmate_color)
        if facts:
            prompt += "\n" + FACTS_INTRO + facts
        notable = event_of(board_before, move) in NOTABLE + ("fin",) or quality in BAD
        prompt += "\n" + PLAYER_MOVE[notable]
        memory = f"[Partie] Le joueur a joué : {words}" + (f" ({quality})" if quality else "") + "."
        yield from self._say(prompt, memory, after, chessmate_color)

    def own_move(self, board_before: chess.Board, move: chess.Move, chessmate_color: chess.Color) -> Iterator[str]:
        after = board_before.copy(stack=True)
        after.push(move)
        if after.is_game_over():
            yield from self.own_move_ends_game(board_before, move, chessmate_color)
            return
        words = french.move_words(board_before, move)
        prompt = f"[Partie] Tu viens de jouer : {words}.\n{OWN_MOVE}"
        yield from self._say(prompt, f"[Partie] Tu as joué : {words}.", after, chessmate_color)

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
        if not wants_analysis(question):
            yield from self._say(question, question, board, chessmate_color, status, num_predict=150)
            return
        try:
            facts = self.position_facts(board, chessmate_color)
        except Exception:  # noqa: BLE001 - Stockfish analysis failed: answer without it rather than not at all
            facts = ""
        prompt = question + "\n\n[Partie] " + ANALYST + (("\n" + ANALYSIS_INTRO + facts) if facts else "")
        if board.turn != chessmate_color and not board.is_game_over():
            prompt += "\n" + LEGAL_INTRO + french.legal_moves_text(board)
        yield self._checked_answer(prompt, question, board, chessmate_color, status, num_predict=300)

    # An analysis is not streamed: it is written in full, its suggested moves are checked (legality.py), and if
    # one is impossible the LLM rewrites it once, told why. Still wrong: those sentences are removed.
    def _checked_answer(self, prompt: str, memory: str, board: chess.Board, chessmate_color: chess.Color,
                        status: str, num_predict: int) -> str:
        messages = self.conversation.messages(prompt)
        messages[0] = {"role": "system", "content": self.system_text(board, chessmate_color, status)}
        options = {"num_predict": num_predict}
        player = not chessmate_color
        text = "".join(self.llm.stream(messages, options=options)).strip()
        bad = legality.illegal_mentions(text, board, player)
        if bad:
            problems = "\n".join(dict.fromkeys(legality.why_illegal(board, player, m) for _, m in bad))
            self._debug(f"coups impossibles proposés, nouvelle réponse : {', '.join(m.text for _, m in bad)}")
            retry = messages + [{"role": "assistant", "content": text},
                                {"role": "user", "content": RETRY.format(problems=problems)}]
            text = "".join(self.llm.stream(retry, options=options)).strip()
            bad = legality.illegal_mentions(text, board, player)
            if bad:
                self._debug(f"toujours impossibles, phrases retirées : {', '.join(m.text for _, m in bad)}")
                text = legality.without_sentences(text, [sentence for sentence, _ in bad]) or FALLBACK
        self.conversation.add(memory, text)
        return text

    def _debug(self, text: str) -> None:
        if self.debug:
            self.debug(text)

    def reset(self) -> None:
        self.conversation.reset()
