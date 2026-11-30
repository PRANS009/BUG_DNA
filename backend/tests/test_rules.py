import pytest

from app.intelligence.rules.catalog import RULES

CASES = {
    "F821": ("print(missing)", "missing = 1\nprint(missing)"),
    "F841": ("def f():\n unused = 1", "def f():\n used = 1\n return used"),
    "F401": ("import math", "import math\nprint(math.pi)"),
    "BD101": ("def f(x=[]): pass", "def f(x=None): pass"),
    "BD102": ("def f():\n return\n print(1)", "def f():\n print(1)\n return"),
    "BD103": ("try: pass\nexcept: raise", "try: pass\nexcept ValueError: raise"),
    "BD104": (
        "try: pass\nexcept ValueError: pass",
        "try: pass\nexcept ValueError: raise",
    ),
    "BD105": ("eval(value)", "parse(value)"),
    "BD106": ("subprocess.run(args, shell=True)", "subprocess.run(args, shell=False)"),
    "BD107": ("api_key = 'fixture-value'", "api_key = get_key()"),
    "BD108": ('db.execute(f"SELECT {field}")', 'db.execute("SELECT ?", (field,))'),
    "BD109": ("os.remove(path)", "os.stat(path)"),
    "BD110": ("def f() -> int: pass", "def f() -> int: return 0"),
    "BD111": ("x = {1: 1, 1: 2}", "x = {1: 1, 2: 2}"),
    "BD112": (
        "def f():\n a()\n b()\n c()\ndef g():\n a()\n b()\n c()",
        "def f():\n a()\n b()\n c()",
    ),
    "BD113": ("tempfile.mktemp()", "tempfile.TemporaryFile()"),
}


@pytest.mark.parametrize("code", list(RULES))
def test_detection(code, workspace, run_scan):
    path = workspace / "module.py"
    for found, source in zip([True, False], CASES[code]):
        path.write_text(source)
        report = run_scan()
        assert report["complete"], report["errors"]
        matches = [f for f in report["files"][0]["findings"] if f["rule_id"] == code]
        assert bool(matches) == found
        for f in matches:
            assert f["line"] >= 1 and f["path"] == "module.py"
            assert "fixture-value" not in str(f)


def test_disabled_rules_and_parse_failures(workspace, run_scan):
    (workspace / "ok.py").write_text("import math")
    (workspace / "broken.py").write_text("import (")
    report = run_scan(disabled_rules=["F401"])
    assert not report["complete"] and all(not f["findings"] for f in report["files"])
