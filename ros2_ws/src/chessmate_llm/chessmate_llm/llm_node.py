"""Noeud ROS2 : texte ASR (français) -> LLM local Ollama -> réponse texte.

Abonnements
  /chessmate/asr/text      std_msgs/String  JSON de chessmate_voice {"text", "confidence"}
                                            (du texte brut est aussi accepté)
  /chessmate/llm/context   std_msgs/String  (optionnel) contexte de partie,
                                            faits à la 3e personne, ex. "- Couleurs : Chessmate a les noirs..."
  /chessmate/llm/event     std_msgs/String  JSON {"text", "priority", "fixed"} : événement de partie
                                            à commenter sans qu'on parle au robot (voir chat_session.py)
Publications
  /chessmate/llm/reply     std_msgs/String  réponse texte

Services
  ~/reset_history          std_srvs/Trigger vide l'historique de conversation

La logique de conversation (historique, priorités, délai) est dans chat_session.py, sans ROS.
"""
import json

import rclpy
from rclpy.node import Node
from std_msgs.msg import String
from std_srvs.srv import Trigger

from chessmate_llm.asr_input import parse_asr_message
from chessmate_llm.chat_session import ChatSession
from chessmate_llm.ollama_client import OllamaClient, resolve_host


def parse_event_message(data):
    """JSON {"text", "priority", "fixed"} de /chessmate/llm/event, ou texte brut (priorité 1)."""
    raw = (data or '').strip()
    if raw.startswith('{'):
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return raw, 1, False
        if not isinstance(payload, dict):
            return '', 0, False
        try:
            priority = int(payload.get('priority', 1))
        except (TypeError, ValueError):
            priority = 1
        return str(payload.get('text', '')).strip(), priority, bool(payload.get('fixed', False))
    return raw, 1, False


class LlmNode(Node):
    def __init__(self):
        super().__init__('chessmate_llm')

        p = self.declare_parameter
        p('ollama_host', '')            # vide -> $CHESSMATE_OLLAMA_HOST, sinon localhost
        p('model', 'mistral')
        p('system_prompt', 'Tu es Chessmate, un robot humanoïde qui joue aux échecs. '
                           'Réponds en français, en une ou deux phrases courtes.')
        p('max_history_turns', 6)        # nb d'échanges (question+réponse) gardés
        p('max_event_turns', 2)          # nb de commentaires d'événements gardés en plus
        p('history_timeout_s', 300.0)    # oubli de l'historique après 5 min de silence
        p('comment_cooldown_s', 20.0)    # délai min. entre deux commentaires spontanés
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
        p('event_topic', '/chessmate/llm/event')
        p('reply_topic', '/chessmate/llm/reply')

        g = lambda n: self.get_parameter(n).value  # noqa: E731
        think = str(g('think')).lower()
        client = OllamaClient(
            host=resolve_host(g('ollama_host')),
            model=g('model'),
            timeout=float(g('timeout_s')),
            keep_alive=g('keep_alive'),
            options={'temperature': float(g('temperature')),
                     'num_predict': int(g('num_predict'))},
            think=None if think == 'auto' else think == 'true',
        )
        self.min_chars = int(g('min_chars'))
        self.min_confidence = float(g('min_confidence'))

        self.pub_reply = self.create_publisher(String, g('reply_topic'), 10)
        self.session = ChatSession(
            client, g('system_prompt'),
            max_history_turns=g('max_history_turns'),
            max_event_turns=g('max_event_turns'),
            history_timeout_s=g('history_timeout_s'),
            comment_cooldown_s=g('comment_cooldown_s'),
            queue_size=g('queue_size'),
            error_reply=g('error_reply'),
            on_reply=lambda text, _dt, _kind: self.pub_reply.publish(String(data=text)),
            log=self.write_log,
        )
        self.create_subscription(String, g('input_topic'), self.on_text, 10)
        self.create_subscription(String, g('context_topic'), self.on_context, 10)
        self.create_subscription(String, g('event_topic'), self.on_event, 10)
        self.create_service(Trigger, '~/reset_history', self.on_reset)

        self.session.start(warmup=bool(g('warmup')))
        self.get_logger().info(
            f"Prêt : {g('input_topic')} + {g('event_topic')} -> {client.model}@{client.host} "
            f"-> {g('reply_topic')}")

    def write_log(self, level, message):
        logger = self.get_logger()
        {'warn': logger.warn, 'error': logger.error}.get(level, logger.info)(message)

    # ---------- callbacks ROS ----------
    def on_text(self, msg):
        text = parse_asr_message(msg.data, self.min_confidence)
        if not text or len(text) < self.min_chars:
            return
        self.session.on_user_text(text)

    def on_context(self, msg):
        self.session.set_context(msg.data)

    def on_event(self, msg):
        text, priority, fixed = parse_event_message(msg.data)
        if text:
            self.session.on_event(text, priority, fixed)

    def on_reset(self, _req, res):
        self.session.reset_history()
        res.success = True
        res.message = 'Historique effacé'
        self.get_logger().info(res.message)
        return res


def main(args=None):
    rclpy.init(args=args)
    node = LlmNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.session.stop()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
