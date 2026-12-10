## 2026-12-04 11:53:22 — Ignore the master computer backup

**Author:** ALemasson974

**Summary:** `robot_backup/` (6 GB copy of `/home/master` from the robot's motion computer) contains GPG keys, keyrings, VS Code data and the robot's serial number. It is now ignored by git so it can't be committed by accident. Also added `booster_opt/`, which Sacha ignores on another branch.

**Changed**
- `.gitignore` — added `robot_backup/` and `booster_opt/`.
