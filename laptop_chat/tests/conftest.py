import json
import os
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

# Make "import chessmate_chat" work from the tests folder, and let tests run without webrtcvad.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.modules.setdefault("webrtcvad", types.SimpleNamespace(Vad=lambda a: None))


class FakeOllama:
    """Tiny stand-in for Ollama. Set .reply (list of NDJSON lines as dicts or raw bytes)."""

    def __init__(self):
        self.models = ["mistral-small3.2:24b"]
        self.loaded = []           # what /api/ps returns
        self.reply = []
        self.replies = None        # optional: a function(payload) -> list of reply pieces
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, body, ctype="application/json"):
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/ps":
                    return self._send(json.dumps({"models": fake.loaded}).encode())
                self._send(json.dumps({"models": [{"name": m} for m in fake.models]}).encode())

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(payload)
                if not payload.get("stream"):
                    return self._send(b'{"done": true}')
                reply = fake.reply
                if fake.replies is not None:
                    pieces = fake.replies(payload)
                    reply = [{"message": {"content": p}, "done": False} for p in pieces]
                    reply.append({"message": {"content": ""}, "done": True, "eval_count": len(pieces)})
                lines = [r if isinstance(r, bytes) else json.dumps(r).encode() for r in reply]
                self._send(b"\n".join(lines) + b"\n", "application/x-ndjson")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, *pieces):
        self.reply = [{"message": {"content": p}, "done": False} for p in pieces]
        self.reply.append({"message": {"content": ""}, "done": True, "eval_count": len(pieces)})


@pytest.fixture
def ollama():
    fake = FakeOllama()
    yield fake
    fake.server.shutdown()
