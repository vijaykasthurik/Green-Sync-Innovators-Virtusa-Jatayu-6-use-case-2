"""Answers the local embedding service's two requests, for a computer that does not have it.

    python e2e/specimen/embedding_stand_in.py <port>

It is no language model. It counts words, exactly as the unit tests' embedder does, so it finds a
clause that shares wording and misses one that only shares meaning. A run made with it shows that
the product works from end to end. It says nothing about how well clauses are matched.
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.knowledge.embed import DeterministicTestEmbedder  # noqa: E402

EMBEDDER = DeterministicTestEmbedder(dim=1024)


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: dict) -> None:
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802  (the name the base class calls)
        self._send({"models": [{"name": "word-counting stand-in"}]})

    def do_POST(self) -> None:  # noqa: N802
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        texts = asked["input"] if isinstance(asked["input"], list) else [asked["input"]]
        self._send({"embeddings": EMBEDDER.encode(texts)})

    def log_message(self, *args: object) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
