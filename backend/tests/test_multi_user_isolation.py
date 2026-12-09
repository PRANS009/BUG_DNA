from urllib.parse import parse_qs, urlparse

import httpx

from app.core.config import Settings


def test_production_origin_derivation():
    cfg = Settings(
        _env_file=None,
        app_env="production",
        auth_secret_key="x" * 48,
        backend_origin="https://api.bugdna.example.com",
        frontend_origin="https://app.bugdna.example.com",
    )
    assert (
        cfg.github_app_redirect_uri
        == "https://api.bugdna.example.com/api/v1/github/oauth/callback"
    )
    assert any(
        str(o).rstrip("/") == "https://app.bugdna.example.com"
        for o in cfg.cors_origins
    )


def test_two_users_concurrent_isolation_across_all_resources(client_for, workspace):
    # Create two isolated project directories inside authorized workspace
    proj_a_dir = workspace / "repo_a"
    proj_b_dir = workspace / "repo_b"
    proj_a_dir.mkdir()
    proj_b_dir.mkdir()
    (proj_a_dir / "a.py").write_text(
        "import subprocess\nsubprocess.run('id', shell=True)\n", encoding="utf-8"
    )
    (proj_b_dir / "b.py").write_text(
        "def add(item, items=[]):\n    items.append(item)\n    return items\n",
        encoding="utf-8",
    )

    client = client_for(
        github_app_slug="bugdna-guardian",
        github_app_client_id="Iv1.testclientid",
        github_app_client_secret="test-client-secret",
    )

    def mock_gh(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        auth = request.headers.get("authorization", "")
        if url.endswith("/login/oauth/access_token"):
            code = parse_qs(request.content.decode())["code"][0]
            return httpx.Response(200, json={"access_token": f"tok_{code}"})
        if url.endswith("/user"):
            if "tok_code_a" in auth:
                return httpx.Response(200, json={"id": 101, "login": "user-a", "email": "a@example.com"})
            return httpx.Response(200, json={"id": 202, "login": "user-b", "email": "b@example.com"})
        if "/users/" in url and "/repos" in url:
            return httpx.Response(200, json=[])
        if url.endswith("/user/installations"):
            inst_id = 1001 if "tok_code_a" in auth else 2002
            return httpx.Response(200, json={"installations": [{"id": inst_id}]})
        if "/user/installations/1001/repositories" in url:
            return httpx.Response(
                200,
                json={"repositories": [{"id": 1101, "full_name": "user-a/secret-a", "private": True, "html_url": "https://github.com/user-a/secret-a", "default_branch": "main"}]},
            )
        if "/user/installations/2002/repositories" in url:
            return httpx.Response(
                200,
                json={"repositories": [{"id": 2202, "full_name": "user-b/secret-b", "private": True, "html_url": "https://github.com/user-b/secret-b", "default_branch": "main"}]},
            )
        if url.endswith("/repos/user-a/secret-a/pulls?state=open&per_page=30"):
            return httpx.Response(200, json=[{"number": 5, "title": "A PR", "head": {"sha": "aaaa111"}, "html_url": "https://github.com/user-a/secret-a/pull/5", "user": {"login": "user-a"}}])
        if url.endswith("/repos/user-a/secret-a/pulls/5"):
            return httpx.Response(200, json={"number": 5, "head": {"sha": "aaaa111"}})
        if url.endswith("/repos/user-a/secret-a/pulls/5/files?per_page=50"):
            return httpx.Response(200, json=[{"filename": "sec.py", "status": "modified"}])
        if "/repos/user-a/secret-a/contents/sec.py" in url:
            return httpx.Response(200, content=b"eval('1+1')\n")
        return httpx.Response(404, json={"message": f"Unmocked {url}"})

    client.app.state.github.transport = httpx.MockTransport(mock_gh)

    # Both users sign up via GitHub concurrently
    s_a = client.post("/api/v1/github/oauth/start-auth").json()
    st_a = parse_qs(urlparse(s_a["authorize_url"]).query)["state"][0]
    s_b = client.post("/api/v1/github/oauth/start-auth").json()
    st_b = parse_qs(urlparse(s_b["authorize_url"]).query)["state"][0]

    cb_a = client.get(f"/api/v1/github/oauth/callback?code=code_a&state={st_a}", follow_redirects=False)
    cb_b = client.get(f"/api/v1/github/oauth/callback?code=code_b&state={st_b}", follow_redirects=False)
    ex_a = parse_qs(urlparse(cb_a.headers["location"]).query)["github_exchange"][0]
    ex_b = parse_qs(urlparse(cb_b.headers["location"]).query)["github_exchange"][0]

    tok_a = client.post("/api/v1/github/oauth/exchange", json={"code": ex_a}).json()["access_token"]
    tok_b = client.post("/api/v1/github/oauth/exchange", json={"code": ex_b}).json()["access_token"]
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

    # Both users create projects and run scans
    pa = client.post("/api/v1/projects", headers=hdr_a, json={"name": "Proj A", "local_path": str(proj_a_dir)}).json()
    pb = client.post("/api/v1/projects", headers=hdr_b, json={"name": "Proj B", "local_path": str(proj_b_dir)}).json()

    sa = client.post("/api/v1/scans", headers=hdr_a, json={"project_id": pa["id"]}).json()
    sb = client.post("/api/v1/scans", headers=hdr_b, json={"project_id": pb["id"]}).json()

    fa = client.get(f"/api/v1/scans/{sa['id']}/findings", headers=hdr_a).json()
    assert len(fa) >= 1
    finding_a_id = fa[0]["id"]

    # User A analyzes PR in user-a/secret-a
    pr_a = client.post(
        "/api/v1/github/pr/analyze-remote",
        headers=hdr_a,
        json={"repo_full_name": "user-a/secret-a", "pr_number": 5},
    ).json()

    # Cross-user isolation checks (User B tries to access User A's IDs)
    assert client.get(f"/api/v1/projects/{pa['id']}", headers=hdr_b).status_code in (403, 404)
    assert client.patch(f"/api/v1/projects/{pa['id']}", headers=hdr_b, json={"name": "Hijack"}).status_code in (403, 404)
    assert client.delete(f"/api/v1/projects/{pa['id']}", headers=hdr_b).status_code in (403, 404)
    assert client.get(f"/api/v1/projects/{pa['id']}/scans", headers=hdr_b).status_code in (403, 404)
    assert client.get(f"/api/v1/scans/{sa['id']}/findings", headers=hdr_b).status_code in (403, 404)
    assert client.get(f"/api/v1/projects/{pa['id']}/comparison", headers=hdr_b).status_code in (403, 404)
    assert client.get(f"/api/v1/findings/{finding_a_id}/triage", headers=hdr_b).status_code in (403, 404)
    assert client.patch(f"/api/v1/findings/{finding_a_id}/triage", headers=hdr_b, json={"status": "accepted_risk"}).status_code in (403, 404)

    # Dashboard findings only return own findings
    dash_b = client.get("/api/v1/dashboard/findings", headers=hdr_b).json()
    assert all(item["project_id"] == pb["id"] for item in dash_b["items"])

    # GitHub repositories, PRs, and PR reviews are strictly isolated
    repos_b = client.get("/api/v1/github/app/repositories", headers=hdr_b).json()
    assert [r["full_name"] for r in repos_b] == ["user-b/secret-b"]
    assert client.get("/api/v1/github/repos/user-a/secret-a/pulls", headers=hdr_b).status_code == 403
    assert client.post(
        "/api/v1/github/pr/analyze-remote",
        headers=hdr_b,
        json={"repo_full_name": "user-a/secret-a", "pr_number": 5},
    ).status_code == 403
    assert client.post(
        f"/api/v1/github/pr/{pr_a['review_id']}/publish",
        headers=hdr_b,
        json={"approved": True},
    ).status_code == 404

    # User B can still read their own scan cleanly
    fb = client.get(f"/api/v1/scans/{sb['id']}/findings", headers=hdr_b).json()
    assert len(fb) >= 1
