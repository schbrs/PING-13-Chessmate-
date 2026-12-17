## 2026-12-09 13:27:33 — Let Chessmate talk about anything

**Author:** Sacha Barbosa

**Summary:** The robot should hold a normal conversation on any subject, not only chess. Removed the rule that made it refuse non-chess questions and adapted the persona and the examples, which also steered every topic back to chess. Checked with ministral-3:8b: it now answers geography, jokes and film questions naturally and still says it doesn't know the game state when it isn't given.

**Changed**
- `ros2_ws/src/chessmate_llm/config/llm_params.yaml` — `system_prompt`:
  - persona: a chess robot that also likes to chat, can talk about any subject and doesn't bring the talk back to chess;
  - the "don't know the game state" rule now only applies when asked about the game;
  - the no-gesture rule also forbids stage directions like *sourit*;
  - examples: the music answer is now a real answer, plus a general-knowledge example.

**Removed**
- The `system_prompt` rule "Si on te parle d'autre chose que des échecs, ne réponds pas à la question : dis en une phrase que tu préfères parler échecs."
