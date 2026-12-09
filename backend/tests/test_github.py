import hashlib
import hmac
import json
from urllib.parse import parse_qs, urlparse

import httpx


def test_github_connect_webhook_and_pr_review_flow(client_for, workspace):
    secret = "test-webhook-secret"
    client = client_for(github_webhook_secret=secret)

    # Register user
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "gh@example.com",
            "full_name": "GH User",
            "password": "StrongPassword123!",
        },
    ).json()
    hdr = {"Authorization": f"Bearer {reg['access_token']}"}

    # Status endpoint reports webhook configuration state without leaking secret
    st = client.get("/api/v1/github/status")
    assert st.status_code == 200
    assert st.json()["webhook_configured"] is True

    # Connect repo (token must never be returned)
    conn = client.post(
        "/api/v1/github/connect",
        headers=hdr,
        json={"repo_full_name": "octocat/buggy-py", "access_token": "ghp_supersecret123"},
    )
    assert conn.status_code == 201
    assert "ghp_supersecret123" not in conn.text
    assert conn.json()["repo_full_name"] == "octocat/buggy-py"

    # Saved integration appears in list_integrations
    listed = client.get("/api/v1/github/integrations", headers=hdr)
    assert listed.status_code == 200
    assert listed.json()[0]["repo_full_name"] == "octocat/buggy-py"

    # Webhook signature validation
    payload = json.dumps({"action": "opened", "number": 7}).encode("utf-8")
    bad_wh = client.post(
        "/api/v1/github/webhook",
        content=payload,
        headers={
            "X-GitHub-Delivery": "deliv-1",
            "X-GitHub-Event": "pull_request",
            "X-Hub-Signature-256": "sha256=invalid",
        },
    )
    assert bad_wh.status_code == 401

    sig = "sha256=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    good_wh = client.post(
        "/api/v1/github/webhook",
        content=payload,
        headers={
            "X-GitHub-Delivery": "deliv-1",
            "X-GitHub-Event": "pull_request",
            "X-Hub-Signature-256": sig,
        },
    )
    assert good_wh.status_code == 200
    assert good_wh.json()["status"] == "accepted"

    # Duplicate delivery ID is idempotent
    dup_wh = client.post(
        "/api/v1/github/webhook",
        content=payload,
        headers={
            "X-GitHub-Delivery": "deliv-1",
            "X-GitHub-Event": "pull_request",
            "X-Hub-Signature-256": sig,
        },
    )
    assert dup_wh.status_code == 200
    assert dup_wh.json()["status"] == "duplicate"

    # PR changed-file analysis
    pr_res = client.post(
        "/api/v1/github/pr/analyze",
        headers=hdr,
        json={
            "repo_full_name": "octocat/buggy-py",
            "pr_number": 7,
            "commit_sha": "abc1234def5678",
            "changed_files": [
                {"path": "README.md", "content": "# docs"},
                {
                    "path": "app/service.py",
                    "content": "import subprocess\nsubprocess.run('ls', shell=True)\n",
                },
            ],
        },
    )
    assert pr_res.status_code == 200
    pr = pr_res.json()
    assert pr["commit_sha"] == "abc1234def5678"
    assert pr["analyzed_python_files"] == 1
    assert pr["findings_count"] >= 1
    assert pr["comments_published"] is False

    # Publishing without approval is blocked
    unapproved = client.post(
        f"/api/v1/github/pr/{pr['review_id']}/publish",
        headers=hdr,
        json={"approved": False},
    )
    assert unapproved.status_code == 403

    # Publishing with explicit approval succeeds (dry-run without live GH call)
    approved = client.post(
        f"/api/v1/github/pr/{pr['review_id']}/publish",
        headers=hdr,
        json={"approved": True},
    )
    assert approved.status_code == 200
    assert approved.json()["comments_published"] is False
    assert approved.json()["status"] == "approved_dry_run"


def test_unconfigured_webhook_is_unavailable(client_for):
    client = client_for()
    response = client.post("/api/v1/github/webhook", json={"action": "opened"})
    assert response.status_code == 503


