"""Exercise the real web UI with an ephemeral repository, database and browser."""

import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def service(command, folder, env, health):
    proc = subprocess.Popen(command, cwd=ROOT / folder, env={**os.environ, **env})
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError(f"{folder} stopped")
            try:
                with urlopen(health, timeout=1):
                    break
            except (OSError, URLError):
                time.sleep(0.25)
        else:
            raise TimeoutError(health)
        yield
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_project_scan():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        project = root / "source"
        project.mkdir()
        (project / "sample.py").write_text("def collect(items=[]): return items\n")
        env = {
            "DATABASE_URL": f"sqlite:///{root / 'test.db'}",
            "SCANNER_AUTHORIZED_ROOTS": json.dumps([str(project)]),
            "AI_ENABLED": "false",
            "CORS_ORIGINS": '["http://127.0.0.1:3000"]',
        }
        with (
            service([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8000"], "backend", env, "http://127.0.0.1:8000/health"),
            service(["npm", "start", "--", "-H", "127.0.0.1", "-p", "3000"], "frontend", {}, "http://127.0.0.1:3000"),
            sync_playwright() as driver,
        ):
            browser = driver.chromium.launch()
            page = browser.new_page()
            page.goto("http://127.0.0.1:3000/register")
            page.get_by_placeholder("Ada Lovelace").fill("Browser Test")
            page.get_by_placeholder("ada@example.com").fill("fixture@example.com")
            page.locator('input[type="password"]').fill("browser-fixture-password")
            page.locator("form button").click()
            page.wait_for_url("**/dashboard")
            page.get_by_role("link", name="Projects", exact=True).first.click()
            page.get_by_placeholder("Project name").fill("Browser fixture")
            page.get_by_placeholder("Authorized local path (optional)").fill(str(project))
            page.get_by_role("button", name="Create Project").click()
            page.get_by_role("link", name="Browser fixture").click()
            page.get_by_role("button", name="Scan project").click()
            expect(page.locator("summary").filter(has_text="Mutable default argument")).to_be_visible()
            page.reload()
            expect(page.locator("summary").filter(has_text="sample.py:1")).to_be_visible()
            browser.close()


if __name__ == "__main__":
    test_project_scan()
