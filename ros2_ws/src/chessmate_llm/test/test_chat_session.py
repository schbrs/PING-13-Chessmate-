"""Niveau 1 : logique de conversation (priorités, délai, historique), sans ROS ni Ollama."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chessmate_llm.chat_session import CONTEXT_PREFIX, EVENT_PREFIX, ChatSession  # noqa: E402
from chessmate_llm.ollama_client import OllamaError  # noqa: E402


class FakeClient:
    model = 'fake'

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def chat(self, messages):
        self.calls.append(messages)
        if self.fail:
            raise OllamaError('Ollama injoignable')
        return f'réponse {len(self.calls)}'


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def make(**kwargs):
    client, clock, replies = FakeClient(kwargs.pop('fail', False)), Clock(), []
    session = ChatSession(client, 'PROMPT', clock=clock,
                          on_reply=lambda text, dt, kind: replies.append((kind, text)), **kwargs)
    return session, client, clock, replies


def drain(session):
    while session.run_once(timeout=0) is not None or session.jobs:
        pass


class ChatSessionTest(unittest.TestCase):
    def test_context_goes_into_last_message_only(self):
        session, client, _, replies = make()
        session.set_context('Tu joues les noirs. Coup 3.')
        session.on_user_text('Qui gagne ?')
        drain(session)
        messages = client.calls[0]
        self.assertEqual(messages[0], {'role': 'system', 'content': 'PROMPT'})   # prompt système intact
        last = messages[-1]['content']
        self.assertTrue(last.startswith(CONTEXT_PREFIX))
        self.assertIn('Tu joues les noirs. Coup 3.', last)
        self.assertTrue(last.endswith('\n\nQui gagne ?'))
        self.assertEqual(replies, [('user', 'réponse 1')])

    def test_no_context_means_plain_message(self):
        session, client, _, _ = make()
        session.on_user_text('Tu aimes la musique ?')
        drain(session)
        self.assertEqual(client.calls[0][-1]['content'], 'Tu aimes la musique ?')

    def test_history_stores_text_without_context(self):
        session, client, _, _ = make()
        session.set_context('Coup 1.')
        session.on_user_text('Salut')
        drain(session)
        session.set_context('Coup 2.')
        session.on_user_text('Et maintenant ?')
        drain(session)
        messages = client.calls[-1]
        self.assertEqual(messages[1], {'role': 'user', 'content': 'Salut'})
        self.assertIn('Coup 2.', messages[-1]['content'])
        self.assertNotIn('Coup 1.', str(messages))

    def test_prefix_stays_identical_between_moves(self):
        """Prompt système + historique identiques d'une requête à l'autre : Ollama peut les réutiliser."""
        session, client, clock, _ = make(comment_cooldown_s=0)
        session.set_context('Coup 1. Égalité.')
        session.on_user_text('Salut')
        drain(session)
        session.set_context('Coup 2. Le joueur a pris ton fou.')
        clock.now += 1
        session.on_event('Le joueur a pris ton fou.', 2)
        drain(session)
        first, second = client.calls
        self.assertEqual(second[0], first[0])                 # même prompt système, malgré le nouveau contexte
        self.assertEqual(second[1:3], [{'role': 'user', 'content': 'Salut'},          # historique sans contexte
                                       {'role': 'assistant', 'content': 'réponse 1'}])
        self.assertEqual(len(second), 4)                      # seul le dernier message est nouveau
        self.assertTrue(second[-1]['content'].startswith(CONTEXT_PREFIX))
        self.assertIn(EVENT_PREFIX, second[-1]['content'])

    def test_cooldown_between_spontaneous_comments(self):
        session, client, clock, _ = make(comment_cooldown_s=20)
        self.assertTrue(session.on_event('Le joueur a pris ton pion.', 1))
        drain(session)
        clock.now += 5
        self.assertFalse(session.on_event('Le joueur te met en échec.', 1))      # trop tôt
        self.assertTrue(session.on_event('C\'est une gaffe.', 2))                 # gaffe : sans attendre
        clock.now += 25
        self.assertTrue(session.on_event('Le joueur a roqué.', 1))
        drain(session)
        self.assertEqual(len(client.calls), 2)        # la gaffe a remplacé le premier événement en attente
        self.assertTrue(client.calls[0][-1]['content'].startswith(EVENT_PREFIX))

    def test_player_speech_goes_first_and_drops_events(self):
        session, client, _, _ = make()
        session.on_event('Le joueur a pris ta tour.', 2)
        session.on_user_text('Bonjour')
        drain(session)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0][-1]['content'], 'Bonjour')

    def test_user_queue_drops_oldest(self):
        session, client, _, _ = make(queue_size=2)
        for text in ('un', 'deux', 'trois'):
            session.on_user_text(text)
        drain(session)
        self.assertEqual([c[-1]['content'] for c in client.calls], ['deux', 'trois'])

    def test_newest_event_wins(self):
        session, client, clock, _ = make(comment_cooldown_s=0)
        session.on_event('premier', 2)
        clock.now += 1
        session.on_event('second', 2)
        drain(session)
        self.assertEqual(len(client.calls), 1)
        self.assertIn('second', client.calls[0][-1]['content'])

    def test_fixed_event_skips_llm(self):
        session, client, _, replies = make()
        self.assertTrue(session.on_event('Échec et mat ! J\'ai gagné.', 3, fixed=True))
        self.assertEqual(client.calls, [])
        self.assertEqual(replies, [('fixed', 'Échec et mat ! J\'ai gagné.')])

    def test_history_keeps_events_but_at_most_two(self):
        session, client, clock, _ = make(comment_cooldown_s=0, max_event_turns=2, max_history_turns=6)
        session.on_user_text('Salut')
        drain(session)
        for i in range(4):
            clock.now += 1
            session.on_event(f'événement {i}', 2)
            drain(session)
        session.on_user_text('Pourquoi ?')
        drain(session)
        history = [m['content'] for m in client.calls[-1][1:-1] if m['role'] == 'user']
        self.assertEqual(history, ['Salut', '[événement] événement 2', '[événement] événement 3'])

    def test_history_forgotten_after_timeout(self):
        session, client, clock, _ = make(history_timeout_s=300)
        session.on_user_text('Salut')
        drain(session)
        clock.now += 301
        session.on_user_text('Tu te souviens ?')
        drain(session)
        self.assertEqual(len(client.calls[-1]), 2)    # prompt système + question

    def test_error_reply_only_for_user(self):
        session, _, _, replies = make(fail=True)
        session.on_event('Le joueur a pris ta dame.', 2)
        drain(session)
        self.assertEqual(replies, [])
        session.on_user_text('Bonjour')
        drain(session)
        self.assertEqual(replies[0][0], 'error')

    def test_reset_history(self):
        session, client, _, _ = make()
        session.on_user_text('Salut')
        drain(session)
        session.reset_history()
        session.on_user_text('Re')
        drain(session)
        self.assertEqual(len(client.calls[-1]), 2)


if __name__ == '__main__':
    unittest.main()
