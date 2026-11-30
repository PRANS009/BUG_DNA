"""Run real loopback HTTP tests against a disposable Ollama contract fixture."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import Thread
from time import sleep

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.ai.service import Hypothesis, Ollama
from app.core.config import Settings


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path == "/api/chat" and payload["stream"] is False
        mode = payload["model"]
        if mode == "timeout":
            sleep(0.5)
            return
        self.send_response(503 if mode == "unavailable" else 200)
        self.end_headers()
        content = json.dumps(
            dict.fromkeys(Hypothesis.model_fields, "fixture assertion")
        )
        if mode == "invalid":
            content = "invalid"
        self.wfile.write(
            json.dumps({"done": True, "message": {"content": content}}).encode()
        )


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for mode, error in [
                ("valid", None),
                ("invalid", ValueError),
                ("unavailable", httpx.HTTPStatusError),
                ("timeout", httpx.TimeoutException),
            ]:
                cfg = Settings(
                    ollama_base_url=f"http://127.0.0.1:{server.server_port}",
                    ai_model=mode,
                    ai_timeout_seconds=0.2,
                )
                try:
                    result = Ollama(cfg).generate({"rule": "BD101"})
                    assert (
                        error is None and result.regression_check == "fixture assertion"
                    )
                except (ValueError, httpx.HTTPError) as exc:
                    assert error and isinstance(exc, error), type(exc)
                print(mode, "passed")
        finally:
            server.shutdown()
            thread.join()
