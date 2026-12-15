"""Coeur du jeu d'échecs de Chessmate, en Python pur (sans ROS).

game_manager    : partie python-chess, validation des coups
engine          : Stockfish (jeu affaibli + analyse pleine force)
analyzer        : évaluation, chances de gain, qualité d'un coup
context_builder : phrases françaises pour le LLM, événements, annonces fixes
"""
