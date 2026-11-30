"""Regression test generation, approval, and isolated execution."""

import io
import os
import shutil
import stat
import subprocess
import tarfile
from collections import OrderedDict
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Literal, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from app.scanner.discovery import EXCLUDED, discover, project_directory
from app.scanner.exceptions import ProjectError

TestStatus = Literal[
    "proposed",
    "approved",
    "passed",
    "failed",
    "unavailable",
    "error",
]


class TestGenerateRequest(BaseModel):
    fix_id: UUID | None = None


class TestExecutionResult(BaseModel):
    status: Literal["passed", "failed", "unavailable", "error"]
    exit_code: int | None = None
    output: str = ""
    executed_at: datetime


class RegressionTestProposal(BaseModel):
    test_id: UUID
    scan_id: UUID
    finding_id: UUID
    fix_id: UUID | None = None
    rule_id: str
    file_path: str
    test_filename: str
    status: TestStatus
    test_code: str
    edge_cases: list[str] = Field(default_factory=list)
    notes: str
    execution_result: TestExecutionResult | None = None
    created_at: datetime
    updated_at: datetime


class IsolatedRunner(Protocol):
    def run(self, project_path: Path, test_filename: str, test_code: str) -> TestExecutionResult: ...


class DisabledRunner:
    """Refuse host execution when no isolated container runner is configured."""

    def run(self, project_path: Path, test_filename: str, test_code: str) -> TestExecutionResult:
        return TestExecutionResult(
            status="unavailable",
            exit_code=None,
            output="Isolated test runner is not configured; direct host execution of untrusted code is disabled.",
            executed_at=datetime.now(UTC),
        )


