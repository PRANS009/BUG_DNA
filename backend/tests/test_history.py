from app.core.config import Settings
from app.services.scan_service import ScanService


def test_lifecycle(workspace):
    engine = ScanService(Settings(scanner_authorized_roots=[workspace]))
    source = workspace / "a.py"

    def scan(data):
        source.write_text(data)
        return engine.execute(str(workspace))

    first = scan("def f(): return 1 + missing").files[0].findings[0]
    again = scan("\n\ndef f(): return 1 + missing").files[0].findings[0]
    assert first.occurrence_id != again.occurrence_id
    assert (
        first.exact_fingerprint == again.exact_fingerprint
        and first.historical_id == again.historical_id
    )
    assert (
        again.line == 3
        and again.lifecycle == "recurring"
        and again.historical_occurrences == 2
    )
    (workspace / "bad.py").write_text("if :")
    partial = scan("def f(): return 0")
    assert not partial.complete and partial.history_summary == {"open": 1}
    (workspace / "bad.py").unlink()
    assert scan("def f(): return 0").history_summary == {"resolved": 1}
    returned = scan("def f(): return 1 + missing").files[0].findings[0]
    assert (
        returned.lifecycle == "reintroduced"
        and returned.historical_id == first.historical_id
    )


def test_grouping(workspace, run_scan):
    for path in ("a.py", "b.py"):
        (workspace / path).write_text(
            "def f(): return eval(a + b)\ndef g(): return eval(a - b)"
        )
    report = run_scan()
    hits = [
        f
        for file in report["files"]
        for f in file["findings"]
        if f["rule_id"] == "BD105"
    ]
    assert len({f["historical_id"] for f in hits}) == 4
    assert len({f["similarity_group"] for f in hits}) == 1
    assert len({f["exact_fingerprint"] for f in hits}) == 2


def test_operator_and_ambiguity(workspace, run_scan):
    path = workspace / "a.py"
    path.write_text("eval(a + b)\neval(a + b)\neval(a - b)")
    hits = [f for f in run_scan()["files"][0]["findings"] if f["rule_id"] == "BD105"]
    assert hits[0]["exact_fingerprint"] != hits[2]["exact_fingerprint"]
    assert [f["lifecycle"] for f in hits] == ["ambiguous", "ambiguous", "new"]
    assert hits[0]["historical_id"] is None
