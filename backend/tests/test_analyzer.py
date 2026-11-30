def test_structure(workspace, run_scan):
    (workspace / "pkg.py").write_text("""from .sub import worker as w
import os, sys as system
@decorate()
class A(Base):
    class Inner: pass
    @classmethod
    async def run(cls, n: int = 1, /, *args, flag=True, **kwargs) -> str:
        def nested():
            w()
            target.make()()
        return str(n)
""")
    report = run_scan()
    file = report["files"][0]
    assert report["summary"] == {
        "total_files": 1,
        "parsed_files": 1,
        "skipped_files": 0,
        "failed_files": 0,
        "total_lines": 11,
        "total_functions": 2,
        "total_classes": 2,
        "total_imports": 2,
        "total_calls": 5,
        "async_functions": 1,
        "nested_functions": 1,
        "total_methods": 1,
    }
    run, nested = file["functions"]
    assert run["qualified_name"] == "A.run" and run["is_async"] and run["is_method"]
    assert (
        run["nested_functions"] == ["A.run.nested"] and nested["enclosing"] == "A.run"
    )
    assert run["decorators"] == ["classmethod"] and run["return_annotation"] == "str"
    assert [arg["kind"] for arg in run["arguments"]] == ["positional_only"] * 2 + [
        "var_positional",
        "keyword_only",
        "var_keyword",
    ]
    assert (
        run["arguments"][1]["annotation"] == "int"
        and run["arguments"][1]["default"] == "1"
    )
    assert file["classes"][0]["bases"] == ["Base"] and file["classes"][0][
        "nested_classes"
    ] == ["A.Inner"]
    assert file["classes"][0]["methods"] == ["A.run"] and file["classes"][0][
        "decorators"
    ] == ["decorate()"]
    assert file["imports"][0]["level"] == 1 and file["imports"][0]["aliases"] == [
        ["worker", "w"]
    ]
    assert file["imports"][1]["symbols"]["sys"] == "system"
    assert any(
        call["expression"] is None and call["enclosing"] == "A.run.nested"
        for call in file["calls"]
    )
    assert all(call["resolution"] == "unresolved" for call in file["calls"])
    assert all(call["end_column"] > call["column"] for call in file["calls"])
