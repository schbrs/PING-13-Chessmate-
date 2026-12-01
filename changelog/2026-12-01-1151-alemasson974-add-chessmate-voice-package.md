## 2026-12-01 11:51:21 — Add chessmate_voice ROS 2 package

**Author:** ALemasson974

**Summary:** Created the French voice recognition ROS 2 package described in BOOSTER_ANALYSIS.md §10, so the team can build and run it on the robot. The 23 unit tests (French chess parser + VAD segmentation) pass on a PC. The ROS nodes and Whisper still have to be run on the robot.

**Added**
- `ros2_ws/src/chessmate_voice/package.xml`, `setup.py`, `setup.cfg`, `resource/chessmate_voice` — ament_python package definition. `setup.cfg` makes `ros2 run` use the venv's Python.
- `ros2_ws/src/chessmate_voice/chessmate_voice/vad.py` — WebRTC VAD segmenter that cuts the mic stream into phrases.
- `ros2_ws/src/chessmate_voice/chessmate_voice/vocab.py` — Whisper chess prompt and French hallucination filter.
- `ros2_ws/src/chessmate_voice/chessmate_voice/asr_node.py` — mic → faster-whisper (fr) → `/chessmate/asr/text`. Muted while the robot speaks or when listening is disabled.
- `ros2_ws/src/chessmate_voice/chessmate_voice/french_chess.py` — French text → legal move / ambiguous / illegal / command / chat (pure Python).
- `ros2_ws/src/chessmate_voice/chessmate_voice/intent_node.py` — ROS wrapper publishing `/chessmate/intent`, using the latched `/chessmate/game/fen`.
- `ros2_ws/src/chessmate_voice/config/voice.yaml`, `launch/voice.launch.py` — parameters and launch file.
- `ros2_ws/src/chessmate_voice/test/test_french_chess.py`, `test/test_vad.py` — unit tests.
- `ros2_ws/src/chessmate_voice/tools/asr_quicktest.py`, `record_dataset.py`, `eval_asr.py` — quick model test, CV06 dataset recording and evaluation.
- `ros2_ws/src/chessmate_voice/README.md` — install, build, run, and topic summary.

**Changed**
- `.gitignore` — also ignores colcon output (`ros2_ws/build`, `install`, `log`) and Python caches.
- `BOOSTER_ANALYSIS.md` — §10.5 now points to the package in the repo as the reference version of the code.
