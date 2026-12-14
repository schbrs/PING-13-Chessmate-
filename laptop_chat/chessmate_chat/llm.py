"""Ollama client (standard library only) with streamed replies, and the conversation memory."""
import json
import time
import urllib.error
import urllib.request
from collections import deque


class LlmError(RuntimeError):
    pass


class OllamaChat:
    def __init__(self, host="http://localhost:11434", model="mistral-small3.2:24b",
                 options=None, keep_alive="30m", think=None, timeout=120.0):
        self.host = host.rstrip("/")
        self.model = model
        self.options = options or {}
        self.keep_alive = keep_alive
        self.think = think          # None = not sent; False disables "thinking" models' reasoning
        self.timeout = timeout
        self.last_stats = {}

    def _request(self, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.host + path, data=data, method="POST" if data else "GET",
                                     headers={"Content-Type": "application/json"})
        try:
            return urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            raise LlmError(f"Ollama HTTP {e.code} on {path}: {body}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise LlmError(f"Ollama unreachable at {self.host}: {e}") from e

    def installed_models(self):
        try:
            with self._request("/api/tags") as resp:
                return [m["name"] for m in json.loads(resp.read().decode("utf-8"))["models"]]
        except (ValueError, KeyError, TypeError) as e:
            raise LlmError(f"unexpected answer from {self.host}/api/tags: {e}") from e

    def check_model(self):
        """Raise LlmError with a helpful message if the model is not pulled."""
        names = self.installed_models()
        wanted = self.model if ":" in self.model else self.model + ":latest"
        if wanted not in names and self.model not in names:
            raise LlmError(f"model '{self.model}' is not installed in Ollama. "
                           f"Run: ollama pull {self.model}   (installed: {', '.join(names) or 'none'})")

    def warmup(self):
        """Load the model in GPU memory now, so the first answer is not slow."""
        with self._request("/api/chat", {"model": self.model, "messages": [],
                                         "keep_alive": self.keep_alive}) as resp:
            resp.read()

    def unload(self, model=None):
        """Free the GPU memory used by a model (default: this client's model)."""
        with self._request("/api/chat", {"model": model or self.model, "messages": [], "keep_alive": 0}) as resp:
            resp.read()

    def loaded_models(self):
        """Models currently loaded by Ollama: [{'name', 'size', 'size_vram'}] (bytes).

        size_vram < size means part of the model did not fit on the GPU and runs on the CPU.
        """
        try:
            with self._request("/api/ps") as resp:
                models = json.loads(resp.read().decode("utf-8")).get("models", [])
            return [{"name": m.get("name"), "size": m.get("size", 0), "size_vram": m.get("size_vram", 0)}
                    for m in models]
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise LlmError(f"unexpected answer from {self.host}/api/ps: {e}") from e

    def stream(self, messages, fmt=None, options=None):
        """Yield the reply text piece by piece. Raises LlmError on any problem.

        fmt="json" asks Ollama for a JSON answer; options override the client's options for this call.
        """
        payload = {"model": self.model, "messages": messages, "stream": True,
                   "keep_alive": self.keep_alive, "options": {**self.options, **(options or {})}}
        if fmt:
            payload["format"] = fmt
        if self.think is not None:
            payload["think"] = self.think
        self.last_stats = {}
        with self._request("/api/chat", payload) as resp:
            for raw in resp:
                if not raw.strip():
                    continue
                try:
                    chunk = json.loads(raw.decode("utf-8"))
                except ValueError as e:
                    raise LlmError(f"invalid data from Ollama: {raw[:120]!r}") from e
                if "error" in chunk:
                    raise LlmError(f"Ollama error: {chunk['error']}")
                piece = (chunk.get("message") or {}).get("content", "")
                if piece:
                    yield piece
                if chunk.get("done"):
                    self.last_stats = {k: chunk.get(k) for k in
                                       ("eval_count", "eval_duration", "prompt_eval_count")}
                    return
        raise LlmError("Ollama closed the stream before the end of the answer")


class Conversation:
    """System prompt + the last exchanges. Forgotten after a long silence."""

    def __init__(self, system_prompt, max_turns=6, timeout_s=300.0):
        self.system_prompt = system_prompt
        self.history = deque(maxlen=2 * max_turns)
        self.timeout_s = timeout_s
        self.last_exchange = 0.0

    def messages(self, user_text, now=None):
        now = time.monotonic() if now is None else now
        if self.last_exchange and now - self.last_exchange > self.timeout_s:
            self.history.clear()
        return ([{"role": "system", "content": self.system_prompt}]
                + list(self.history) + [{"role": "user", "content": user_text}])

    def add(self, user_text, reply, now=None):
        self.history.append({"role": "user", "content": user_text})
        self.history.append({"role": "assistant", "content": reply})
        self.last_exchange = time.monotonic() if now is None else now

    def reset(self):
        self.history.clear()


class TurnAssembler:
    """Joins the pieces of a long sentence that the VAD cut at max_utterance_s.

    add() returns the complete sentence when it is finished, else None.
    flush_if_stale() releases a pending piece if no continuation came in time.
    """

    def __init__(self, wait_s=2.0):
        self.wait_s = wait_s
        self.parts = []
        self.since = 0.0

    def add(self, text, final, now):
        if text:
            self.parts.append(text)
            self.since = now
        if final and self.parts:
            return self._take()
        return None

    def flush_if_stale(self, now):
        if self.parts and now - self.since > self.wait_s:
            return self._take()
        return None

    def _take(self):
        text = " ".join(self.parts)
        self.parts = []
        return text
