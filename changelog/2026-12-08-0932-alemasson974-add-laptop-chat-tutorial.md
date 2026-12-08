## 2026-12-08 09:32:49 — Add step-by-step tutorial for the laptop chat

**Author:** ALemasson974

**Summary:** Added a tutorial for teammates who set up the laptop chat on the Alienware and the robot, with a check after every step, so they can go from a fresh Ubuntu 24.04 laptop to speaking to the robot and reading Chessmate's answer in the terminal.

**Added**
- `laptop_chat/TUTORIAL.md` — 6 parts:
  0. prerequisites;
  1. Alienware setup (driver, code, setup script, GPU check);
  2. tests without the robot (typed, laptop microphone);
  3. robot ↔ Alienware network (Wi-Fi check, hotspot or cable, firewall);
  4. robot microphone streamer;
  5. full test with a results table for the test report;
  6. daily start and going back to the robot's usual network.

  Ends with a troubleshooting table.

**Changed**
- `laptop_chat/README.md` — points first-time users to the tutorial.
