"""Microphone -> VAD -> faster-whisper (French) -> /chessmate/asr/text (JSON in std_msgs/String).

First goal: check that the robot understands spoken French. No chess logic here."""
import json
import queue
import threading
import time

import numpy as np
import rclpy
import sounddevice as sd
from faster_whisper import WhisperModel
from rclpy.node import Node
from std_msgs.msg import Bool, String

from chessmate_voice.filters import is_hallucination
from chessmate_voice.vad import FRAME_BYTES, SAMPLE_RATE, VadSegmenter


class AsrNode(Node):
    def __init__(self):
        super().__init__("chessmate_asr")
        params = {
            "model": "small", "device": "cpu", "compute_type": "int8", "model_dir": "",
            "language": "fr", "initial_prompt": "", "beam_size": 5,
            "input_device": "", "vad_aggressiveness": 2, "end_silence_ms": 600,
            "min_utterance_ms": 400, "max_no_speech_prob": 0.6, "post_tts_holdoff_s": 0.4,
        }
        for name, default in params.items():
            self.declare_parameter(name, default)
        p = lambda name: self.get_parameter(name).value  # noqa: E731

        self.min_utt_bytes = int(SAMPLE_RATE * 2 * p("min_utterance_ms") / 1000)
        self.max_no_speech = p("max_no_speech_prob")
        self.holdoff = p("post_tts_holdoff_s")
        self.language = p("language")
        self.initial_prompt = p("initial_prompt") or None   # optional vocabulary hint for Whisper
        self.beam_size = p("beam_size")

        t0 = time.monotonic()
        self.model = WhisperModel(p("model"), device=p("device"), compute_type=p("compute_type"),
                                  download_root=p("model_dir") or None)
        self.get_logger().info(f"Whisper '{p('model')}' loaded in {time.monotonic() - t0:.1f} s")

        self.pub = self.create_publisher(String, "/chessmate/asr/text", 10)
        self.create_subscription(Bool, "/chessmate/asr/enable", self.on_enable, 10)
        self.create_subscription(Bool, "/chessmate/tts/speaking", self.on_speaking, 10)

        # State shared between the audio thread, the ROS callbacks and the ASR worker.
        self.lock = threading.Lock()
        self.enabled = True
        self.robot_speaking = False
        self.muted_until = 0.0
        self.seg = VadSegmenter(p("vad_aggressiveness"), end_silence_ms=p("end_silence_ms"))
        self.buf = bytearray()
        self.jobs = queue.Queue(maxsize=3)
        threading.Thread(target=self.worker, daemon=True).start()

        self.stream = sd.RawInputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME_BYTES // 2,
            device=p("input_device") or None, callback=self.on_audio)
        self.stream.start()
        self.get_logger().info(f"Listening ({self.language})...")

    # --- ROS callbacks -------------------------------------------------------------
    def on_enable(self, msg: Bool):
        with self.lock:
            self.enabled = msg.data
            if not msg.data:
                self.seg.reset()
                self.buf.clear()

    def on_speaking(self, msg: Bool):
        # No echo cancellation on the plain PulseAudio mic: do not listen to ourselves.
        with self.lock:
            self.robot_speaking = msg.data
            if msg.data:
                self.seg.reset()
                self.buf.clear()
            else:
                self.muted_until = time.monotonic() + self.holdoff

    # --- Audio thread (PortAudio): keep it short, no Whisper and no ROS calls here ---
    def on_audio(self, indata, frames, time_info, status):
        with self.lock:
            if not self.enabled or self.robot_speaking or time.monotonic() < self.muted_until:
                return
            self.buf.extend(bytes(indata))
            while len(self.buf) >= FRAME_BYTES:
                frame = bytes(self.buf[:FRAME_BYTES])
                del self.buf[:FRAME_BYTES]
                utterance = self.seg.push(frame)
                if utterance and len(utterance) >= self.min_utt_bytes:
                    try:
                        final = not self.seg.last_cut_forced
                        self.jobs.put_nowait((time.monotonic(), utterance, final))
                    except queue.Full:
                        self.get_logger().warn("ASR is lagging, utterance dropped")

    # --- ASR worker thread ---------------------------------------------------------
    def worker(self):
        while rclpy.ok():
            t_end, utterance, final = self.jobs.get()
            audio = np.frombuffer(utterance, dtype=np.int16).astype(np.float32) / 32768.0
            t0 = time.monotonic()
            segments, _ = self.model.transcribe(
                audio, language=self.language, beam_size=self.beam_size, temperature=0.0,
                initial_prompt=self.initial_prompt, condition_on_previous_text=False,
                vad_filter=False)
            segments = [s for s in segments if s.no_speech_prob < self.max_no_speech]  # runs here
            asr_s = time.monotonic() - t0
            text = " ".join(s.text.strip() for s in segments).strip()
            if not text or is_hallucination(text):
                self.get_logger().debug(f"dropped: {text!r}")
                continue
            confidence = float(np.exp(np.mean([s.avg_logprob for s in segments])))
            payload = {
                "text": text,
                "confidence": round(confidence, 3),
                "audio_s": round(len(audio) / SAMPLE_RATE, 2),
                "asr_s": round(asr_s, 2),
                "latency_s": round(time.monotonic() - t_end, 2),   # end of speech -> text
                # False when the VAD cut a long utterance (> 8 s): the sentence goes on in
                # the next message. Consumers (chessmate_llm) merge chunks until final=True.
                "final": final,
            }
            self.pub.publish(String(data=json.dumps(payload, ensure_ascii=False)))
            self.get_logger().info(f"[{asr_s:.2f} s] {text}  (conf {confidence:.2f})")


def main():
    rclpy.init()
    node = AsrNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.stream.stop()
        node.destroy_node()
        rclpy.try_shutdown()
