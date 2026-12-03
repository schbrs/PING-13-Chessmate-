"""Noeud ROS2 : texte ASR (français) -> LLM local Ollama -> réponse texte.

Abonnements
  /chessmate/asr/text      std_msgs/String  JSON de chessmate_voice {"text", "confidence"}
                                            (du texte brut est aussi accepté)
  /chessmate/llm/context   std_msgs/String  (optionnel) contexte de partie,
                                            ex. "Je joue les blancs. Dernier coup adverse : Cf6."
Publications
  /chessmate/llm/reply     std_msgs/String  réponse texte
Services
  ~/reset_history          std_srvs/Trigger vide l'historique de conversation
"""
import queue
import threading
import time
from collections import deque

import rclpy
from rclpy.node import Node
from std_msgs.msg import String
from std_srvs.srv import Trigger

from chessmate_llm.asr_input import parse_asr_message
from chessmate_llm.ollama_client import OllamaClient, OllamaError, resolve_host


class LlmNode(Node):
    def __init__(self):
        super().__init__('chessmate_llm')

        p = self.declare_parameter
        p('ollama_host', '')            # vide -> $CHESSMATE_OLLAMA_HOST, sinon localhost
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
        p('min_confidence', 0.0)         # ignore les transcriptions Whisper peu sûres (0 = désactivé)
        p('queue_size', 2)               # phrases en attente max (les plus anciennes sautent)
        p('error_reply', "Désolé, je n'arrive pas à réfléchir pour le moment.")
        p('input_topic', '/chessmate/asr/text')
        p('context_topic', '/chessmate/llm/context')
        p('reply_topic', '/chessmate/llm/reply')

        g = lambda n: self.get_parameter(n).value  # noqa: E731
        think = str(g('think')).lower()
        self.client = OllamaClient(
            host=resolve_host(g('ollama_host')),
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
        self.min_confidence = float(g('min_confidence'))
        self.error_reply = g('error_reply')

        self.history = deque(maxlen=2 * self.max_turns)
        self.last_exchange = 0.0
        self.game_context = ''
        self.lock = threading.Lock()
        self.jobs = queue.Queue(maxsize=max(1, int(g('queue_size'))))

        self.pub_reply = self.create_publisher(String, g('reply_topic'), 10)
        self.create_subscription(String, g('input_topic'), self.on_text, 10)
        self.create_subscription(String, g('context_topic'), self.on_context, 10)
        self.create_service(Trigger, '~/reset_history', self.on_reset)

        self.worker = threading.Thread(target=self.run_worker, daemon=True)
        self.worker.start()
        if g('warmup'):
            threading.Thread(target=self.do_warmup, daemon=True).start()

        self.get_logger().info(
            f"Prêt : {g('input_topic')} -> {self.client.model}@{self.client.host} "
            f"-> {g('reply_topic')}")

    # ---------- callbacks ROS ----------
    def on_text(self, msg):
        text = parse_asr_message(msg.data, self.min_confidence)
        if not text or len(text) < self.min_chars:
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
                    self.pub_reply.publish(String(data=self.error_reply))
                continue

            reply = raw.strip()
            with self.lock:
                self.history.append({'role': 'user', 'content': text})
                self.history.append({'role': 'assistant', 'content': reply})
                self.last_exchange = time.monotonic()
            self.get_logger().info(
                f'Réponse ({time.monotonic() - t0:.1f} s) : "{reply}"')
            if reply:
                self.pub_reply.publish(String(data=reply))


def main(args=None):
    rclpy.init(args=args)
    node = LlmNode()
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
