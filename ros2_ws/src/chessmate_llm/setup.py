from glob import glob
from setuptools import setup

package_name = 'chessmate_llm'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/config', glob('config/*')),
        ('share/' + package_name + '/launch', glob('launch/*.py')),
    ],
    install_requires=['setuptools'],  # aucune dépendance pip : client HTTP en stdlib
    zip_safe=True,
    maintainer='PING 13 Chessmate',
    maintainer_email='ping13@chessmate.local',
    description='Noeud LLM local (Ollama) en français pour Chessmate',
    license='MIT',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'llm_node = chessmate_llm.llm_node:main',
            'ollama_cli = chessmate_llm.ollama_client:main',
        ],
    },
)
