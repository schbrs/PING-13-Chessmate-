"""Main program: listen -> Whisper -> Mistral (Ollama) -> answer printed in the terminal.

Threads:
- listener: reads audio from the source, cuts it into sentences (VAD), queues them.
- main:     transcribes each sentence, asks the LLM, prints the streamed answer.
"""
from __future__ import annotations

import queue
import sys
import threading
import time

from chessmate_chat.config import (input_device_value, load_config, parse_args, think_value)
from chessmate_chat.llm import Conversation, LlmError, OllamaChat, TurnAssembler
from chessmate_chat.vad import FRAME_BYTES, SAMPLE_RATE


class Terminal:
    """Coloured output when printing to a real terminal."""

    def __init__(self) -> None:
        color = sys.stdout.isatty()
        self.c: dict[str, str] = {k: (v if color else "") for k, v in {
            "dim": "\033[2m", "user": "\033[1;36m", "bot": "\033[1;32m",
            "warn": "\033[33m", "err": "\033[1;31m", "end": "\033[0m"}.items()}
        self.lock = threading.Lock()

    def _print(self, text: str, style: str = "", end: str = "\n") -> None:
        with self.lock:
            print(f"{self.c.get(style, '')}{text}{self.c['end'] if style else ''}", end=end, flush=True)

    def info(self, text: str) -> None:
        self._print(f"[info] {text}", "dim")

    def warn(self, text: str) -> None:
        self._print(f"[attention] {text}", "warn")

    def error(self, text: str) -> None:
        self._print(f"[erreur] {text}", "err")

    def user(self, text: str, details: str = "") -> None:
        self._print("")
        self._print(f"Vous : {text}", "user")
        if details:
            self._print(f"       {details}", "dim")

    def bot_start(self) -> None:
        self._print("Chessmate : ", "bot", end="")

    def bot_piece(self, piece: str) -> None:
        self._print(piece, end="")

    def bot_end(self, details: str = "") -> None:
        self._print("")
        if details:
            self._print(f"       {details}", "dim")


def build_llm(cfg: dict) -> OllamaChat:
    llm = cfg["llm"]
    return OllamaChat(
        host=llm["host"], model=llm["model"], keep_alive=llm["keep_alive"],
        think=think_value(llm["think"]), timeout=float(llm["timeout_s"]),
        options={"temperature": float(llm["temperature"]),
                 "num_predict": int(llm["num_predict"]), "num_ctx": int(llm["num_ctx"])})


def answer(text: str, llm: OllamaChat, conv: Conversation, ui: Terminal, cfg: dict,
           speech_end: float | None = None, asr_details: str = "") -> str | None:
    """Ask the LLM and stream its answer to the terminal. Never raises LlmError."""
    ui.user(text, asr_details)
    ui.bot_start()
    t0 = time.monotonic()
    first = None
    parts = []
    try:
        for piece in llm.stream(conv.messages(text)):
            if first is None:
                first = time.monotonic()
            parts.append(piece)
            ui.bot_piece(piece)
    except LlmError as e:
        ui.bot_piece(cfg["llm"]["error_reply"])
        ui.bot_end()
        ui.error(str(e))
        return None
    reply = "".join(parts).strip()
    conv.add(text, reply)
    done = time.monotonic()
    timing = f"LLM : 1er mot {((first or done) - t0):.2f} s, réponse complète {done - t0:.2f} s"
    if speech_end is not None:
        timing += f" | fin de ta phrase -> 1er mot : {((first or done) - speech_end):.2f} s"
    ui.bot_end(timing)
    return reply


def run_text(llm: OllamaChat, conv: Conversation, ui: Terminal, cfg: dict) -> None:
    ui.info("Mode texte : tape une phrase puis Entrée. /reset efface la mémoire, /quit pour sortir.")
    while True:
        try:
            text = input("\n> ").strip()
        except EOFError:
            return
        if text in ("/quit", "/exit"):
            return
        if text == "/reset":
            conv.reset()
            ui.info("Mémoire de la conversation effacée.")
            continue
        if text:
            answer(text, llm, conv, ui, cfg)