def test_github_oauth_onboarding_and_isolation(client_for):
    client = client_for(
        github_app_slug="bugdna-guardian",
        github_app_client_id="Iv1.testclientid",
        github_app_client_secret="test-client-secret",
        github_app_redirect_uri="http://127.0.0.1:8000/api/v1/github/oauth/callback",
    )

    def mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/login/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "ghu_mock_user_token"})
        if url.endswith("/user"):
            return httpx.Response(200, json={"id": 4242, "login": "alice-gh"})
        if "/users/alice-gh/repos" in url:
            return httpx.Response(200, json=[])
        if url.endswith("/user/installations"):
            return httpx.Response(200, json={"installations": [{"id": 9001}]})
        if url.endswith("/user/installations/9001/repositories?per_page=100&page=1"):
            return httpx.Response(
                200,
                json={
                    "repositories": [
                        {
                            "id": 99001,
                            "name": "private-api",
                            "owner": {"login": "alice-gh"},
                            "full_name": "alice-gh/private-api",
                            "private": True,
                            "html_url": "https://github.com/alice-gh/private-api",
                            "default_branch": "main",
                        }
                    ]
                },
            )
        if url.endswith("/repos/alice-gh/private-api/pulls?state=open&per_page=30"):
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 12,
                        "title": "Fix subprocess invocation",
                        "head": {"sha": "deadbeef1234"},
                        "html_url": "https://github.com/alice-gh/private-api/pull/12",
                        "user": {"login": "alice-gh"},
                    }
                ],
            )
        if url.endswith("/repos/alice-gh/private-api/pulls/12"):
            return httpx.Response(
                200,
                json={"number": 12, "head": {"sha": "deadbeef1234"}},
            )
        if url.endswith("/repos/alice-gh/private-api/pulls/12/files?per_page=50"):
            return httpx.Response(
                200,
                json=[{"filename": "app/runner.py", "status": "modified"}],
            )
        if "/repos/alice-gh/private-api/contents/app/runner.py" in url:
            return httpx.Response(
                200,
                content=b"import subprocess\nsubprocess.run('ls', shell=True)\n",
            )
        return httpx.Response(404, json={"message": f"Unmocked {url}"})

    client.app.state.github.transport = httpx.MockTransport(mock_handler)

    # Register User A and User B
    reg_a = client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "full_name": "Alice",
            "password": "StrongPassword123!",
        },
    ).json()
    hdr_a = {"Authorization": f"Bearer {reg_a['access_token']}"}

    reg_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": "bob@example.com",
            "full_name": "Bob",
            "password": "StrongPassword123!",
        },
    ).json()
    hdr_b = {"Authorization": f"Bearer {reg_b['access_token']}"}

    # Status shows app_configured
    st = client.get("/api/v1/github/status")
    assert st.status_code == 200
    assert st.json()["app_configured"] is True
    assert st.json()["app_slug"] == "bugdna-guardian"

    # Start OAuth for User A
    start = client.post("/api/v1/github/oauth/start", headers=hdr_a)
    assert start.status_code == 200
    auth_url = urlparse(start.json()["authorize_url"])
    state_a = parse_qs(auth_url.query)["state"][0]

    # Complete OAuth callback
    cb = client.get(
        f"/api/v1/github/oauth/callback?code=oauth_code_1&state={state_a}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert cb.headers["location"].endswith("/github?github_status=connected")
    assert "ghu_mock_user_token" not in cb.headers["location"]

    # State cannot be reused
    reused = client.get(
        f"/api/v1/github/oauth/callback?code=oauth_code_1&state={state_a}",
        follow_redirects=False,
    )
    assert reused.status_code == 302
    assert reused.headers["location"].endswith("/github?github_status=invalid_state")

    # User A account is connected
    acct_a = client.get("/api/v1/github/account", headers=hdr_a)
    assert acct_a.status_code == 200
    assert acct_a.json()["connected"] is True
    assert acct_a.json()["github_username"] == "alice-gh"

    # User A lists repositories and PRs
    repos_a = client.get("/api/v1/github/app/repositories", headers=hdr_a)
    assert repos_a.status_code == 200
    assert repos_a.json()[0]["full_name"] == "alice-gh/private-api"

    pulls_a = client.get(
        "/api/v1/github/repos/alice-gh/private-api/pulls", headers=hdr_a
    )
    assert pulls_a.status_code == 200
    assert pulls_a.json()[0]["number"] == 12
    assert pulls_a.json()[0]["title"] == "Fix subprocess invocation"

    # User A analyzes remote PR #12 (preview only)
    analyzed = client.post(
        "/api/v1/github/pr/analyze-remote",
        headers=hdr_a,
        json={"repo_full_name": "alice-gh/private-api", "pr_number": 12},
    )
    assert analyzed.status_code == 200
    body = analyzed.json()
    assert body["findings_count"] >= 1
    assert body["comments_published"] is False

    # Cross-user isolation: User B has no GitHub connection & cannot access User A's repo
    acct_b = client.get("/api/v1/github/account", headers=hdr_b)
    assert acct_b.status_code == 200
    assert acct_b.json()["connected"] is False

    pulls_b = client.get(
        "/api/v1/github/repos/alice-gh/private-api/pulls", headers=hdr_b
    )
    assert pulls_b.status_code == 401

    # Cancellation & org admin approval states
    start_cancel = client.post("/api/v1/github/oauth/start", headers=hdr_b).json()
    state_cancel = parse_qs(urlparse(start_cancel["authorize_url"]).query)["state"][0]
    cb_cancel = client.get(
        f"/api/v1/github/oauth/callback?error=access_denied&state={state_cancel}",
        follow_redirects=False,
    )
    assert cb_cancel.status_code == 302
    assert cb_cancel.headers["location"].endswith("/github?github_status=cancelled")

    start_org = client.post("/api/v1/github/oauth/start", headers=hdr_b).json()
    state_org = parse_qs(urlparse(start_org["authorize_url"]).query)["state"][0]
    cb_org = client.get(
        f"/api/v1/github/oauth/callback?setup_action=request&state={state_org}",
        follow_redirects=False,
    )
    assert cb_org.status_code == 302
    assert cb_org.headers["location"].endswith("/github?github_status=pending_approval")

    # Disconnect User A
    disc = client.delete("/api/v1/github/account", headers=hdr_a)
    assert disc.status_code == 200
    assert disc.json()["connected"] is False
    assert (
        client.get("/api/v1/github/app/repositories", headers=hdr_a).status_code == 401
    )


def test_public_repos_zero_installations_dedup_and_api_unavailable(client_for):
    client = client_for(
        github_app_slug="bugdna-ai-by-prans",
        github_app_client_id="Iv1.testclientid",
        github_app_client_secret="test-client-secret",
    )

    fail_github = False
    has_installation = False

    def mock_handler(request: httpx.Request) -> httpx.Response:
        if fail_github:
            raise httpx.ConnectError("GitHub unreachable", request=request)
        url = str(request.url)
        if url.endswith("/login/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "ghu_pub_only"})
        if url.endswith("/user"):
            return httpx.Response(200, json={"id": 5555, "login": "pub-dev"})
        if "/users/pub-dev/repos" in url:
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 10001,
                        "name": "open-scanner",
                        "owner": {"login": "pub-dev"},
                        "full_name": "pub-dev/open-scanner",
                        "private": False,
                        "html_url": "https://github.com/pub-dev/open-scanner",
                        "default_branch": "main",
                    }
                ],
            )
        if url.endswith("/user/installations"):
            return httpx.Response(
                200,
                json={"installations": [{"id": 8801}] if has_installation else []},
            )
        if "/user/installations/8801/repositories" in url:
            return httpx.Response(
                200,
                json={
                    "repositories": [
                        {
                            "id": 10001,
                            "name": "open-scanner",
                            "owner": {"login": "pub-dev"},
                            "full_name": "pub-dev/open-scanner",
                            "private": False,
                            "html_url": "https://github.com/pub-dev/open-scanner",
                            "default_branch": "main",
                        },
                        {
                            "id": 10002,
                            "name": "secret-core",
                            "owner": {"login": "pub-dev"},
                            "full_name": "pub-dev/secret-core",
                            "private": True,
                            "html_url": "https://github.com/pub-dev/secret-core",
                            "default_branch": "main",
                        },
                    ]
                },
            )
        if url.endswith("/repos/pub-dev/open-scanner"):
            return httpx.Response(200, json={"id": 10001, "private": False})
        if url.endswith("/repos/pub-dev/secret-core"):
            return httpx.Response(200, json={"id": 10002, "private": True})
        if url.endswith("/repos/pub-dev/open-scanner/pulls?state=open&per_page=30"):
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 3,
                        "title": "Public PR",
                        "head": {"sha": "pubsha123"},
                        "html_url": "https://github.com/pub-dev/open-scanner/pull/3",
                        "user": {"login": "pub-dev"},
                    }
                ],
            )
        if url.endswith("/repos/pub-dev/open-scanner/pulls/3"):
            return httpx.Response(200, json={"number": 3, "head": {"sha": "pubsha123"}})
        if url.endswith("/repos/pub-dev/open-scanner/pulls/3/files?per_page=50"):
            return httpx.Response(
                200, json=[{"filename": "main.py", "status": "modified"}]
            )
        if "/repos/pub-dev/open-scanner/contents/main.py" in url:
            return httpx.Response(200, content=b"eval('1')\n")
        return httpx.Response(404)

    client.app.state.github.transport = httpx.MockTransport(mock_handler)

    # User signs in with GitHub (0 installations, 1 public repo)
    start = client.post("/api/v1/github/oauth/start-auth", json={"next_path": "/github"}).json()
    state = parse_qs(urlparse(start["authorize_url"]).query)["state"][0]
    cb = client.get(f"/api/v1/github/oauth/callback?code=c_pub&state={state}", follow_redirects=False)
    ex_code = parse_qs(urlparse(cb.headers["location"]).query)["github_exchange"][0]
    token = client.post("/api/v1/github/oauth/exchange", json={"code": ex_code}).json()["access_token"]
    hdr = {"Authorization": f"Bearer {token}"}

    # Public repo appears immediately even with zero installations
    repos = client.get("/api/v1/github/app/repositories", headers=hdr).json()
    assert len(repos) == 1
    assert repos[0]["full_name"] == "pub-dev/open-scanner"
    assert repos[0]["private"] is False
    assert repos[0]["owner"] == "pub-dev"

    # Can list PRs and analyze public repo without an installation
    pulls = client.get("/api/v1/github/repos/pub-dev/open-scanner/pulls", headers=hdr)
    assert pulls.status_code == 200
    assert pulls.json()[0]["number"] == 3

    analyzed = client.post(
        "/api/v1/github/pr/analyze-remote",
        headers=hdr,
        json={"repo_full_name": "pub-dev/open-scanner", "pr_number": 3},
    )
    assert analyzed.status_code == 200
    assert analyzed.json()["findings_count"] >= 1

    # Private repo without installation access is blocked (403)
    assert (
        client.get("/api/v1/github/repos/pub-dev/secret-core/pulls", headers=hdr).status_code
        == 403
    )

    # Once installation is added, private repo is merged and public repo is deduplicated by ID
    has_installation = True
    merged = client.get("/api/v1/github/app/repositories", headers=hdr).json()
    assert [r["full_name"] for r in merged] == [
        "pub-dev/open-scanner",
        "pub-dev/secret-core",
    ]
    assert merged[0]["via_installation"] is True

    # GitHub API failure surfaces 503 "GitHub API temporarily unavailable."
    fail_github = True
    err_resp = client.get("/api/v1/github/app/repositories", headers=hdr)
    assert err_resp.status_code == 503
    assert "temporarily unavailable" in err_resp.json()["detail"].lower()


