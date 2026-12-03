"""Noeud ROS2 : texte ASR (français) -> LLM local Ollama -> réponse texte.

Abonnements
  /chessmate/asr/text      std_msgs/String  JSON publié par chessmate_voice
                                            {"text": ..., "final": ...} (texte brut accepté)
  /chessmate/llm/context   std_msgs/String  (optionnel) contexte de partie,
                                            ex. "Je joue les blancs. Dernier coup adverse : Cf6."
Publications
  /chessmate/llm/reply     std_msgs/String  réponse texte (balises d'action retirées)
  /chessmate/llm/actions   std_msgs/String  JSON des actions, ex. [{"cmd": "nod"}]
Services
  ~/reset_history          std_srvs/Trigger vide l'historique de conversation
"""
import json
import queue
import threading
import time
from collections import deque

import rclpy
from rclpy.node import Node
from std_msgs.msg import String
from std_srvs.srv import Trigger

from chessmate_llm.action_tags import extract_actions
from chessmate_llm.asr_input import SentenceAssembler, parse_asr_message
from chessmate_llm.ollama_client import OllamaClient, OllamaError


class LlmNode(Node):
    def __init__(self):
        super().__init__('chessmate_llm')

        p = self.declare_parameter
        p('ollama_host', '')             # à régler dans config/llm_params.yaml (IP de l'Alienware)
        p('model', 'mistral')
        p('system_prompt', 'Tu es Chessmate, un robot humanoïde qui joue aux échecs. '
                           'Réponds en français, en une ou deux phrases courtes.')
        p('max_history_turns', 6)        # nb d'échanges (question+réponse) gardés
        p('history_timeout_s', 300.0)    # oubli de l'historique après 5 min de silence
        p('timeout_s', 60.0)
        p('temperature', 0.7)
        p('num_predict', 120)            # longueur max de la réponse (tokens)
        p('keep_alive', '30m')           # garde le modèle chargé en VRAM
        p('think', 'auto')               # auto | true | false (modèles "thinking" type qwen3)
        p('warmup', True)
        p('min_chars', 2)                # ignore les transcriptions vides / parasites
        p('queue_size', 2)               # phrases en attente max (les plus anciennes sautent)
        p('partial_timeout_s', 4.0)      # envoie un morceau d'énoncé (> 8 s) si la suite ne vient pas
        p('enable_action_tags', True)
        p('error_reply', "Désolé, je n'arrive pas à réfléchir pour le moment.")
        p('input_topic', '/chessmate/asr/text')
        p('context_topic', '/chessmate/llm/context')
        p('reply_topic', '/chessmate/llm/reply')
        p('actions_topic', '/chessmate/llm/actions')

        g = lambda n: self.get_parameter(n).value  # noqa: E731
        if not str(g('ollama_host')).strip():
            raise ValueError(
                "Paramètre 'ollama_host' vide : mettre l'adresse de l'Alienware dans "
                "config/llm_params.yaml (ex. http://192.168.10.50:11434) ou lancer avec "
                "ollama_host:=http://<IP>:11434")
        think = str(g('think')).lower()
        self.client = OllamaClient(
            host=g('ollama_host'),
            model=g('model'),
            timeout=float(g('timeout_s')),
            keep_alive=g('keep_alive'),
            options={'temperature': float(g('temperature')),
                     'num_predict': int(g('num_predict'))},
            think=None if think == 'auto' else think == 'true',
        )
        self.system_prompt = g('system_prompt')
        self.max_turns = int(g('max_history_turns'))
        self.history_timeout = float(g('history_timeout_s'))
        self.min_chars = int(g('min_chars'))
        self.enable_tags = bool(g('enable_action_tags'))
        self.error_reply = g('error_reply')

        self.history = deque(maxlen=2 * self.max_turns)
        self.last_exchange = 0.0
        self.game_context = ''
        self.lock = threading.Lock()
        self.jobs = queue.Queue(maxsize=max(1, int(g('queue_size'))))
        self.assembler = SentenceAssembler(float(g('partial_timeout_s')))

        self.pub_reply = self.create_publisher(String, g('reply_topic'), 10)
        self.pub_actions = self.create_publisher(String, g('actions_topic'), 10)
        self.create_subscription(String, g('input_topic'), self.on_text, 10)
        self.create_subscription(String, g('context_topic'), self.on_context, 10)
        self.create_service(Trigger, '~/reset_history', self.on_reset)
        self.create_timer(0.5, self.on_flush_timer)

        self.worker = threading.Thread(target=self.run_worker, daemon=True)
        self.worker.start()
        if g('warmup'):
            threading.Thread(target=self.do_warmup, daemon=True).start()

        self.get_logger().info(
            f"Prêt : {g('input_topic')} -> {self.client.model}@{self.client.host} "
            f"-> {g('reply_topic')}")

    # ---------- callbacks ROS ----------
    def on_text(self, msg):
        # Ne passe au LLM que des phrases complètes (morceaux "final": false recollés).
        text, final = parse_asr_message(msg.data)
        if not final:
            self.get_logger().info(f'Morceau en attente de la suite : "{text}"')
        sentence = self.assembler.push(text, final, time.monotonic())
        if sentence:
            self.enqueue(sentence)

    def on_flush_timer(self):
        sentence = self.assembler.flush_if_stale(time.monotonic())
        if sentence:
            self.get_logger().info('Suite de la phrase jamais arrivée, envoi du morceau seul')
            self.enqueue(sentence)

    def enqueue(self, text):
        if len(text) < self.min_chars:
            return
        try:
            self.jobs.put_nowait(text)
        except queue.Full:
            dropped = self.jobs.get_nowait()
            self.get_logger().warn(f'File pleine, phrase ignorée : "{dropped}"')
            self.jobs.put_nowait(text)

    def on_context(self, msg):
        with self.lock:
            self.game_context = msg.data.strip()

    def on_reset(self, _req, res):
        with self.lock:
            self.history.clear()
        res.success = True
        res.message = 'Historique effacé'
        self.get_logger().info(res.message)
        return res

    # ---------- travail LLM (thread dédié, ne bloque pas rclpy) ----------
    def do_warmup(self):
        t0 = time.monotonic()
        try:
            self.client.warmup()
            self.get_logger().info(
                f'Modèle {self.client.model} chargé ({time.monotonic() - t0:.1f} s)')
        except OllamaError as e:
            self.get_logger().error(f'Préchargement impossible : {e}')

    def build_messages(self, user_text):
        with self.lock:
            if self.last_exchange and time.monotonic() - self.last_exchange > self.history_timeout:
                self.history.clear()
            system = self.system_prompt
            if self.game_context:
                system += f'\n\nContexte actuel de la partie : {self.game_context}'
            return ([{'role': 'system', 'content': system}]
                    + list(self.history)
                    + [{'role': 'user', 'content': user_text}])

    def run_worker(self):
        while rclpy.ok():
            try:
                text = self.jobs.get(timeout=0.5)
            except queue.Empty:
                continue
            self.get_logger().info(f'Entendu : "{text}"')
            t0 = time.monotonic()
            try:
                raw = self.client.chat(self.build_messages(text))
            except OllamaError as e:
                self.get_logger().error(str(e))
                if self.error_reply:
                    self.publish(self.error_reply, [])
                continue

            reply, actions = (extract_actions(raw) if self.enable_tags else (raw.strip(), []))
            with self.lock:
                self.history.append({'role': 'user', 'content': text})
                # on garde la réponse brute (avec balises) pour que le modèle reste cohérent
                self.history.append({'role': 'assistant', 'content': raw})
                self.last_exchange = time.monotonic()
            self.get_logger().info(
                f'Réponse ({time.monotonic() - t0:.1f} s) : "{reply}" actions={actions}')
            self.publish(reply, actions)

    def publish(self, reply, actions):
        if reply:
            self.pub_reply.publish(String(data=reply))
        if actions:
            self.pub_actions.publish(String(data=json.dumps(actions, ensure_ascii=False)))


def main(args=None):
    rclpy.init(args=args)
    try:
        node = LlmNode()
    except ValueError as e:
        print(f'[chessmate_llm] ERREUR : {e}')
        rclpy.shutdown()
        raise SystemExit(1)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
