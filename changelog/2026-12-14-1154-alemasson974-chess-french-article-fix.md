## 2026-12-14 11:54:13 — Chess: "prend la dame", not "prend le dame"

**Author:** ALemasson974

**Summary:** Captures of a queen or a rook were described with the wrong French article, "prend le dame". They now read "prend la dame" and "prend la tour". These words go into the LLM's prompts, so the fix applies to both chess branches.

**Changed**
- `laptop_chat/chess_game/french.py` — feminine article for the queen and the rook in `move_words`.
- `laptop_chat/tests/test_chess.py` — new check: "cavalier de c6 prend la dame en d4".
