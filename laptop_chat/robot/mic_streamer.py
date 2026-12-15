#!/usr/bin/env python3
"""Runs ON THE ROBOT (booster computer, 192.168.10.102, where the microphone is).

Records the robot's microphone and sends it to the laptop over TCP:
16 kHz, mono, signed 16-bit little-endian PCM (~32 KB/s). Reconnects automatically.

Usage (on the robot):
    bash /opt/booster/RTCCli/bin/load_device.sh        # select the mic array in PulseAudio
    python3 mic_streamer.py --host <laptop-IP> [--port 5005] [--device <pulse source>]

Only the Python standard library is needed: audio comes from `parec` (PulseAudio),
which is installed on the robot. Stop Hi Chat while streaming, or it will answer too.
"""
import argparse
import json
import shutil
import socket
import subprocess
import sys
import time

HEADER = {"format": "s16le", "rate": 16000, "channels": 1}   # must match laptop audio.py
CHUNK = 960 * 4                                               # 120 ms of audio per send


def open_recorder(device):
    if not shutil.which("parec"):
        sys.exit("parec not found: install pulseaudio-utils (sudo apt install pulseaudio-utils)")
    cmd = ["parec", "--format=s16le", "--rate=16000", "--channels=1", "--latency-msec=30"]
    if device:
        cmd.append(f"--device={device}")
    return subprocess.Popen(cmd, stdout=subprocess.PIPE)


def stream_once(host, port, device):
    """Connect, stream until the connection or the recorder fails."""
    with socket.create_connection((host, port), timeout=5) as sock:
        sock.settimeout(None)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.sendall((json.dumps(HEADER) + "\n").encode())
        print(f"Connected to {host}:{port}, streaming the microphone (Ctrl+C to stop)", flush=True)
        rec = open_recorder(device)
        try:
            while True:
                data = rec.stdout.read(CHUNK)
                if not data:
                    raise RuntimeError("parec stopped (wrong --device? run: pactl list short sources)")
                sock.sendall(data)
        finally:
            rec.terminate()


def main():
    p = argparse.ArgumentParser(description="Send the robot's microphone to the laptop")
    p.add_argument("--host", required=True, help="laptop IP, e.g. 10.42.0.1 (hotspot)")
    p.add_argument("--port", type=int, default=5005)
    p.add_argument("--device", default="", help="PulseAudio source (default: current default source)")
    args = p.parse_args()
    while True:
        try:
            stream_once(args.host, args.port, args.device)
        except KeyboardInterrupt:
            print("\nStopped.")
            return
        except (OSError, RuntimeError) as e:
            print(f"Connection problem: {e}. Retrying in 2 s ...", flush=True)
            time.sleep(2)


if __name__ == "__main__":
    main()
