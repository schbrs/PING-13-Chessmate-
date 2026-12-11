## 2026-12-11 10:29:13 — Let Chessmate talk about any subject, not only chess

**Author:** ALemasson974

**Summary:** Mistral's rules in the laptop chat no longer refuse questions that aren't about chess. Chessmate keeps the same personality and the same short spoken answers, but now answers any question.

**Changed**
- `laptop_chat/chat_config.toml` (`[llm] system_prompt`):
  - The persona now says Chessmate is curious about everything and happy to talk about any subject.
  - The rule "if it's not about chess, don't answer and say you prefer chess" is replaced by "answer normally, with the same tone and brevity, without bringing every conversation back to chess".
  - New rule: Chessmate has no internet or news access, so for the weather, the time, news or recent results it says it can't know, instead of making something up.
  - The music example now answers the question. Added a general-knowledge example: the capital of Australia.
- `laptop_chat/README.md` — the persona is now described as based on the `chessmate_llm` prompt, not identical to it.
