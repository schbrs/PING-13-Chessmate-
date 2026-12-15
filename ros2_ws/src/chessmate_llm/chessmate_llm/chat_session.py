"""Logique de conversation de Chessmate, sans ROS.

Partagée par llm_node (ROS 2) et par la fenêtre d'échecs CHESSMATE/chessmate.py --llm (Windows, sans ROS).

- Historique : derniers échanges avec le joueur, et au plus `max_event_turns` commentaires d'événements.
- Contexte de partie : placé au début du DERNIER message seulement, jamais dans le prompt système
  ni dans l'historique. Le début de la requête (prompt système + historique) reste donc identique
  d'un coup à l'autre, et Ollama le réutilise sans le relire : environ 3 s gagnées par réponse sur CPU.
- Phrases du joueur (on_user_text) : toujours prioritaires sur les événements.
- Événements de partie (on_event) : commentés par le LLM en une phrase, avec un délai minimal
  entre deux commentaires spontanés (`comment_cooldown_s`) ; les priorités >= 2 (erreur, gaffe)
  passent sans attendre. Un événement "fixed" (fin de partie, coup illégal, coup du robot) est dit
  tel quel, sans appeler le LLM.
"""
import threading
import time
from collections import deque
from dataclasses import dataclass, field

from chessmate_llm.ollama_client import OllamaError

EVENT_PREFIX = '[Événement de la partie]'
CONTEXT_PREFIX = "[Faits sur la partie, donnés par Stockfish. Chessmate = toi. L'humain = la personne qui te parle.]"
EVENT_HISTORY_PREFIX = '[événement]'
SKIP_COOLDOWN_PRIORITY = 2


@dataclass
class Job:
    kind: str                    # 'user' | 'event'
    text: str
    priority: int = 0
    stamp: float = 0.0


@dataclass
class Turn:
    user: str
    reply: str
    is_event: bool = False
    stamp: float = field(default_factory=time.monotonic)


def _ignore(*_args, **_kwargs):
    pass


