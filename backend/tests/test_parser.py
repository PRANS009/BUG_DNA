import pytest


@pytest.mark.parametrize(
    "data,status,category,lines",
    [
        (b"", "parsed", None, 0),
        (b"x = 1", "parsed", None, 1),
        (b"# coding: latin-1\nname='caf\xe9'\n", "parsed", None, 2),
        (b"\xff", "failed", "encoding", 0),
        (b"# coding: missing_codec\nx=1", "failed", "encoding", 0),
        (b"if :\n", "failed", "syntax", 1),
    ],
)
def test_parse(workspace, run_scan, data, status, category, lines):
    (workspace / "main.py").write_bytes(data)
    result = run_scan()["files"][0]
    assert result["status"] == status and result["physical_lines"] == lines
    if category:
        assert result["error"]["category"] == category
    if category == "syntax":
        assert result["error"]["line"] == 1 and result["error"]["column"] > 0


def test_no_execution(workspace, run_scan):
    marker = workspace / "executed"
    (workspace / "test.py").write_text(f"open({str(marker)!r}, 'w').close()")
    report = run_scan()
    assert report["summary"]["total_calls"] == 2
    assert not marker.exists()


def test_oversize_partial(workspace, run_scan):
    (workspace / "ok.py").touch()
    (workspace / "large.py").write_bytes(b" " * 9)
    report = run_scan(scanner_max_file_size_bytes=8)
    assert report["status"] == "partial" and report["summary"]["skipped_files"] == 1
    assert report["errors"][0]["category"] == "size"


def test_file_removed_before_open(workspace, run_scan, monkeypatch):
    import os

    path = workspace / "gone.py"
    path.touch()
    real_open = os.open

    def remove_then_open(name, *args, **kwargs):
        if name == "gone.py":
            path.unlink()
        return real_open(name, *args, **kwargs)

    monkeypatch.setattr(os, "open", remove_then_open)
    report = run_scan()
    assert not report["complete"] and report["errors"][0]["category"] == "missing"