def test_github_direct_signup_signin_and_email_collision(client_for):
    client = client_for(
        github_app_slug="bugdna-guardian",
        github_app_client_id="Iv1.testclientid",
        github_app_client_secret="test-client-secret",
        github_app_redirect_uri="http://127.0.0.1:8000/api/v1/github/oauth/callback",
    )

    current_gh = {"id": 7777, "login": "new-gh-user", "name": "New GH", "email": "newgh@example.com"}

    def mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/login/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "ghu_auth_token"})
        if url.endswith("/user"):
            return httpx.Response(200, json=current_gh)
        if "/users/" in url and "/repos" in url:
            return httpx.Response(200, json=[])
        if url.endswith("/user/installations"):
            return httpx.Response(200, json={"installations": [{"id": 5001}]})
        if "/user/installations/5001/repositories" in url:
            return httpx.Response(
                200,
                json={
                    "repositories": [
                        {
                            "full_name": "new-gh-user/demo",
                            "private": False,
                            "html_url": "https://github.com/new-gh-user/demo",
                            "default_branch": "main",
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"message": f"Unmocked {url}"})

    client.app.state.github.transport = httpx.MockTransport(mock_handler)

    # 1. New GitHub user signs up via Continue with GitHub
    start1 = client.post("/api/v1/github/oauth/start-auth", json={"next_path": "/github"})
    assert start1.status_code == 200
    state1 = parse_qs(urlparse(start1.json()["authorize_url"]).query)["state"][0]

    cb1 = client.get(
        f"/api/v1/github/oauth/callback?code=c1&state={state1}",
        follow_redirects=False,
    )
    assert cb1.status_code == 302
    loc1 = urlparse(cb1.headers["location"])
    assert loc1.path == "/login"
    ex_code1 = parse_qs(loc1.query)["github_exchange"][0]

    ex1 = client.post("/api/v1/github/oauth/exchange", json={"code": ex_code1})
    assert ex1.status_code == 200
    session1 = ex1.json()
    assert session1["next_path"] == "/github"
    assert session1["user"]["email"] == "newgh@example.com"
    hdr1 = {"Authorization": f"Bearer {session1['access_token']}"}

    # Exchange code is single-use
    assert client.post("/api/v1/github/oauth/exchange", json={"code": ex_code1}).status_code == 401

    # Linked GitHub identity works immediately in PR Guardian
    acct1 = client.get("/api/v1/github/account", headers=hdr1).json()
    assert acct1["connected"] is True
    assert acct1["github_username"] == "new-gh-user"
    repos1 = client.get("/api/v1/github/app/repositories", headers=hdr1).json()
    assert repos1[0]["full_name"] == "new-gh-user/demo"

    # 2. Returning GitHub user (even if username changes) signs in by stable github_user_id
    current_gh = {"id": 7777, "login": "renamed-gh-user", "name": "New GH", "email": "newgh@example.com"}
    start2 = client.post("/api/v1/github/oauth/start-auth")
    state2 = parse_qs(urlparse(start2.json()["authorize_url"]).query)["state"][0]
    cb2 = client.get(
        f"/api/v1/github/oauth/callback?code=c2&state={state2}",
        follow_redirects=False,
    )
    ex_code2 = parse_qs(urlparse(cb2.headers["location"]).query)["github_exchange"][0]
    ex2 = client.post("/api/v1/github/oauth/exchange", json={"code": ex_code2}).json()
    assert ex2["user"]["id"] == session1["user"]["id"]
    assert ex2["next_path"] == "/dashboard"

    # 3. Email collision with existing email/password account asks user to sign in once
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "existing@example.com",
            "full_name": "Existing User",
            "password": "StrongPassword123!",
        },
    )
    current_gh = {"id": 8888, "login": "other-gh", "name": "Other", "email": "existing@example.com"}
    start3 = client.post("/api/v1/github/oauth/start-auth", json={"next_path": "/github"})
    state3 = parse_qs(urlparse(start3.json()["authorize_url"]).query)["state"][0]
    cb3 = client.get(
        f"/api/v1/github/oauth/callback?code=c3&state={state3}",
        follow_redirects=False,
    )
    assert cb3.status_code == 302
    assert "github_status=link_required" in cb3.headers["location"]

    # 4. Cancellation on auth flow returns to /login?github_status=cancelled
    start4 = client.post("/api/v1/github/oauth/start-auth", json={"next_path": "/github"})
    state4 = parse_qs(urlparse(start4.json()["authorize_url"]).query)["state"][0]
    cb4 = client.get(
        f"/api/v1/github/oauth/callback?error=access_denied&state={state4}",
        follow_redirects=False,
    )
    assert cb4.status_code == 302
    assert "/login" in cb4.headers["location"]
    assert "github_status=cancelled" in cb4.headers["location"]
