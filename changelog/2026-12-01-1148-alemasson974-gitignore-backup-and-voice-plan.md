## 2026-12-01 11:48:28 — Ignore robot backup and add French voice recognition plan

**Author:** ALemasson974

**Summary:** Kept the raw robot backup (closed binaries, 4.5 GB archive, RTC credentials, serial number) out of git. Extended the Booster analysis with a ranked list of the important backup files and a step-by-step plan, with code, for French voice recognition.

**Added**
- `.gitignore` — ignores `backup_booster/`.

**Changed**
- `BOOSTER_ANALYSIS.md` — new §0.1 "Most important files in the backup" (ranked with ⭐, why each matters, what to do with it). New §10 "Voice recognition (French): implementation plan and code": architecture and design choices, a 7-step plan with "done when" criteria, robot setup commands, the full `chessmate_voice` ROS 2 package (VAD segmenter, faster-whisper ASR node, French chess move/command parser, intent node, launch/config files, unit tests that pass locally: 19 parser + 4 VAD), the topic contract for the game/TTS/LLM nodes, the CV06 test protocol with recording and evaluation scripts, troubleshooting, and phase-2 improvements. §8 and §9 updated to match.
