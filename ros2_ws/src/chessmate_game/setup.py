from setuptools import setup

package_name = 'chessmate_game'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],  # python-chess : apt python3-chess ou pip install chess
    zip_safe=True,
    maintainer='PING 13 Chessmate',
    maintainer_email='ping13@chessmate.local',
    description="Gestion de la partie d'échecs de Chessmate : Stockfish, analyse des coups, contexte français pour le LLM",
    license='MIT',
    tests_require=['pytest'],
    # Le noeud ROS game_node (phase B) sera ajouté ici et testé sur l'Alienware.
    entry_points={'console_scripts': []},
)
