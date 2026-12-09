"""End-to-end dashboard, deduplicated drill-down, comparison, and isolation tests."""


def _auth_header(client, email: str):
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Tester",
            "password": "StrongPassword123!",
        },
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_dashboard_saved_vs_quick_scan_pagination_and_isolation(client_for, workspace):
    db_url = f"sqlite:///{workspace / 'dash_workflow.db'}"
    client = client_for(database_url=db_url)
    hdr_a = _auth_header(client, "owner@example.com")
    hdr_b = _auth_header(client, "other@example.com")

    # Quick local scan must NOT appear in authenticated dashboard history
    quick_dir = workspace / "quick_only"
    quick_dir.mkdir()
    (quick_dir / "q.py").write_text("eval('1')\n", encoding="utf-8")
    q_res = client.post("/api/v1/scanner/scan", json={"project_path": str(quick_dir)})
    assert q_res.status_code == 200
    assert client.get("/api/v1/dashboard/summary", headers=hdr_a).json()["total_scans"] == 0

    # Create 2 projects with high & medium findings
    p1_dir = workspace / "proj_one"
    p1_dir.mkdir()
    (p1_dir / "a.py").write_text(
        "import subprocess\n"
        "eval('1')\n"
        "subprocess.run('ls', shell=True)\n"
        "def f(x=[]):\n    return x\n",
        encoding="utf-8",
    )
    p2_dir = workspace / "proj_two"
    p2_dir.mkdir()
    (p2_dir / "b.py").write_text(
        "API_KEY = 'secret_fixture_value'\n"
        "def g():\n    try:\n        return 1\n    except:\n        return 0\n",
        encoding="utf-8",
    )

    p1 = client.post(
        "/api/v1/projects",
        headers=hdr_a,
        json={"name": "Alpha", "local_path": str(p1_dir)},
    ).json()
    p2 = client.post(
        "/api/v1/projects",
        headers=hdr_a,
        json={"name": "Beta", "local_path": str(p2_dir)},
    ).json()

    s1 = client.post("/api/v1/scans", headers=hdr_a, json={"project_id": p1["id"]}).json()
    # Repeat scan of unchanged Alpha must NOT duplicate open findings
    s1_repeat = client.post(
        "/api/v1/scans", headers=hdr_a, json={"project_id": p1["id"]}
    ).json()
    s2 = client.post("/api/v1/scans", headers=hdr_a, json={"project_id": p2["id"]}).json()

    summary = client.get("/api/v1/dashboard/summary", headers=hdr_a).json()
    assert summary["total_projects"] == 2
    assert summary["total_scans"] == 3
    assert summary["recent_scans"][0]["project_name"] in {"Alpha", "Beta"}

    # Critical/High drill-down: 3 unique high findings (eval, shell=True, API_KEY) across 2 projects
    page1 = client.get(
        "/api/v1/dashboard/findings",
        headers=hdr_a,
        params={"severity": "critical,high", "limit": 2, "offset": 0},
    ).json()
    page2 = client.get(
        "/api/v1/dashboard/findings",
        headers=hdr_a,
        params={"severity": "critical,high", "limit": 2, "offset": 2},
    ).json()
    assert page1["total"] == summary["critical_findings"] + summary["high_findings"]
    assert page1["total"] == 3
    assert len(page1["items"]) == 2
    assert len(page2["items"]) == 1
    all_fps = {i["fingerprint_id"] for i in page1["items"] + page2["items"]}
    assert len(all_fps) == 3

    # Older scan remains directly readable after newer scan exists
    older = client.get(f"/api/v1/scans/{s1['id']}/findings", headers=hdr_a)
    assert older.status_code == 200
    assert len(older.json()) >= 3
    assert s1_repeat["id"] != s1["id"]
    assert s2["id"] != s1["id"]

    # Cross-user isolation
    assert client.get(f"/api/v1/projects/{p1['id']}", headers=hdr_b).status_code == 403
    assert client.get(f"/api/v1/scans/{s1['id']}", headers=hdr_b).status_code == 403
    assert (
        client.get(
            "/api/v1/dashboard/findings",
            headers=hdr_b,
            params={"project_id": p1["id"]},
        ).status_code
        == 403
    )


def test_comparison_resolved_reintroduced_and_partial_coverage(client_for, workspace):
    db_url = f"sqlite:///{workspace / 'comp_reintro.db'}"
    client = client_for(database_url=db_url)
    hdr = _auth_header(client, "reintro@example.com")

    repo = workspace / "reintro_repo"
    repo.mkdir()
    target = repo / "app.py"
    target.write_text("def bad():\n    return eval('1')\n", encoding="utf-8")
    proj = client.post(
        "/api/v1/projects",
        headers=hdr,
        json={"name": "Reintro", "local_path": str(repo)},
    ).json()

    scan1 = client.post("/api/v1/scans", headers=hdr, json={"project_id": proj["id"]}).json()

    # Fix the issue in scan 2 -> resolved
    target.write_text("def bad():\n    return 1\n", encoding="utf-8")
    scan2 = client.post("/api/v1/scans", headers=hdr, json={"project_id": proj["id"]}).json()
    comp12 = client.get(
        f"/api/v1/projects/{proj['id']}/comparison",
        headers=hdr,
        params={"baseline_scan_id": scan1["id"], "current_scan_id": scan2["id"]},
    ).json()
    assert comp12["summary"]["resolved"] == 1
    assert comp12["coverage_complete"] is True

    # Reintroduce the issue in scan 3 -> reintroduced_count == 1 & state=reintroduced filter works
    target.write_text("def bad():\n    return eval('1')\n", encoding="utf-8")
    scan3 = client.post("/api/v1/scans", headers=hdr, json={"project_id": proj["id"]}).json()
    comp23 = client.get(
        f"/api/v1/projects/{proj['id']}/comparison",
        headers=hdr,
        params={
            "baseline_scan_id": scan2["id"],
            "current_scan_id": scan3["id"],
            "state": "reintroduced",
        },
    ).json()
    assert comp23["reintroduced_count"] == 1
    assert len(comp23["results"]) == 1
    assert comp23["results"][0]["rule_id"] == "BD105"

    # Partial scan (syntax error) marks coverage_complete=False and never marks missing file resolved
    target.write_text("def bad(:\n    pass\n", encoding="utf-8")
    scan4 = client.post("/api/v1/scans", headers=hdr, json={"project_id": proj["id"]}).json()
    comp34 = client.get(
        f"/api/v1/projects/{proj['id']}/comparison",
        headers=hdr,
        params={"baseline_scan_id": scan3["id"], "current_scan_id": scan4["id"]},
    ).json()
    assert comp34["coverage_complete"] is False
    assert comp34["summary"]["resolved"] == 0
    assert comp34["summary"]["needs_review"] == 1
