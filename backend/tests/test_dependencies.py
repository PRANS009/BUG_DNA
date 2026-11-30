def test_dependency_graph_circular_and_impact_analysis(client_for, workspace):
    client = client_for()
    proj = workspace / "dep_proj"
    pkg = proj / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "core.py").write_text(
        "import json\nfrom pkg import service\n\nclass Base:\n    pass\n",
        encoding="utf-8",
    )
    (pkg / "service.py").write_text(
        "from pkg import core\n\nclass Child(core.Base):\n    def run(self):\n        return len([1, 2])\n",
        encoding="utf-8",
    )
    (proj / "main.py").write_text(
        "from pkg import service\n\ndef entry():\n    return service.Child()\n",
        encoding="utf-8",
    )

    report = client.post(
        "/api/v1/scanner/scan", json={"project_path": str(proj)}
    ).json()

    dep_res = client.get(
        f"/api/v1/scanner/scan/{report['scan_id']}/dependencies",
        params={"target_file": "pkg/core.py"},
    )
    assert dep_res.status_code == 200
    data = dep_res.json()

    assert "json" in data["external_dependencies"]
    assert "pkg/core.py" in data["internal_modules"]
    assert "pkg/service.py" in data["internal_modules"]
    assert "main.py" in data["internal_modules"]

    # Circular dependency between pkg/core.py and pkg/service.py
    assert len(data["circular_dependencies"]) >= 1
    flat_cycles = [item for cyc in data["circular_dependencies"] for item in cyc]
    assert "pkg/core.py" in flat_cycles
    assert "pkg/service.py" in flat_cycles

    # Impact analysis for pkg/core.py -> pkg/service.py (direct), main.py (transitive)
    impact = data["impact"]
    assert impact["target_file"] == "pkg/core.py"
    assert "pkg/service.py" in impact["directly_impacted_files"]
    assert "main.py" in impact["transitively_impacted_files"]
    assert len(data["limitations"]) >= 1

    # Confirmed vs inferred edges
    edge_kinds = {(e["kind"], e["confidence"]) for e in data["edges"]}
    assert ("imports", "confirmed") in edge_kinds
    assert ("inherits", "confirmed") in edge_kinds
    assert ("calls", "inferred") in edge_kinds
