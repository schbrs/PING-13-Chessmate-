import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    default_params = os.path.join(
        get_package_share_directory('chessmate_llm'), 'config', 'llm_params.yaml')
    return LaunchDescription([
        DeclareLaunchArgument('params_file', default_value=default_params),
        Node(
            package='chessmate_llm',
            executable='llm_node',
            name='chessmate_llm',
            output='screen',
            # IP de l'Alienware, modèle, persona... : tout se règle dans le YAML
            parameters=[LaunchConfiguration('params_file')],
        ),
    ])
