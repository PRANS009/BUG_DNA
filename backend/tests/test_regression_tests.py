from datetime import UTC, datetime

from app.services.test_service import TestExecutionResult as ExecutionResult


class _FakeIsolatedRunner:
    def __init__(self, status="passed", exit_code=0, output="1 passed"):
        self.status = status
        self.exit_code = exit_code
        self.output = output
        self.calls = []

    def run(self, project_path, test_filename, test_code):
        self.calls.append((project_path, test_filename, test_code))
        return ExecutionResult(
            status=self.status,
            exit_code=self.exit_code,
            output=self.output,
            executed_at=datetime.now(UTC),
        )


def test_regression_test_generation_approval_and_disabled_runner(client_for, workspace):
    client = client_for()
    project = workspace / "proj"
    project.mkdir()
    (project / "app.py").write_text(
        "def add_item(x, items=[]):\n    items.append(x)\n    return items\n",
        encoding="utf-8",
    )
    report = client.post(
        "/api/v1/scanner/scan", json={"project_path": str(project)}
    ).json()
    finding = next(
        f for f in report["files"][0]["findings"] if f["rule_id"] == "BD101"
    )

    gen = client.post(
        f"/api/v1/scanner/scan/{report['scan_id']}/findings/{finding['occurrence_id']}/tests"
    )
    assert gen.status_code == 200
    prop = gen.json()
    assert prop["status"] == "proposed"
    assert "test_add_item_does_not_share_mutable_default" in prop["test_code"]
    assert len(prop["edge_cases"]) >= 1

    # Unapproved execution must be blocked
    unapproved = client.post(f"/api/v1/tests/{prop['test_id']}/execute")
    assert unapproved.status_code == 403

    # Approve and attempt execution with default disabled runner
    approved = client.post(f"/api/v1/tests/{prop['test_id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    executed = client.post(f"/api/v1/tests/{prop['test_id']}/execute")
    assert executed.status_code == 200
    data = executed.json()
    assert data["status"] == "unavailable"
    assert data["execution_result"]["status"] == "unavailable"
    assert "disabled" in data["execution_result"]["output"].lower()


def test_regression_test_isolated_runner_captures_pass_and_fail(client_for, workspace):
    client = client_for()
    fake = _FakeIsolatedRunner(status="passed", exit_code=0, output="1 passed in 0.02s")
    client.app.state.tests.runner = fake

    project = workspace / "proj2"
    project.mkdir()
    (project / "handler.py").write_text(
        "def run(v):\n    try:\n        return int(v)\n    except:\n        return 0\n",
        encoding="utf-8",
    )
    report = client.post(
        "/api/v1/scanner/scan", json={"project_path": str(project)}
    ).json()
    finding = next(
        f for f in report["files"][0]["findings"] if f["rule_id"] == "BD103"
    )
    prop = client.post(
        f"/api/v1/scanner/scan/{report['scan_id']}/findings/{finding['occurrence_id']}/tests"
    ).json()
    client.post(f"/api/v1/tests/{prop['test_id']}/approve")
    res = client.post(f"/api/v1/tests/{prop['test_id']}/execute").json()
    assert res["status"] == "passed"
    assert res["execution_result"]["exit_code"] == 0
    assert "1 passed" in res["execution_result"]["output"]
    assert len(fake.calls) == 1


def test_runner_snapshot_contains_only_regular_python_files(workspace):
    import io
    import tarfile

    from app.core.config import Settings
    from app.services.test_service import DockerIsolatedRunner

    project = workspace / "repo"
    project.mkdir()
    (workspace / "outside.py").write_text("private = True")
    (project / "linked.py").symlink_to(workspace / "outside.py")
    (project / "linked_dir").symlink_to(workspace)
    (project / ".env").write_text("test fixture")
    (project / "module.py").write_text("value = 1")
    runner = DockerIsolatedRunner(Settings(scanner_authorized_roots=[project]))
    snapshot = runner.snapshot(project, "test_generated.py", "def test_value(): pass")
    with tarfile.open(fileobj=io.BytesIO(snapshot)) as archive:
        assert sorted(archive.getnames()) == ["module.py", "test_generated.py"]


def test_security_proposal_checks_observed_pattern(client_for, workspace):
    import ast
    import hashlib

    source = "import subprocess\nsubprocess.run(['example'], shell=True)\n"
    (workspace / "process.py").write_text(source)
    client = client_for()
    report = client.post("/api/v1/scanner/scan", json={"project_path": str(workspace)}).json()
    finding = next(f for f in report["files"][0]["findings"] if f["rule_id"] == "BD106")
    proposal = client.post(f"/api/v1/scanner/scan/{report['scan_id']}/findings/{finding['occurrence_id']}/tests").json()
    ast.parse(proposal["test_code"])
    assert finding["pattern_hash"] in proposal["test_code"]
    for text, present in [(source, True), (source.replace("shell=True", "shell=False"), False)]:
        patterns = {hashlib.sha256(ast.dump(node).encode()).hexdigest() for node in ast.walk(ast.parse(text))}
        assert (finding["pattern_hash"] in patterns) == present
