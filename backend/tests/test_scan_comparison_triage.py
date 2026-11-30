"""Persistent comparison and triage acceptance coverage."""

from app.models.db import ScanSession


def _user_and_project(client, path, email="reviewer@example.com"):
    auth = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Reviewer",
            "password": "StrongPassword123!",
        },
    ).json()
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    project = client.post(
        "/api/v1/projects",
        headers=headers,
        json={
            "name": "comparison fixture",
            "local_path": str(path),
        },
    ).json()
    return headers, project["id"]


def _scan(client, headers, project_id):
    response = client.post(
        "/api/v1/scans", headers=headers, json={"project_id": project_id}
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_two_scan_workflow_and_triage_survive_reload(client_for, workspace):
    source = workspace / "comparison_repo"
    source.mkdir()
    (source / "app.py").write_text(
        "def persistent(items=[]):\n    return items\n\n"
        "def corrected():\n    try:\n        return 1\n    except:\n        return 2\n",
        encoding="utf-8",
    )
    (source / "danger.py").write_text(
        "import subprocess\ndef shell():\n    return subprocess.run('tool', shell=True)\n",
        encoding="utf-8",
    )
    client = client_for(database_url=f"sqlite:///{workspace / 'compare.sqlite'}")
    headers, project_id = _user_and_project(client, source)
    baseline = _scan(client, headers, project_id)

    (source / "app.py").write_text(
        "\n\n\n# moved down\ndef persistent(items=[]):\n    return items\n\n"
        "def corrected():\n    return 2\n\n"
        "def introduced():\n    return eval('1')\n",
        encoding="utf-8",
    )
    (source / "danger.py").write_text("def broken(:\n    pass\n", encoding="utf-8")
    current = _scan(client, headers, project_id)
    comparison = client.get(
        f"/api/v1/projects/{project_id}/comparison",
        headers=headers,
        params={"baseline_scan_id": baseline["id"], "current_scan_id": current["id"]},
    )
    assert comparison.status_code == 200, comparison.text
    payload = comparison.json()
    assert payload["summary"] == {
        "new": 1,
        "still_present": 1,
        "resolved": 1,
        "needs_review": 1,
    }
    rows = {row["rule_id"]: row for row in payload["results"]}
    assert rows["BD101"]["state"] == "still_present"
    assert rows["BD101"]["baseline"]["line"] < rows["BD101"]["current"]["line"]
    assert rows["BD103"]["state"] == "resolved"
    assert rows["BD105"]["state"] == "new"
    assert rows["BD106"]["state"] == "needs_review"
    assert "could not provide rule coverage" in rows["BD106"]["explanation"]

    finding_id = rows["BD101"]["current"]["finding_id"]
    updated = client.patch(
        f"/api/v1/findings/{finding_id}/triage",
        headers=headers,
        json={"status": "investigating", "note": "Reproduced locally"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "investigating"
    assert updated.json()["history"][-1]["previous_status"] is None

    restarted = client_for(database_url=f"sqlite:///{workspace / 'compare.sqlite'}")
    persisted = restarted.get(f"/api/v1/findings/{finding_id}/triage", headers=headers)
    assert persisted.status_code == 200
    assert persisted.json()["status"] == "investigating"
    assert persisted.json()["history"][0]["note"] == "Reproduced locally"


def test_duplicate_fingerprints_are_ambiguous_and_not_triageable(client_for, workspace):
    source = workspace / "duplicate_repo"
    source.mkdir()
    target = source / "dup.py"
    target.write_text("eval('1')\neval('1')\n", encoding="utf-8")
    client = client_for(database_url=f"sqlite:///{workspace / 'duplicate.sqlite'}")
    headers, project_id = _user_and_project(client, source, "duplicate@example.com")
    first = _scan(client, headers, project_id)
    second = _scan(client, headers, project_id)
    result = client.get(
        f"/api/v1/scans/{second['id']}/findings", headers=headers
    ).json()
    duplicate_ids = [item["id"] for item in result if item["rule_id"] == "BD105"]
    assert len(duplicate_ids) == 2
    assert (
        client.patch(
            f"/api/v1/findings/{duplicate_ids[0]}/triage",
            headers=headers,
            json={"status": "false_positive"},
        ).status_code
        == 409
    )
    diff = client.get(
        f"/api/v1/projects/{project_id}/comparison",
        headers=headers,
        params={"baseline_scan_id": first["id"], "current_scan_id": second["id"]},
    ).json()
    assert diff["summary"]["needs_review"] == 4


def test_legacy_metadata_and_cross_project_access_are_safe(client_for, workspace):
    source = workspace / "legacy_repo"
    source.mkdir()
    (source / "a.py").write_text(
        "def f(items=[]):\n    return items\n", encoding="utf-8"
    )
    client = client_for(database_url=f"sqlite:///{workspace / 'legacy.sqlite'}")
    headers, project_id = _user_and_project(client, source, "legacy@example.com")
    baseline = _scan(client, headers, project_id)
    (source / "a.py").write_text(
        "def f(items=[]):\n    return items\n\neval('1')\n", encoding="utf-8"
    )
    current = _scan(client, headers, project_id)
    factory = client.app.state.db_session_factory
    with factory() as db:
        db.get(ScanSession, baseline["id"]).analysis_config_json = None
        db.commit()
    diff = client.get(
        f"/api/v1/projects/{project_id}/comparison",
        headers=headers,
        params={"baseline_scan_id": baseline["id"], "current_scan_id": current["id"]},
    ).json()
    assert diff["summary"]["needs_review"] >= 1
    assert any(
        "predates stored analyzer coverage metadata" in row["explanation"]
        for row in diff["results"]
    )

    other_dir = workspace / "other_repo"
    other_dir.mkdir()
    _other_headers, other_project_id = _user_and_project(
        client, other_dir, "other@example.com"
    )
    other_scan = _scan(client, _other_headers, other_project_id)
    assert (
        client.get(
            f"/api/v1/projects/{project_id}/comparison",
            headers=headers,
            params={
                "baseline_scan_id": baseline["id"],
                "current_scan_id": other_scan["id"],
            },
        ).status_code
        == 422
    )
    assert (
        client.get(
            f"/api/v1/findings/{diff['results'][0]['id']}/triage",
            headers=_other_headers,
        ).status_code
        == 403
    )


def test_rule_configuration_change_cannot_claim_resolution(client_for, workspace):
    source = workspace / "rules_repo"
    source.mkdir()
    (source / "a.py").write_text(
        "def f(items=[]):\n    return items\n", encoding="utf-8"
    )
    database_url = f"sqlite:///{workspace / 'rules.sqlite'}"
    baseline_client = client_for(database_url=database_url)
    headers, project_id = _user_and_project(
        baseline_client, source, "rules@example.com"
    )
    baseline = _scan(baseline_client, headers, project_id)
    current_client = client_for(database_url=database_url, disabled_rules=["BD101"])
    current = _scan(current_client, headers, project_id)
    response = current_client.get(
        f"/api/v1/projects/{project_id}/comparison",
        headers=headers,
        params={"baseline_scan_id": baseline["id"], "current_scan_id": current["id"]},
    )
    assert response.status_code == 200, response.text
    review = next(
        item for item in response.json()["results"] if item["rule_id"] == "BD101"
    )
    assert review["state"] == "needs_review"
    assert "configuration or version differs" in review["explanation"]
