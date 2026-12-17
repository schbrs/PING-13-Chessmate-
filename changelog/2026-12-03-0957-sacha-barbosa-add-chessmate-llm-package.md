## 2026-12-03 09:57:26 — Add chessmate_llm package

**Author:** Sacha Barbosa

**Summary:** Ajout du package ROS2 `chessmate_llm` (branche feature/llm-chat) : conversation en français avec un LLM local (Ollama sur l'Alienware).

**Added**
- Package ROS2 `chessmate_llm` : noeud `llm_node` qui écoute `/chessmate/asr/text`, interroge un LLM local
  (Ollama sur l'Alienware, via le LAN 192.168.10.x) et publie la réponse sur `/chessmate/llm/reply`.
- Persona française de partenaire d'échecs configurable dans `config/llm_params.yaml`.
- Historique de conversation court (6 échanges, oublié après 5 min) + service `~/reset_history`.
- Topic optionnel `/chessmate/llm/context` pour injecter l'état de la partie dans le prompt.
- Balises d'action Booster `【[{"cmd":"nod"}]】` retirées du texte et publiées en JSON sur `/chessmate/llm/actions`.
- Outil `ollama_cli` pour tester la liaison robot -> Alienware.

**Choix**
- LLM local (Ollama, modèle `mistral` par défaut) : pas d'API cloud payante ; Hi Chat de Booster ne gère pas le français.
- Pas de dépendance pip (client HTTP en stdlib).
- Sortie texte uniquement pour l'instant (pas de TTS).
