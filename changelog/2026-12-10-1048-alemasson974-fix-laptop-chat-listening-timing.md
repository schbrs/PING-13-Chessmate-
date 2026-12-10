## 2026-12-10 10:48:46 — Fix listening pause and speech timing in the laptop chat

**Author:** ALemasson974

**Summary:** Two fixes in the voice loop of the laptop chat: listening now pauses for every answer, and the "end of speech → first word" timing is measured from when the speaker really stopped talking.

**Changed**
- `laptop_chat/chessmate_chat/app.py`:
  - **Listening pause:** when part of a long sentence is answered on its own because no rest followed within 2 s, listening now pauses too, as `listen_while_answering = false` requires. All answers in voice mode now go through one helper, `answer_busy`.
  - **Speech timing:** the end-of-speech time no longer includes the 700 ms of silence the voice detector waits before closing a sentence, so the delay printed after each answer is no longer about 0.7 s too short. When a sentence is cut at the 15 s limit, there is no silence to remove.
