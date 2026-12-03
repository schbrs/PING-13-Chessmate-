import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def make_node(context):
    params = [LaunchConfiguration('params_file').perform(context)]
    # ollama_host vide = on garde la valeur du YAML ; sinon elle la remplace.
    host = LaunchConfiguration('ollama_host').perform(context).strip()
    if host:
        params.append({'ollama_host': host})
    return [Node(
        package='chessmate_llm',
        executable='llm_node',
        name='chessmate_llm',
        output='screen',
        # IP de l'Alienware, modèle, persona... : tout se règle dans le YAML
        parameters=params,
    )]


def generate_launch_description():
    default_params = os.path.join(
        get_package_share_directory('chessmate_llm'), 'config', 'llm_params.yaml')
    return LaunchDescription([
        DeclareLaunchArgument('params_file', default_value=default_params),
        DeclareLaunchArgument(
            'ollama_host', default_value='',
            description="Remplace ollama_host du YAML, ex. http://192.168.10.50:11434"),
        OpaqueFunction(function=make_node),
    ])
