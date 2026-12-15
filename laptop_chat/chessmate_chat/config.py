"""Loads chat_config.toml and applies command-line overrides."""
from __future__ import annotations

import argparse
import copy
import os
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.normpath(os.path.join(HERE, "..", "chat_config.toml"))

DEFAULTS: dict[str, dict] = {
    "audio": {"source": "local", "input_device": "", "listen_host": "0.0.0.0",
              "listen_port": 5005, "listen_while_answering": False},
    "vad": {"aggressiveness": 2, "end_silence_ms": 700, "min_utterance_ms": 400,
            "max_utterance_s": 15.0},
    "asr": {"model": "large-v3", "device": "cuda", "compute_type": "float16",
            "language": "fr", "beam_size": 5, "initial_prompt": "", "max_no_speech_prob": 0.6},
    "llm": {"host": "http://localhost:11434", "model": "mistral-small3.2:24b", "think": "auto",
            "temperature": 0.3, "num_predict": 150, "num_ctx": 4096, "keep_alive": "30m",
            "timeout_s": 120.0, "max_history_turns": 6, "history_timeout_s": 300.0,
            "error_reply": "Désolé, je n'arrive pas à réfléchir pour le moment.",
            "system_prompt": "Tu es Chessmate, un robot qui joue aux échecs. "
                             "Réponds en français, en une phrase courte."},
}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="chessmate_chat",
                                description="Speak French -> Whisper -> Mistral -> answer in the terminal")
    p.add_argument("--config", default=DEFAULT_CONFIG, help="TOML settings file")
    p.add_argument("--source", choices=["local", "robot", "text"], help="audio source")
    p.add_argument("--model", help="Ollama model, e.g. mistral-small3.2:24b")
    p.add_argument("--whisper-model", help="Whisper model, e.g. large-v3 or large-v3-turbo")
    p.add_argument("--asr-device", choices=["cuda", "cpu"], help="where Whisper runs")
    p.add_argument("--input-device", help="laptop microphone (name or index)")
    p.add_argument("--port", type=int, help="TCP port for the robot's audio")
    p.add_argument("--list-devices", action="store_true", help="list microphones and exit")
    return p.parse_args(argv)


def load_config(path: str | None, args: argparse.Namespace | None = None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    if path and os.path.isfile(path):
        with open(path, "rb") as f:
            for section, values in tomllib.load(f).items():
                cfg.setdefault(section, {}).update(values)
    if args is not None:
        overrides = {("audio", "source"): args.source, ("llm", "model"): args.model,
                     ("asr", "model"): args.whisper_model, ("asr", "device"): args.asr_device,
                     ("audio", "input_device"): args.input_device,
                     ("audio", "listen_port"): args.port}
        for (section, key), value in overrides.items():
            if value is not None:
                cfg[section][key] = value
    if cfg["asr"]["device"] == "cpu" and cfg["asr"]["compute_type"] == "float16":
        cfg["asr"]["compute_type"] = "int8"   # float16 is not available on the CPU
    return cfg


def think_value(value: object) -> bool | None:
    """'auto' -> None (not sent), 'true'/'false' (or booleans) -> bool."""
    v = str(value).strip().lower()
    return None if v == "auto" else v == "true"


def input_device_value(value: object) -> int | str | None:
    """'' -> None (default device), '3' -> 3, other text -> device name."""
    value = str(value).strip()
    if not value:
        return None
    return int(value) if value.isdigit() else value
