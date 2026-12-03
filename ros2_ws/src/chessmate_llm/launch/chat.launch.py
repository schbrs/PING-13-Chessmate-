"""Chaîne complète : micro -> chessmate_voice (Whisper fr) -> chessmate_llm (Ollama) -> texte.

    ros2 launch chessmate_llm chat.launch.py
    ros2 launch chessmate_llm chat.launch.py ollama_host:=http://192.168.10.50:11434
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def generate_launch_description():
    voice_launch = os.path.join(
        get_package_share_directory('chessmate_voice'), 'launch', 'voice.launch.py')
    llm_share = get_package_share_directory('chessmate_llm')
    llm_launch = os.path.join(llm_share, 'launch', 'llm.launch.py')
    llm_params = os.path.join(llm_share, 'config', 'llm_params.yaml')

    return LaunchDescription([
        DeclareLaunchArgument('llm_params_file', default_value=llm_params),
        DeclareLaunchArgument(
            'ollama_host', default_value='',
            description="Vide = valeur du YAML ; sinon ex. http://192.168.10.50:11434"),

        # Reconnaissance vocale : publie {"text", ..., "final"} sur /chessmate/asr/text
        IncludeLaunchDescription(PythonLaunchDescriptionSource(voice_launch)),

        # LLM : écoute /chessmate/asr/text, répond sur /chessmate/llm/reply
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(llm_launch),
            launch_arguments={
                'params_file': LaunchConfiguration('llm_params_file'),
                'ollama_host': LaunchConfiguration('ollama_host'),
            }.items(),
        ),
    ])
