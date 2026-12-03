## 2026-12-03 09:14:09 — Analyse Booster's LLMs for French

**Author:** Sacha Barbosa

**Summary:** Checked the robot backup (`booster_opt/`) for the English and Chinese LLMs and whether their architecture can be used for French. Found no LLM on the robot: "English" and "Chinese" are settings (`locale`, prompt, voice) of one Booster cloud chat service, which can answer in French but can't understand or speak it. Recommends rebuilding the same architecture with our own components.

**Added**
- `BOOSTER_LLM_FRENCH.md` — what is in the backup, how the Hi Chat pipeline and its `locale` / persona / voice settings work, what works in French and what doesn't, what to reuse, tests to run on the robot, and conclusion.

**Changed**
- `.gitignore` — added `booster_opt/` (robot backup with cloud credentials and the serial number).
