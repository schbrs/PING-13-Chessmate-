## 2026-12-15 13:11:01 — Installation works with a wrong laptop clock

**Author:** ALemasson974

**Summary:** The Alienware's clock is wrong, which breaks apt ("Release file is not valid yet") and HTTPS downloads (certificates look invalid). The setup script now ignores the date for apt and sets the clock right before downloading.

**Changed**
- `laptop_chat/setup_alienware.sh` — new `fix_clock` at step 0: reads the time from an Ubuntu web server over plain HTTP (curl, or wget on a fresh Ubuntu), and if the clock is off by more than 5 minutes sets it with `sudo date -s` and turns on automatic time (`timedatectl set-ntp true`). Without network it only prints how to set the time by hand. `CHESSMATE_KEEP_CLOCK=1` skips it. `apt-get update` now runs with `Acquire::Check-Valid-Until=false` and `Acquire::Check-Date=false` (package signatures are still checked). HTTPS certificate checks are deliberately NOT disabled.
- `laptop_chat/CHESS.md` — "Wrong clock on the laptop" note in the install section.
