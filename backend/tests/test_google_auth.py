from urllib.parse import parse_qs, urlparse

import httpx

from app.api.routes import auth as auth_routes


def test_google_signup_returning_linking_and_rejection(client_for, monkeypatch, workspace):
    # GitHub is intentionally unconfigured to prove Google works independently
    client = client_for(google_client_id="123456-test.apps.googleusercontent.com")

    prov = client.get("/api/v1/auth/providers")
    assert prov.status_code == 200
    prov_data = prov.json()
    assert prov_data["github_enabled"] is False
    assert prov_data["google_enabled"] is True
    assert prov_data["google_client_id"] == "123456-test.apps.googleusercontent.com"
    csrf = prov_data["google_csrf_token"]
    nonce = prov_data["google_nonce"]

    fake_claims = {
        "sub": "google-sub-1001",
        "email": "ada.google@example.com",
        "email_verified": True,
        "name": "Ada Google",
        "iss": "https://accounts.google.com",
        "aud": "123456-test.apps.googleusercontent.com",
        "nonce": nonce,
    }

    def fake_verify(token, request, audience=None):
        if token == "bad.google.token.padding":
            raise ValueError("Invalid token signature")
        if token == "wrong.aud.token.padding":
            return {**fake_claims, "aud": "other-client-id"}
        if token == "wrong.iss.token.padding":
            return {**fake_claims, "iss": "https://evil.example.com"}
        if token == "unverified.email.token.padding":
            return {**fake_claims, "email_verified": False}
        if token == "collision.token.padding":
            return {
                **fake_claims,
                "sub": "google-sub-2002",
                "email": "existing.user@example.com",
            }
        return dict(fake_claims)

    monkeypatch.setattr(auth_routes.google_id_token, "verify_oauth2_token", fake_verify)

    # 1. Invalid token, wrong audience, wrong issuer, unverified email, and bad CSRF are rejected
    assert (
        client.post(
            "/api/v1/auth/google",
            json={"credential": "bad.google.token.padding", "csrf_token": csrf},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/google",
            json={"credential": "wrong.aud.token.padding", "csrf_token": csrf},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/google",
            json={"credential": "wrong.iss.token.padding", "csrf_token": csrf},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/google",
            json={"credential": "unverified.email.token.padding", "csrf_token": csrf},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/google",
            json={"credential": "valid.google.id.token.12345", "csrf_token": "tampered-csrf-token"},
        ).status_code
        == 403
    )

    # 2. First-time Google signup creates BugDNA user and issues session
    signup = client.post(
        "/api/v1/auth/google",
        json={"credential": "valid.google.id.token.12345", "csrf_token": csrf},
    )
    assert signup.status_code == 200
    s1 = signup.json()
    assert s1["user"]["email"] == "ada.google@example.com"
    hdr1 = {"Authorization": f"Bearer {s1['access_token']}"}

    # Google user can create projects and scans normally
    proj_dir = workspace / "gproj"
    proj_dir.mkdir()
    (proj_dir / "demo.py").write_text("eval('1')\n", encoding="utf-8")
    proj = client.post(
        "/api/v1/projects",
        headers=hdr1,
        json={"name": "Google Project", "local_path": str(proj_dir)},
    ).json()
    scan = client.post(
        "/api/v1/scans", headers=hdr1, json={"project_id": proj["id"]}
    )
    assert scan.status_code == 201

    # Google user can connect a repo in PR Guardian under the same BugDNA account
    gh_conn = client.post(
        "/api/v1/github/connect",
        headers=hdr1,
        json={"repo_full_name": "ada/demo-repo", "access_token": "github_pat_demo12345"},
    )
    assert gh_conn.status_code == 201

    # 3. Returning Google user login matches stable sub even if email changes
    prov2 = client.get("/api/v1/auth/providers").json()
    fake_claims["nonce"] = prov2["google_nonce"]
    fake_claims["email"] = "ada.renamed@example.com"
    returning = client.post(
        "/api/v1/auth/google",
        json={
            "credential": "valid.google.id.token.12345",
            "csrf_token": prov2["google_csrf_token"],
        },
    )
    assert returning.status_code == 200
    assert returning.json()["user"]["id"] == s1["user"]["id"]

    # 4. Existing email/password account requires authentication before linking Google
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "existing.user@example.com",
            "full_name": "Existing User",
            "password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201
    existing_token = reg.json()["access_token"]
    existing_id = reg.json()["user"]["id"]

    prov3 = client.get("/api/v1/auth/providers").json()
    fake_claims["nonce"] = prov3["google_nonce"]
    collision = client.post(
        "/api/v1/auth/google",
        json={
            "credential": "collision.token.padding",
            "csrf_token": prov3["google_csrf_token"],
        },
    )
    assert collision.status_code == 409

    # After authenticating with password, user links Google securely
    linked = client.post(
        "/api/v1/auth/google/link",
        headers={"Authorization": f"Bearer {existing_token}"},
        json={
            "credential": "collision.token.padding",
            "csrf_token": prov3["google_csrf_token"],
        },
    )
    assert linked.status_code == 200
    assert linked.json()["linked"] is True

    # Subsequent Google sign-in signs into that exact linked account
    prov4 = client.get("/api/v1/auth/providers").json()
    fake_claims["nonce"] = prov4["google_nonce"]
    after_link = client.post(
        "/api/v1/auth/google",
        json={
            "credential": "collision.token.padding",
            "csrf_token": prov4["google_csrf_token"],
        },
    )
    assert after_link.status_code == 200
    assert after_link.json()["user"]["id"] == existing_id


