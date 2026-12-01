import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    cfg = os.path.join(get_package_share_directory("chessmate_voice"), "config", "voice.yaml")
    return LaunchDescription([
        Node(package="chessmate_voice", executable="asr_node", name="chessmate_asr",
             parameters=[cfg], output="screen"),
        Node(package="chessmate_voice", executable="intent_node", name="chessmate_intent",
             parameters=[cfg], output="screen"),
    ])
