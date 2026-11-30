def _scan_sample(client, workspace, filename: str, code: str):
    project = workspace / "proj"
    project.mkdir(exist_ok=True)
    target = project / filename
    target.write_text(code, encoding="utf-8")
    res = client.post("/api/v1/scanner/scan", json={"project_path": str(project)})
    assert res.status_code == 200
    return res.json(), target


def test_deterministic_fix_approve_apply_and_rollback(client_for, workspace):
    client = client_for()
    original = "def parse_it(raw):\n    try:\n        return int(raw)\n    except:\n        return 0\n"
    report, target = _scan_sample(client, workspace, "sample.py", original)
    finding = next(
        f for f in report["files"][0]["findings"] if f["rule_id"] == "BD103"
    )

    prop_res = client.post(
        f"/api/v1/scanner/scan/{report['scan_id']}/findings/{finding['occurrence_id']}/fix"
    )
    assert prop_res.status_code == 200
    prop = prop_res.json()
    assert prop["status"] == "proposed"
    assert prop["generation_method"] == "deterministic"
    assert prop["syntax_valid"] is True
    assert prop["applicable"] is True
    assert "except Exception:" in prop["unified_diff"]
    # File must NOT be modified on proposal
    assert target.read_text(encoding="utf-8") == original

    # Cannot apply without approval
    unapproved_apply = client.post(f"/api/v1/fixes/{prop['fix_id']}/apply")
    assert unapproved_apply.status_code == 403
    assert target.read_text(encoding="utf-8") == original

    # Wrong diff_hash rejected
    bad_approve = client.post(
        f"/api/v1/fixes/{prop['fix_id']}/approve",
        json={"diff_hash": "0" * 64},
    )
    assert bad_approve.status_code == 409

    # Exact diff_hash approval succeeds
    approve_res = client.post(
        f"/api/v1/fixes/{prop['fix_id']}/approve",
        json={"diff_hash": prop["diff_hash"]},
    )
    assert approve_res.status_code == 200
    assert approve_res.json()["status"] == "approved"

    # Apply succeeds
    apply_res = client.post(f"/api/v1/fixes/{prop['fix_id']}/apply")
    assert apply_res.status_code == 200
    assert apply_res.json()["status"] == "applied"
    assert "except Exception:" in target.read_text(encoding="utf-8")

    # Rollback restores exact original source
    rb_res = client.post(f"/api/v1/fixes/{prop['fix_id']}/rollback")
    assert rb_res.status_code == 200
    assert rb_res.json()["status"] == "rolled_back"
    assert target.read_text(encoding="utf-8") == original


def test_stale_patch_rejected_on_source_change(client_for, workspace):
    client = client_for()
    original = "def add_item(x, items=[]):\n    items.append(x)\n    return items\n"
    report, target = _scan_sample(client, workspace, "mut.py", original)
    finding = next(
        f for f in report["files"][0]["findings"] if f["rule_id"] == "BD101"
    )
    prop = client.post(
        f"/api/v1/scanner/scan/{report['scan_id']}/findings/{finding['occurrence_id']}/fix"
    ).json()
    assert prop["applicable"] is True
    assert "items=None" in prop["suggested_code"]

    # Modify source file after proposal
    target.write_text(original + "\n# modified\n", encoding="utf-8")
    stale = client.post(f"/api/v1/fixes/{prop['fix_id']}/approve", json={"diff_hash": prop["diff_hash"]})
    assert stale.status_code == 409


def test_reject_fix_prevents_approval_and_apply(client_for, workspace):
    client = client_for()
    original = "import subprocess\nsubprocess.run('echo hi', shell=True)\n"
    report, _ = _scan_sample(client, workspace, "sub.py", original)
    finding = next(
        f for f in report["files"][0]["findings"] if f["rule_id"] == "BD106"
    )
    prop = client.post(
        f"/api/v1/scanner/scan/{report['scan_id']}/findings/{finding['occurrence_id']}/fix"
    ).json()
    assert "shell=False" in prop["suggested_code"]

    rej = client.post(
        f"/api/v1/fixes/{prop['fix_id']}/reject", json={"reason": "Needs arg list"}
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"

    assert client.post(f"/api/v1/fixes/{prop['fix_id']}/approve", json={"diff_hash": prop["diff_hash"]}).status_code == 409
    assert client.post(f"/api/v1/fixes/{prop['fix_id']}/apply").status_code == 403


def test_rollback_preserves_intervening_edit(client_for, workspace):
    client = client_for()
    report, target = _scan_sample(client, workspace, "parse.py", "try:\n    pass\nexcept:\n    pass\n")
    finding = next(f for f in report["files"][0]["findings"] if f["rule_id"] == "BD103")
    proposal = client.post(f"/api/v1/scanner/scan/{report['scan_id']}/findings/{finding['occurrence_id']}/fix").json()
    url = f"/api/v1/fixes/{proposal['fix_id']}"
    assert client.post(url + "/approve").status_code == 422
    assert client.post(url + "/approve", json={"diff_hash": proposal["diff_hash"]}).status_code == 200
    assert client.post(url + "/apply").status_code == 200
    target.write_text("# separate user edit\n")
    assert client.post(url + "/rollback").status_code == 409
    assert target.read_text() == "# separate user edit\n"
