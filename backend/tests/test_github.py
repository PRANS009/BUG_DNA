import hashlib
import hmac
import json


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

    # Connect repo (token must never be returned)
    conn = client.post(
        "/api/v1/github/connect",
        headers=hdr,
        json={"repo_full_name": "octocat/buggy-py", "access_token": "ghp_supersecret123"},
    )
    assert conn.status_code == 201
    assert "ghp_supersecret123" not in conn.text
    assert conn.json()["repo_full_name"] == "octocat/buggy-py"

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
