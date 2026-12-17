#!/usr/bin/env python3
"""Niveau 2 (Alienware, ROS 2) : teste llm_node avec les topics de la partie, sans fenêtre ni micro.

llm_node doit déjà tourner dans un autre terminal :
    ros2 launch chessmate_llm llm.launch.py params_file:=$HOME/llm_params_alienware.yaml
Puis :
    python3 tests_game/ros_event_test.py

Envoie un contexte de partie, des événements (/chessmate/llm/event) et des phrases (/chessmate/asr/text),
et vérifie les réponses sur /chessmate/llm/reply : contexte utilisé, gaffe commentée, délai entre
commentaires respecté, phrase fixe dite telle quelle, historique, remise à zéro.
"""
import json
import queue
import sys
import time

import rclpy
from rclpy.node import Node
from std_msgs.msg import String
from std_srvs.srv import Trigger

# Même forme que chessmate_game/context_builder.py : faits à la 3e personne (Chessmate / l'humain).
CONTEXT = "\n".join([
    "- Couleurs : Chessmate a les noirs, l'humain a les blancs.",
    "- Coup numéro 4.",
    "- L'humain a pris le pion de Chessmate en f7 avec sa dame, et met Chessmate en échec.",
    "- Chessmate a pris la dame de l'humain en f7 avec son roi.",
    "- Qualité du dernier coup de l'humain selon Stockfish : gaffe.",
    "- Matériel : Chessmate a 8 points de plus (pion 1, cavalier ou fou 3, tour 5, dame 9).",
    "- Pièces perdues par Chessmate : un pion. Pièces perdues par l'humain : une dame.",
    "- Qui gagne selon Stockfish : Chessmate, avec une position gagnante. "
    "Chances de gagner : Chessmate 97 %, l'humain 3 %.",
    "- C'est à l'humain de jouer.",
])
GAFFE = ("L'humain a pris le pion de Chessmate en f7 avec sa dame, et met Chessmate en échec. "
         "Selon Stockfish, c'est une gaffe : l'humain perd beaucoup de chances de gagner.")
FIXED = "Échec et mat ! J'ai gagné, merci pour cette belle partie."


class Tester(Node):
    def __init__(self):
        super().__init__('chessmate_event_tester')
        self.replies = queue.Queue()
        self.pub_ctx = self.create_publisher(String, '/chessmate/llm/context', 10)
        self.pub_evt = self.create_publisher(String, '/chessmate/llm/event', 10)
        self.pub_asr = self.create_publisher(String, '/chessmate/asr/text', 10)
        self.create_subscription(String, '/chessmate/llm/reply',
                                 lambda m: self.replies.put((time.monotonic(), m.data)), 10)
        self.reset = self.create_client(Trigger, '/chessmate_llm/reset_history')

    def spin_for(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rclpy.spin_once(self, timeout_sec=0.05)

    def wait_reply(self, timeout):
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            rclpy.spin_once(self, timeout_sec=0.05)
            try:
                stamp, text = self.replies.get_nowait()
                return stamp - start, text
            except queue.Empty:
                pass
        return None, None

    def say(self, text):
        self.pub_asr.publish(String(data=json.dumps({'text': text, 'confidence': 1.0}, ensure_ascii=False)))

    def event(self, text, priority, fixed=False):
        payload = {'text': text, 'priority': priority, 'fixed': fixed}
        self.pub_evt.publish(String(data=json.dumps(payload, ensure_ascii=False)))


def main():
    rclpy.init()
    node = Tester()
    results = []

    def check(name, ok, detail=''):
        results.append(ok)
        print(f"  [{'OK ' if ok else 'ÉCHEC'}] {name}{' : ' + detail if detail else ''}", flush=True)

    print('Attente de llm_node (abonné à /chessmate/llm/event et /chessmate/asr/text)...', flush=True)
    end = time.monotonic() + 15
    while time.monotonic() < end and (node.pub_evt.get_subscription_count() == 0
                                      or node.pub_asr.get_subscription_count() == 0
                                      or node.pub_ctx.get_subscription_count() == 0):
        node.spin_for(0.2)
    if node.pub_evt.get_subscription_count() == 0:
        print("llm_node ne s'est pas abonné à /chessmate/llm/event : est-il lancé, avec la nouvelle version "
              "(colcon build --packages-select chessmate_llm) et le même ROS_DOMAIN_ID ?")
        sys.exit(2)
    if node.reset.wait_for_service(timeout_sec=3.0):
        rclpy.spin_until_future_complete(node, node.reset.call_async(Trigger.Request()), timeout_sec=3.0)
    node.spin_for(0.5)

    print('\n1. Contexte + question', flush=True)
    node.pub_ctx.publish(String(data=CONTEXT))
    node.spin_for(0.3)
    node.say('Qui est en train de gagner ?')
    dt, text = node.wait_reply(60)
    check('réponse reçue', text is not None, f'{dt:.1f} s : {text}' if text else 'aucune réponse en 60 s')

    print('\n2. Gaffe (priorité 2) : commentée sans qu\'on parle au robot', flush=True)
    node.event(GAFFE, 2)
    dt, text = node.wait_reply(60)
    check('commentaire reçu', text is not None, f'{dt:.1f} s : {text}' if text else 'aucun commentaire en 60 s')

    print('\n3. Prise ordinaire (priorité 1) juste après : ignorée (délai de 20 s entre commentaires)', flush=True)
    node.event("L'humain a joué son cavalier de b1 en c3.", 1)
    dt, text = node.wait_reply(8)
    check('pas de commentaire', text is None, f'reçu quand même : {text}' if text else '')

    print('\n4. Phrase fixe (priorité 3, fixed) : dite telle quelle, sans LLM', flush=True)
    node.event(FIXED, 3, fixed=True)
    dt, text = node.wait_reply(5)
    check('phrase exacte', text == FIXED, f'{dt:.2f} s : {text}' if text else 'rien reçu')

    print('\n5. "Pourquoi ?" : se rapporte aux échanges précédents (historique)', flush=True)
    node.say('Pourquoi ?')
    dt, text = node.wait_reply(60)
    check('réponse reçue', text is not None, f'{dt:.1f} s : {text}' if text else 'aucune réponse en 60 s')

    print('\n6. Remise à zéro de l\'historique', flush=True)
    ok = node.reset.wait_for_service(timeout_sec=3.0)
    if ok:
        future = node.reset.call_async(Trigger.Request())
        rclpy.spin_until_future_complete(node, future, timeout_sec=5.0)
        ok = future.done() and future.result().success
    check('/chessmate_llm/reset_history', ok)

    passed = sum(results)
    print(f'\n{passed}/{len(results)} vérifications OK. Relire les réponses : français, 1-2 phrases, '
          'pas d\'émojis ni de *…*, jamais de coup conseillé.')
    node.destroy_node()
    rclpy.shutdown()
    sys.exit(0 if passed == len(results) else 1)


if __name__ == '__main__':
    main()
