## 2026-12-01 11:32:21 — Add Booster T1 voice stack analysis

**Author:** ALemasson974

**Summary:** Analysed the `/opt/booster` backup pulled from the robot (voice, ASR, LLM, TTS, audio, ROS 2 interfaces) and wrote up the findings, with concrete options for making the T1 play chess and talk in French.

**Added**
- `BOOSTER_ANALYSIS.md` — analysis of the robot's two cloud voice pipelines (Volcengine RTC "Hi Chat" and the decoupled `booster_lui` ASR/TTS), the reusable `booster-audio` service (AEC, DOA, PCM playback), ROS 2 RPC services and topics, the LLM→action tag mechanism, why French fails, a comparison of options, the proposed CHESSMATE voice architecture with code examples (topic spy, StartAiChat call, French move parser, French LLM prompt), risks and next steps.
