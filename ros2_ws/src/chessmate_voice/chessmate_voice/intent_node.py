"""/chessmate/asr/text + /chessmate/game/fen -> /chessmate/intent (JSON in std_msgs/String)."""
import json

import chess
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import String

from chessmate_voice.french_chess import classify

MOVE_TYPES = ("move", "ambiguous", "illegal")


class IntentNode(Node):
    def __init__(self):
        super().__init__("chessmate_intent")
        self.declare_parameter("min_confidence", 0.45)
        self.min_conf = self.get_parameter("min_confidence").value
        self.board = chess.Board()
        # "Latched" topic: we receive the last FEN even if we start after the game node.
        # The game node must publish with the same TRANSIENT_LOCAL durability.
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(String, "/chessmate/game/fen", self.on_fen, latched)
        self.create_subscription(String, "/chessmate/asr/text", self.on_text, 10)
        self.pub = self.create_publisher(String, "/chessmate/intent", 10)

    def on_fen(self, msg: String):
        self.board = chess.Board(msg.data)

    def on_text(self, msg: String):
        asr = json.loads(msg.data)
        intent = classify(asr["text"], self.board)
        if intent["type"] in MOVE_TYPES and asr["confidence"] < self.min_conf:
            intent = {"type": "clarify", "reason": "low_confidence"}   # "Tu peux répéter ?"
        intent.update(text=asr["text"], confidence=asr["confidence"])
        self.pub.publish(String(data=json.dumps(intent, ensure_ascii=False)))
        self.get_logger().info(f"{asr['text']!r} -> {intent['type']} {intent.get('uci', '')}")


def main():
    rclpy.init()
    node = IntentNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