def test_journey_b_google_user_connects_github_in_pr_guardian(
    client_for, monkeypatch, workspace
):
    client = client_for(
        google_client_id="123456-test.apps.googleusercontent.com",
        github_app_slug="bugdna-guardian",
        github_app_client_id="Iv1.testclientid",
        github_app_client_secret="test-client-secret",
        github_app_redirect_uri="http://127.0.0.1:8000/api/v1/github/oauth/callback",
    )

    prov = client.get("/api/v1/auth/providers").json()
    assert prov["google_enabled"] is True
    assert prov["github_enabled"] is True

    def fake_verify(token, request, audience=None):
        return {
            "sub": "google-sub-journey-b",
            "email": "journeyb@example.com",
            "email_verified": True,
            "name": "Journey B",
            "iss": "https://accounts.google.com",
            "aud": "123456-test.apps.googleusercontent.com",
            "nonce": prov["google_nonce"],
        }

    monkeypatch.setattr(auth_routes.google_id_token, "verify_oauth2_token", fake_verify)

    def mock_gh(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/login/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "ghu_journey_b"})
        if url.endswith("/user"):
            return httpx.Response(200, json={"id": 9901, "login": "gh-journey-b"})
        if "/users/gh-journey-b/repos" in url:
            return httpx.Response(200, json=[])
        if url.endswith("/user/installations"):
            return httpx.Response(200, json={"installations": [{"id": 7001}]})
        if "/user/installations/7001/repositories" in url:
            return httpx.Response(
                200,
                json={
                    "repositories": [
                        {
                            "full_name": "gh-journey-b/service",
                            "private": True,
                            "html_url": "https://github.com/gh-journey-b/service",
                            "default_branch": "main",
                        }
                    ]
                },
            )
        if url.endswith("/repos/gh-journey-b/service/pulls?state=open&per_page=30"):
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 42,
                        "title": "Add guard",
                        "head": {"sha": "abc1234"},
                        "html_url": "https://github.com/gh-journey-b/service/pull/42",
                        "user": {"login": "gh-journey-b"},
                    }
                ],
            )
        return httpx.Response(404)

    client.app.state.github.transport = httpx.MockTransport(mock_gh)

    # 1. Sign in with Google
    g_login = client.post(
        "/api/v1/auth/google",
        json={"credential": "valid.google.token.journeyb", "csrf_token": prov["google_csrf_token"]},
    )
    assert g_login.status_code == 200
    g_user_id = g_login.json()["user"]["id"]
    hdr = {"Authorization": f"Bearer {g_login.json()['access_token']}"}

    # 2. Create a project and scan under Google user
    proj_dir = workspace / "jb_proj"
    proj_dir.mkdir()
    (proj_dir / "app.py").write_text("eval('1')\n", encoding="utf-8")
    proj = client.post(
        "/api/v1/projects",
        headers=hdr,
        json={"name": "Google Owned Project", "local_path": str(proj_dir)},
    ).json()

    # 3. Connect GitHub in PR Guardian (bound to same BugDNA session)
    start = client.post("/api/v1/github/oauth/start", headers=hdr)
    assert start.status_code == 200
    state = parse_qs(urlparse(start.json()["authorize_url"]).query)["state"][0]

    cb = client.get(
        f"/api/v1/github/oauth/callback?code=gh_code_b&state={state}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert cb.headers["location"].endswith("/github?github_status=connected")

    # 4. Same BugDNA user ID and project remain intact, and repo + PRs load
    assert client.get("/api/v1/auth/me", headers=hdr).json()["id"] == g_user_id
    projects = client.get("/api/v1/projects", headers=hdr).json()
    assert [p["id"] for p in projects] == [proj["id"]]

    repos = client.get("/api/v1/github/app/repositories", headers=hdr).json()
    assert [r["full_name"] for r in repos] == ["gh-journey-b/service"]
    pulls = client.get("/api/v1/github/repos/gh-journey-b/service/pulls", headers=hdr).json()
    assert pulls[0]["number"] == 42

    # 5. Another BugDNA user trying to link the same GitHub identity gets a conflict and both accounts stay intact
    other = client.post(
        "/api/v1/auth/register",
        json={
            "email": "other@example.com",
            "full_name": "Other User",
            "password": "StrongPassword123!",
        },
    ).json()
    hdr_other = {"Authorization": f"Bearer {other['access_token']}"}
    start_other = client.post("/api/v1/github/oauth/start", headers=hdr_other).json()
    state_other = parse_qs(urlparse(start_other["authorize_url"]).query)["state"][0]
    cb_other = client.get(
        f"/api/v1/github/oauth/callback?code=gh_code_b&state={state_other}",
        follow_redirects=False,
    )
    assert cb_other.status_code == 302
    assert cb_other.headers["location"].endswith("/github?github_status=already_linked")
    assert client.get("/api/v1/github/account", headers=hdr).json()["connected"] is True
    assert client.get("/api/v1/github/account", headers=hdr_other).json()["connected"] is False
