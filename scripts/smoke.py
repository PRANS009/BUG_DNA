"""Start both built services on loopback, check their public entry points, then stop them."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen
from tempfile import TemporaryDirectory

import httpx

ROOT = Path(__file__).resolve().parents[1]


def check(folder, command, path, verify, *, settings=None, exercise=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        **os.environ,
        **(settings or {}),
        "PORT": str(port),
        "HOST": "127.0.0.1",
        "DEBUG": "false",
        "NEXT_TELEMETRY_DISABLED": "1",
    }
    proc = subprocess.Popen(command, cwd=ROOT / folder, env=env)
    try:
        for _ in range(120):
            if proc.poll() is not None:
                raise RuntimeError(f"{folder} stopped during startup")
            try:
                with urlopen(f"http://127.0.0.1:{port}{path}", timeout=2) as response:
                    assert response.status == 200 and verify(response.read())
                    print(f"{folder} GET {path} returned HTTP 200", flush=True)
                    if exercise:
                        exercise(f"http://127.0.0.1:{port}")
                    return
            except URLError:
                time.sleep(0.25)
        raise TimeoutError(folder)
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def scanner_workflow(origin, workspace):
    with httpx.Client(
        base_url=origin + "/api/v1", trust_env=False, timeout=10
    ) as client:

        def scan():
            response = client.post(
                "/scanner/scan", json={"project_path": str(workspace)}
            )
            response.raise_for_status()
            return response.json()

        report = scan()
        assert report["complete"] and report["summary"]["total_functions"] == 1
        (finding,) = report["files"][0]["findings"]
        assert finding["rule_id"] == "BD101"
        url = "/scanner/scan/" + report["scan_id"]
        assert client.get(url).json() == report
        detail = url + "/findings/" + finding["occurrence_id"]
        assert client.post(detail + "/explain").json()["reference"] == "example.py:1-1"
        assert client.post(detail + "/assist", json={}).json()["status"] == "disabled"
        again = scan()
        assert again["history_summary"] == {"open": 1}
        assert again["files"][0]["findings"][0]["lifecycle"] == "recurring"
        (workspace / "example.py").write_text("def collect(items=None): return items")
        assert scan()["history_summary"] == {"resolved": 1}
        print(
            "HTTP scan, retrieval, explanation, offline assistance, recurrence and resolution passed"
        )


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        workspace = Path(directory).resolve()
        (workspace / "example.py").write_text("def collect(items=[]): return items")
        check(
            "backend",
            [sys.executable, "-m", "app"],
            "/health",
            lambda data: json.loads(data) == {"status": "ok"},
            settings={
                "SCANNER_AUTHORIZED_ROOTS": json.dumps([str(workspace)]),
                "AI_ENABLED": "false",
                "APP_ENV": "test",
                "API_V1_PREFIX": "/api/v1",
                "DISABLED_RULES": "[]",
            },
            exercise=lambda origin: scanner_workflow(origin, workspace),
        )
    check(
        "frontend",
        ["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1"],
        "/",
        lambda data: b"Discover Their DNA." in data,
    )
