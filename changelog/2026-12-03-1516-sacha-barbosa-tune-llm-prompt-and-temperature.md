## 2026-12-03 15:16:55 — Tune LLM prompt and temperature

**Author:** Sacha Barbosa

**Summary:** After testing mistral for real (Ollama on CPU, 7-question conversation), lowered the temperature and rewrote the persona prompt to get shorter, more honest answers. Second run: off-topic and unknown-game-state answers are now correct and short; the castling explanation, "Pourquoi ?" follow-up and move notation are still not right with mistral 7B.

**Changed**
- `ros2_ws/src/chessmate_llm/config/llm_params.yaml`
  - `temperature` 0.7 → 0.3.
  - `system_prompt`:
    - one short sentence (two at most);
    - the robot addresses the player with "tu" and doesn't introduce itself in every answer;
    - no move notation (moves described in words);
    - says it doesn't know the game state instead of inventing one, and admits when it isn't sure of a rule;
    - short follow-up questions ("Pourquoi ?") refer to its previous answer;
    - off-topic questions are declined in one sentence;
    - two example exchanges show the expected tone;
    - "Booster T1" removed from the persona.