def run_voice(llm: OllamaChat, conv: Conversation, ui: Terminal, cfg: dict) -> int:
    from chessmate_chat.asr import Transcriber
    from chessmate_chat.audio import LocalMic, RobotStream
    from chessmate_chat.vad import VadSegmenter

    a, v, s = cfg["audio"], cfg["vad"], cfg["asr"]
    ui.info("Chargement de Whisper ...")
    transcriber = Transcriber(model=s["model"], device=s["device"], compute_type=s["compute_type"],
                              language=s["language"], beam_size=int(s["beam_size"]),
                              initial_prompt=s["initial_prompt"],
                              max_no_speech_prob=float(s["max_no_speech_prob"]), log=ui.info)

    if a["source"] == "robot":
        source: LocalMic | RobotStream = RobotStream(a["listen_host"], int(a["listen_port"]), log=ui.info)
    else:
        source = LocalMic(device=input_device_value(a["input_device"]))
    ui.info(f"Source audio : {source.describe()}")

    utterances: queue.Queue[tuple[float, bytes, bool] | None] = queue.Queue(maxsize=3)   # (speech_end, pcm, final)
    busy = threading.Event()          # set while Chessmate is answering
    min_bytes = int(SAMPLE_RATE * 2 * int(v["min_utterance_ms"]) / 1000)
    end_silence_s = int(v["end_silence_ms"]) / 1000

    def answer_busy(text: str, speech_end: float | None = None, asr_details: str = "") -> None:
        """Answer with listening paused (unless listen_while_answering is on)."""
        busy.set()
        try:
            answer(text, llm, conv, ui, cfg, speech_end, asr_details)
        finally:
            busy.clear()

    def listen() -> None:
        seg = VadSegmenter(int(v["aggressiveness"]), end_silence_ms=int(v["end_silence_ms"]),
                           max_utterance_s=float(v["max_utterance_s"]))
        buf = bytearray()
        try:
            for chunk in source.read():
                if busy.is_set() and not a["listen_while_answering"]:
                    seg.reset()
                    buf.clear()
                    continue
                buf.extend(chunk)
                while len(buf) >= FRAME_BYTES:
                    frame = bytes(buf[:FRAME_BYTES])
                    del buf[:FRAME_BYTES]
                    utt = seg.push(frame)
                    if utt and len(utt) >= min_bytes:
                        final = not seg.last_cut_forced
                        # The VAD closes a sentence only after end_silence_ms of silence:
                        # the speaker actually stopped that long ago. A forced cut has no silence.
                        speech_end = time.monotonic() - (end_silence_s if final else 0.0)
                        try:
                            utterances.put_nowait((speech_end, utt, final))
                        except queue.Full:
                            ui.warn("Trop de phrases en attente, une phrase est ignorée.")
        except Exception as e:  # noqa: BLE001 - report audio failures instead of dying silently
            ui.error(f"Audio arrêté : {e}")
            utterances.put(None)

    threading.Thread(target=listen, daemon=True).start()
    assembler = TurnAssembler()
    ui.info("Je t'écoute : parle en français (Ctrl+C pour quitter).")

    while True:
        try:
            item = utterances.get(timeout=0.3)
        except queue.Empty:
            pending = assembler.flush_if_stale(time.monotonic())
            if pending:
                answer_busy(pending)
            continue
        if item is None:
            return 1
        speech_end, pcm, final = item
        try:
            text, conf, asr_s = transcriber.transcribe(pcm)
        except Exception as e:  # noqa: BLE001
            ui.error(f"Whisper : {e}")
            continue
        full = assembler.add(text, final, time.monotonic())
        if not full:
            continue
        details = (f"parole {len(pcm) / (2 * SAMPLE_RATE):.1f} s, Whisper {asr_s:.2f} s, "
                   f"confiance {conf:.2f}")
        answer_busy(full, speech_end=speech_end, asr_details=details)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.list_devices:
        import sounddevice as sd
        print(sd.query_devices())
        return 0
    cfg = load_config(args.config, args)
    ui = Terminal()
    llm = build_llm(cfg)
    ui.info(f"LLM : {llm.model} via {llm.host}")
    try:
        llm.check_model()
        t0 = time.monotonic()
        llm.warmup()
        ui.info(f"Modèle chargé sur le GPU ({time.monotonic() - t0:.1f} s)")
    except LlmError as e:
        ui.error(str(e))
        return 1
    conv = Conversation(cfg["llm"]["system_prompt"].strip(), int(cfg["llm"]["max_history_turns"]),
                        float(cfg["llm"]["history_timeout_s"]))
    try:
        if cfg["audio"]["source"] == "text":
            run_text(llm, conv, ui, cfg)
            return 0
        return run_voice(llm, conv, ui, cfg) or 0
    except KeyboardInterrupt:
        print()
        ui.info("Au revoir !")
        return 0
