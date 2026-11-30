import os

import pytest

from app.scanner import parser
from app.scanner.discovery import EXCLUDED


@pytest.mark.parametrize("name", sorted(EXCLUDED) + ["custom_venv", "extra"])
def test_exclusions(workspace, run_scan, name):
    folder = workspace / name
    folder.mkdir()
    if name == "custom_venv":
        (folder / "pyvenv.cfg").touch()
    (folder / "ignore.py").touch()
    child = workspace / "pkg"
    child.mkdir()
    (child / "ok.py").touch()
    (child / "other.txt").touch()
    report = run_scan(scanner_extra_exclusions=["extra"])
    assert report["complete"] and [f["path"] for f in report["files"]] == ["pkg/ok.py"]


def test_symlinks_and_fifo(workspace, run_scan, client_for):
    outside = workspace.parent / "elsewhere"
    outside.mkdir()
    (outside / "private.py").touch()
    (workspace / "alias").symlink_to(outside)
    (workspace / "link.py").symlink_to(outside / "private.py")
    os.mkfifo(workspace / "pipe.py")
    assert run_scan()["files"] == []
    status = (
        client_for()
        .post("/api/v1/scanner/scan", json={"project_path": str(workspace / "alias")})
        .status_code
    )
    assert status in (400, 403)


def test_read_race(workspace):
    (workspace / "file.py").symlink_to(workspace.parent / "missing.py")
    directory = os.open(workspace, os.O_RDONLY)
    try:
        assert parser.scan_file("file.py", directory, "file.py", 128).status == "failed"
    finally:
        os.close(directory)


def test_file_permission(workspace, run_scan, monkeypatch):
    (workspace / "no.py").touch()
    real = os.open

    def deny(name, *args, **kwargs):
        if name == "no.py":
            raise PermissionError()
        return real(name, *args, **kwargs)

    monkeypatch.setattr(os, "open", deny)
    assert run_scan()["errors"][0]["category"] == "permission"


def test_unrepresentable_filename_is_a_directory_diagnostic(
    monkeypatch, workspace, run_scan
):
    class Entry:
        name = "\udcff.py"

    class Entries:
        def __enter__(self):
            return iter([Entry()])

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(os, "scandir", lambda fd: Entries())
    report = run_scan()
    assert not report["complete"]
    assert report["errors"][0]["category"] == "encoding"
    assert report["errors"][0]["path"] == "."