class ChatSession:
    def __init__(self, client, system_prompt, *, max_history_turns=6, max_event_turns=2,
                 history_timeout_s=300.0, comment_cooldown_s=20.0, queue_size=2,
                 error_reply="Désolé, je n'arrive pas à réfléchir pour le moment.",
                 on_reply=None, log=None, clock=time.monotonic):
        self.client = client
        self.system_prompt = system_prompt
        self.max_turns = max(0, int(max_history_turns))
        self.max_event_turns = max(0, int(max_event_turns))
        self.history_timeout = float(history_timeout_s)
        self.comment_cooldown = float(comment_cooldown_s)
        self.queue_size = max(1, int(queue_size))
        self.error_reply = error_reply
        self.on_reply = on_reply or _ignore           # on_reply(text, seconds, kind)
        self.log = log or _ignore                     # log(level, message), level: info | warn | error
        self.clock = clock

        self.lock = threading.Condition()
        self.jobs = deque()
        self.turns = []
        self.game_context = ''
        self.last_exchange = 0.0
        self.last_comment = float('-inf')
        self.latest_event_stamp = float('-inf')
        self.running = False
        self.thread = None

    # ---------- entrées ----------
    def set_context(self, text):
        with self.lock:
            self.game_context = (text or '').strip()

    def reset_history(self):
        with self.lock:
            self.turns.clear()
            self.jobs.clear()
            self.last_comment = float('-inf')

    def on_user_text(self, text):
        """Phrase du joueur (ASR ou champ texte). Les événements en attente sont abandonnés."""
        text = (text or '').strip()
        if not text:
            return
        with self.lock:
            dropped_events = [j for j in self.jobs if j.kind == 'event']
            users = [j for j in self.jobs if j.kind == 'user']
            users.append(Job('user', text, stamp=self.clock()))
            while len(users) > self.queue_size:
                self.log('warn', f'File pleine, phrase ignorée : "{users.pop(0).text}"')
            self.jobs = deque(users)
            self.lock.notify()
        for job in dropped_events:
            self.log('info', f'Événement abandonné (le joueur parle) : "{job.text}"')

    def on_event(self, text, priority=1, fixed=False):
        """Événement de partie. Retourne True s'il sera dit, False s'il est ignoré (délai)."""
        text = (text or '').strip()
        if not text:
            return False
        now = self.clock()
        if fixed:                                     # phrase exacte : pas de LLM
            with self.lock:
                self._add_turn(Turn(f'{EVENT_HISTORY_PREFIX} {text}', text, True, now))
            self.log('info', f'Annonce : "{text}"')
            self.on_reply(text, 0.0, 'fixed')
            return True
        with self.lock:
            if priority < SKIP_COOLDOWN_PRIORITY and now - self.last_comment < self.comment_cooldown:
                self.log('info', f'Événement ignoré (délai entre commentaires) : "{text}"')
                return False
            self.last_comment = now
            self.latest_event_stamp = now
            # Seul le dernier événement compte : on retire les anciens encore en attente.
            self.jobs = deque(j for j in self.jobs if j.kind != 'event')
            self.jobs.append(Job('event', text, priority, now))
            self.lock.notify()
        return True

    # ---------- messages envoyés au LLM ----------
    def build_messages(self, job):
        with self.lock:
            if self.last_exchange and self.clock() - self.last_exchange > self.history_timeout:
                self.turns.clear()
            # Prompt système fixe + historique : préfixe stable, réutilisé par Ollama.
            messages = [{'role': 'system', 'content': self.system_prompt}]
            for turn in self.turns:
                messages.append({'role': 'user', 'content': turn.user})
                messages.append({'role': 'assistant', 'content': turn.reply})
            context = self.game_context
        if job.kind == 'event':
            content = f'{EVENT_PREFIX} {job.text} Commente en une phrase.'
        else:
            content = job.text
        if context:
            content = f'{CONTEXT_PREFIX}\n{context}\n\n{content}'
        messages.append({'role': 'user', 'content': content})
        return messages

    def _add_turn(self, turn):
        """Ajoute un échange en gardant max_turns échanges du joueur et max_event_turns événements."""
        self.turns.append(turn)
        for is_event, limit in ((True, self.max_event_turns), (False, self.max_turns)):
            same = [t for t in self.turns if t.is_event == is_event]
            for old in same[:max(0, len(same) - limit)]:
                self.turns.remove(old)
        self.last_exchange = self.clock()

    # ---------- travail ----------
    def next_job(self, timeout=0.5):
        """Prochain travail : phrases du joueur d'abord, puis le dernier événement."""
        with self.lock:
            if not self.jobs:
                self.lock.wait(timeout)
            if not self.jobs:
                return None
            for job in self.jobs:
                if job.kind == 'user':
                    self.jobs.remove(job)
                    return job
            return self.jobs.popleft()

    def process(self, job):
        """Appelle le LLM pour un travail et émet la réponse. Retourne la réponse (ou None)."""
        if job.kind == 'event' and job.stamp < self.latest_event_stamp:
            self.log('info', f'Événement périmé ignoré : "{job.text}"')
            return None
        label = 'Entendu' if job.kind == 'user' else f'Événement (priorité {job.priority})'
        self.log('info', f'{label} : "{job.text}"')
        t0 = self.clock()
        try:
            reply = (self.client.chat(self.build_messages(job)) or '').strip()
        except OllamaError as error:
            self.log('error', str(error))
            if job.kind == 'user' and self.error_reply:
                self.on_reply(self.error_reply, self.clock() - t0, 'error')
            return None
        elapsed = self.clock() - t0
        with self.lock:
            if job.kind == 'event':
                self._add_turn(Turn(f'{EVENT_HISTORY_PREFIX} {job.text}', reply, True))
            else:
                self._add_turn(Turn(job.text, reply, False))
        self.log('info', f'Réponse ({elapsed:.1f} s) : "{reply}"')
        if reply:
            self.on_reply(reply, elapsed, job.kind)
        return reply

    def run_once(self, timeout=0.5):
        job = self.next_job(timeout)
        return self.process(job) if job else None

    def warmup(self):
        t0 = self.clock()
        try:
            self.client.warmup()
            self.log('info', f'Modèle {self.client.model} chargé ({self.clock() - t0:.1f} s)')
        except OllamaError as error:
            self.log('error', f'Préchargement impossible : {error}')

    def start(self, warmup=False):
        """Lance le thread de travail (et le préchargement du modèle si warmup)."""
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        if warmup:
            threading.Thread(target=self.warmup, daemon=True).start()

    def stop(self):
        self.running = False
        with self.lock:
            self.lock.notify_all()

    def _loop(self):
        while self.running:
            try:
                self.run_once()
            except Exception as error:                # ne jamais tuer le thread de travail
                self.log('error', f'Erreur inattendue : {error!r}')
