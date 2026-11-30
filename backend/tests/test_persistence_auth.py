def test_auth_project_ownership_persistence_and_dashboard(client_for, workspace):
    db_url = f"sqlite:///{workspace / 'persist.db'}"
    client1 = client_for(database_url=db_url)

    # Unauthenticated access is blocked
    assert client1.get("/api/v1/projects").status_code == 401
    assert client1.get("/api/v1/dashboard/summary").status_code == 401

    # Register user A
    reg_a = client1.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "full_name": "Alice",
            "password": "StrongPassword123!",
        },
    )
    assert reg_a.status_code == 201
    token_a = reg_a.json()["access_token"]
    hdr_a = {"Authorization": f"Bearer {token_a}"}

    # Duplicate email rejected
    dup = client1.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "full_name": "Alice 2",
            "password": "StrongPassword123!",
        },
    )
    assert dup.status_code == 409

    # Create project & scan
    proj_dir = workspace / "repo_a"
    proj_dir.mkdir()
    src = proj_dir / "mod.py"
    src.write_text(
        "def f(a=[]):\n    try:\n        return a\n    except:\n        return []\n",
        encoding="utf-8",
    )

    proj = client1.post(
        "/api/v1/projects",
        headers=hdr_a,
        json={
            "name": "Repo A",
            "description": "Test project",
            "local_path": str(proj_dir),
        },
    )
    assert proj.status_code == 201
    proj_id = proj.json()["id"]

    # First scan
    scan1 = client1.post(
        "/api/v1/scans", headers=hdr_a, json={"project_id": proj_id}
    )
    assert scan1.status_code == 201
    scan1_id = scan1.json()["id"]

    # Second identical scan must NOT inflate open findings in dashboard
    scan2 = client1.post(
        "/api/v1/scans", headers=hdr_a, json={"project_id": proj_id}
    )
    assert scan2.status_code == 201

    dash = client1.get("/api/v1/dashboard/summary", headers=hdr_a).json()
    assert dash["total_projects"] == 1
    assert dash["total_scans"] == 2
    assert dash["open_findings"] == 2  # BD101 + BD103, not 4
    assert dash["recurring_findings"] == 2

    # Persistence across new app instance (simulating restart)
    client2 = client_for(database_url=db_url)
    me = client2.get("/api/v1/auth/me", headers=hdr_a)
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"
    findings = client2.get(
        f"/api/v1/scans/{scan1_id}/findings", headers=hdr_a
    ).json()
    assert len(findings) == 2
    detail = f"/api/v1/findings/{findings[0]['id']}"
    assert client2.get(detail, headers=hdr_a).json()["rule_id"] == findings[0]["rule_id"]
    assert client2.post(detail + "/explain", headers=hdr_a).json()["reference"].startswith("mod.py:")

    # Register user B -> cannot access user A's project or scan
    reg_b = client2.post(
        "/api/v1/auth/register",
        json={
            "email": "bob@example.com",
            "full_name": "Bob",
            "password": "StrongPassword123!",
        },
    )
    hdr_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
    assert client2.get(f"/api/v1/projects/{proj_id}", headers=hdr_b).status_code == 403
    assert client2.get(f"/api/v1/scans/{scan1_id}", headers=hdr_b).status_code == 403
    assert client2.delete(f"/api/v1/projects/{proj_id}", headers=hdr_b).status_code == 403
    assert client2.post(detail + "/explain", headers=hdr_b).status_code == 403

    # Owner can delete project
    assert client2.delete(f"/api/v1/projects/{proj_id}", headers=hdr_a).status_code == 204
    assert client2.get(f"/api/v1/projects/{proj_id}", headers=hdr_a).status_code == 404


def test_logout_revokes_only_the_current_session(client_for):
    client = client_for()
    payload = {"email": "user@example.com", "full_name": "User", "password": "sample-password"}
    first = client.post("/api/v1/auth/register", json=payload).json()["access_token"]
    second = client.post("/api/v1/auth/login", json=payload).json()["access_token"]
    hdr = {"Authorization": f"Bearer {first}"}
    assert client.post("/api/v1/auth/logout", headers=hdr).status_code == 200
    assert client_for().get("/api/v1/auth/me", headers=hdr).status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {second}"}).status_code == 200
