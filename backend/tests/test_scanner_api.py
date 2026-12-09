from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.scanner import scanner_service
from app.services.scan_service import ScanService

URL = "/api/v1/scanner/scan"


@pytest.mark.parametrize(
    "path,status", [("../", 400), ("missing", 404), ("file", 400), ("outside", 403)]
)
def test_reject(workspace, client_for, path, status):
    (workspace / "file").touch()
    target = workspace.parent if path == "outside" else str(workspace) + "/" + path
    response = client_for().post(URL, json={"project_path": str(target)})
    assert response.status_code == status and str(workspace) not in response.text


def test_retrieve(workspace, client_for):
    client = client_for()
    body = client.post(URL, json={"project_path": str(workspace)}).json()
    assert client.get(URL + "/" + body["scan_id"]).json() == body
    assert client.get(URL + "/" + str(uuid4())).status_code == 404
    assert client.get(URL + "/invalid").status_code == 422
    assert client.get("/api/v1/scanner/health").json() == {
        "status": "ok",
        "engine": "python-ast",
    }


def test_closed_by_default_and_hosted(workspace, client_for):
    for client in (
        TestClient(create_app(Settings())),
        client_for(app_env="production", auth_secret_key="test-only-" * 5),
    ):
        assert (
            client.post(URL, json={"project_path": str(workspace)}).status_code == 403
        )


def test_count_limit(workspace, run_scan):
    for name in ["a.py", "b.py"]:
        (workspace / name).touch()
    report = run_scan(scanner_max_files=1)
    assert (
        len(report["files"]) == 1 and report["errors"][-1]["category"] == "file_limit"
    )
    assert report["summary"]["total_files"] == 2


def test_deadline(workspace, run_scan, monkeypatch):
    (workspace / "a.py").touch()
    ticks = iter([0, 3, 3])
    monkeypatch.setattr(scanner_service, "monotonic", lambda: next(ticks))
    report = run_scan(scanner_timeout_seconds=1)
    assert report["status"] == "failed" and report["errors"][0]["category"] == "timeout"


def test_report_budget(workspace, client_for):
    (workspace / "a.py").write_text("do_work()\n" * 100)
    response = client_for(scanner_max_report_bytes=4096).post(
        URL, json={"project_path": str(workspace)}
    )
    assert (
        len(response.content) <= 4096
        and response.json()["errors"][0]["category"] == "report_limit"
    )


def test_expiry_capacity_and_eviction(workspace, client_for):
    client = client_for(scanner_max_stored_reports=1, scanner_report_ttl_seconds=5)
    clock = [0]
    service = ScanService(client.app.state.settings, lambda: clock[0])
    client.app.state.scanner = service
    ids = [
        client.post(URL, json={"project_path": str(workspace)}).json()["scan_id"]
        for _ in range(2)
    ]
    assert client.get(URL + "/" + ids[0]).status_code == 404
    assert client.get(URL + "/" + ids[1]).status_code == 200
    clock[0] = 5
    assert client.get(URL + "/" + ids[1]).status_code == 404
    with service.capacity:
        assert (
            client.post(URL, json={"project_path": str(workspace)}).status_code == 429
        )


def test_snippet_scan_detects_and_clears_bd101_without_execution(client_for, workspace):
    client = client_for()
    marker = workspace / "should_not_exist.txt"

    # Original homepage example triggers BD101 and never executes top-level code
    bad = client.post(
        "/api/v1/scanner/snippet",
        json={
            "filename": "collect.py",
            "code": (
                f"open({str(marker)!r}, 'w').write('ran')\n"
                "def collect(item, items=[]):\n"
                "    items.append(item)\n"
                "    return items\n"
            ),
        },
    )
    assert bad.status_code == 200
    assert not marker.exists()
    findings = bad.json()["files"][0]["findings"]
    assert any(f["rule_id"] == "BD101" and f["line"] == 2 for f in findings)

    # Fixed snippet clears BD101
    fixed = client.post(
        "/api/v1/scanner/snippet",
        json={
            "filename": "collect.py",
            "code": (
                "def collect(item, items=None):\n"
                "    if items is None:\n"
                "        items = []\n"
                "    items.append(item)\n"
                "    return items\n"
            ),
        },
    )
    assert fixed.status_code == 200
    assert fixed.json()["files"][0]["findings"] == []