class DockerIsolatedRunner:
    """Execute approved tests inside an ephemeral, network-disabled container."""

    def __init__(self, settings):
        self.settings = settings

    def snapshot(self, project_path, test_filename, test_code):
        """Copy bounded regular Python files through pinned directory descriptors."""
        deadline = monotonic() + self.settings.test_runner_timeout_seconds
        archive = io.BytesIO()

        def check_time():
            if monotonic() >= deadline:
                raise ProjectError(409, "Snapshot deadline reached")

        def add(tar, name, data):
            member = tarfile.TarInfo(name)
            member.size = len(data)
            member.mode = 0o600
            tar.addfile(member, io.BytesIO(data))

        with project_directory(str(project_path), self.settings.scanner_authorized_roots) as fd:
            excluded = EXCLUDED.union(self.settings.scanner_extra_exclusions)
            with tarfile.open(fileobj=archive, mode="w") as tar:
                for index, entry in enumerate(discover(fd, excluded, check_time)):
                    if not isinstance(entry, tuple) or index >= self.settings.scanner_max_files:
                        raise ProjectError(409, "Incomplete runner snapshot")
                    path, parent, name = entry
                    if path == test_filename:
                        raise ProjectError(409, "Generated test filename already exists")
                    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                    with os.fdopen(os.open(name, flags, dir_fd=parent), "rb") as file:
                        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                            raise ProjectError(409, "Source entry changed")
                        limit = self.settings.scanner_max_file_size_bytes
                        data = file.read(limit + 1)
                    if len(data) > limit or archive.tell() + len(data) > 16 * 1024 * 1024:
                        raise ProjectError(413, "Runner snapshot exceeds size limit")
                    add(tar, path, data)
                add(tar, test_filename, test_code.encode())
        return archive.getvalue()

    def run(self, project_path: Path, test_filename: str, test_code: str) -> TestExecutionResult:
        docker = shutil.which("docker")
        def result(status, output, code=None):
            return TestExecutionResult(status=status, output=output, exit_code=code, executed_at=datetime.now(UTC))

        if docker is None:
            return result("unavailable", "Docker CLI unavailable")
        name = "bugdna-" + uuid4().hex
        cmd = [
            docker, "run", "--rm", "-i", "--pull=never", "--name", name,
            "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--user=65534:65534",
            "--memory=256m", "--cpus=0.5", "--pids-limit=64", "--log-driver=none",
            "--tmpfs", "/workspace:rw,noexec,nosuid,nodev,size=32m,mode=1777",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777",
            "-w", "/workspace", "--entrypoint", "/bin/sh", self.settings.test_runner_image,
            "-c", 'tar -xf - && exec python -m pytest --disable-warnings -q "$1"', "runner", test_filename,
        ]
        try:
            archive = self.snapshot(project_path, test_filename, test_code)
            proc = subprocess.run(cmd, check=False, input=archive, timeout=self.settings.test_runner_timeout_seconds,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            subprocess.run([docker, "rm", "-f", name], timeout=10, check=False, capture_output=True)
            return result("error", "Isolated execution timed out")
        except (OSError, ProjectError):
            return result("unavailable", "Unable to prepare the isolated Python snapshot")
        if proc.returncode in (125, 126, 127):
            return result("unavailable", "Container or prebuilt runner image unavailable", proc.returncode)
        if proc.returncode == 0:
            return result("passed", "Pytest exited successfully", 0)
        return result("failed" if proc.returncode == 1 else "error",
                      f"Runner exited with status {proc.returncode}", proc.returncode)


def _module_import_name(rel_path: str) -> str:
    stem = rel_path.removesuffix(".py")
    return stem.replace("/", ".").strip(".")


def _build_test_template(finding) -> tuple[str, list[str], str]:
    mod = _module_import_name(finding.path)
    fn = finding.enclosing.split(".")[-1] if finding.enclosing else "target_function"
    rule = finding.rule_id

    if rule == "BD101":
        code = (
            f"from {mod} import {fn}\n\n\n"
            f"def test_{fn}_does_not_share_mutable_default():\n"
            f"    first = {fn}('a')\n"
            f"    second = {fn}('b')\n"
            f"    assert first is not second\n"
        )
        edges = [
            "Calling twice without optional argument",
            "Passing an explicit container still uses caller's object",
        ]
        note = "Verifies consecutive calls do not mutate a shared default container."
    else:
        # The scanner hashes ast.dump(node) without locations. This check survives line shifts.
        code = (
            "import ast\n"
            "import hashlib\n"
            "import tokenize\n\n\n"
            f"def test_{rule.lower()}_original_pattern_removed():\n"
            f"    with tokenize.open({finding.path!r}) as stream:\n"
            "        tree = ast.parse(stream.read())\n"
            "    patterns = {\n"
            "        hashlib.sha256(ast.dump(node).encode()).hexdigest()\n"
            "        for node in ast.walk(tree)\n"
            "    }\n"
            f"    assert {finding.pattern_hash!r} not in patterns\n"
        )
        edges = [
            "Check expected behavior with ordinary valid inputs",
            "Review identical AST patterns elsewhere in this file",
        ]
        note = (
            f"Checks whether the observed {rule} syntax still appears in {finding.path}. "
            "A passing structural check requires separate behavioral verification."
        )
    return code, edges, note


class TestService:
    """Manage generated regression tests, approvals, and isolated execution."""

    def __init__(self, settings, scan_service, runner: IsolatedRunner | None = None):
        self.settings = settings
        self.scan_service = scan_service
        if runner is not None:
            self.runner = runner
        elif settings.test_runner_mode == "docker":
            self.runner = DockerIsolatedRunner(settings)
        else:
            self.runner = DisabledRunner()
        self.lock = Lock()
        self.tests: OrderedDict[UUID, dict] = OrderedDict()
        self.max_tests = 200
        self.execution_slot = Lock()

    def generate(
        self, scan_id: UUID, finding_id: UUID, fix_id: UUID | None = None
    ) -> RegressionTestProposal:
        report = self.scan_service.get(scan_id)
        project_path = self.scan_service.get_project_path(scan_id)
        target_finding = None
        for file_res in report.files:
            for finding in file_res.findings:
                if finding.occurrence_id == finding_id:
                    target_finding = finding
                    break
            if target_finding:
                break
        if target_finding is None:
            raise ProjectError(404, "Finding unavailable")

        code, edges, note = _build_test_template(target_finding)
        test_id = uuid4()
        now = datetime.now(UTC)
        proposal = RegressionTestProposal(
            test_id=test_id,
            scan_id=scan_id,
            finding_id=finding_id,
            fix_id=fix_id,
            rule_id=target_finding.rule_id,
            file_path=target_finding.path,
            test_filename=f"test_bugdna_{target_finding.rule_id.lower()}_{test_id.hex[:8]}.py",
            status="proposed",
            test_code=code,
            edge_cases=edges,
            notes=note,
            created_at=now,
            updated_at=now,
        )
        with self.lock:
            while len(self.tests) >= self.max_tests:
                self.tests.popitem(last=False)
            self.tests[test_id] = {
                "proposal": proposal,
                "project_path": project_path,
            }
        return proposal

    def list_tests(self) -> list[RegressionTestProposal]:
        with self.lock:
            return [entry["proposal"] for entry in reversed(self.tests.values())]

    def get(self, test_id: UUID) -> RegressionTestProposal:
        with self.lock:
            entry = self.tests.get(test_id)
            if not entry:
                raise ProjectError(404, "Regression test proposal unavailable")
            return entry["proposal"]

    def approve(self, test_id: UUID) -> RegressionTestProposal:
        with self.lock:
            entry = self.tests.get(test_id)
            if not entry:
                raise ProjectError(404, "Regression test proposal unavailable")
            prop: RegressionTestProposal = entry["proposal"]
            if prop.status != "proposed":
                raise ProjectError(409, f"Cannot approve test in '{prop.status}' status")
            now = datetime.now(UTC)
            updated = prop.model_copy(update={"status": "approved", "updated_at": now})
            entry["proposal"] = updated
            return updated

    def execute(self, test_id: UUID) -> RegressionTestProposal:
        if not self.execution_slot.acquire(blocking=False):
            raise ProjectError(429, "Test runner is busy")
        try:
            return self._execute(test_id)
        finally:
            self.execution_slot.release()

    def _execute(self, test_id: UUID) -> RegressionTestProposal:
        with self.lock:
            entry = self.tests.get(test_id)
            if not entry:
                raise ProjectError(404, "Regression test proposal unavailable")
            prop: RegressionTestProposal = entry["proposal"]
            if prop.status != "approved":
                raise ProjectError(
                    403, "Regression test must be explicitly approved before execution"
                )
            project_path = entry["project_path"]
        if not project_path:
            raise ProjectError(400, "Project path unavailable for isolated execution")
        with project_directory(project_path, self.settings.scanner_authorized_roots):
            result = self.runner.run(
                Path(project_path).resolve(), prop.test_filename, prop.test_code
            )
        with self.lock:
            now = datetime.now(UTC)
            updated = prop.model_copy(
                update={
                    "status": result.status,
                    "execution_result": result,
                    "updated_at": now,
                }
            )
            entry["proposal"] = updated
            return updated
