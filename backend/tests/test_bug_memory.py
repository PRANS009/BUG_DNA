from urllib.parse import parse_qs, urlparse

import httpx

from app.services.bug_memory_service import compute_replay_outcome, compute_verdict


def test_bug_memory_demo_without_login(client_for):
    client = client_for()

    # 1. Demo loads without login and shows broken candidate failing on mode="bulk"
    demo = client.get("/api/v1/bug-memory/demo")
    assert demo.status_code == 200
    d = demo.json()
    assert d["project"]["label"] == "Demo project"
    assert d["check_run"]["baseline_status"] == "passed"
    assert d["check_run"]["candidate_status"] == "failed"
    assert d["check_run"]["verdict"] == "regression_confirmed"
    assert d["check_run"]["expected_cell"] == '"0"'
    assert d["check_run"]["actual_cell"] == '"" (blank)'
    assert d["pr_preview"]["mode"] == "Local PR preview"
    assert d["pr_preview"]["comments_published"] is False

    # 2. Fixed candidate passes
    fixed = client.post(
        "/api/v1/bug-memory/demo/check", json={"candidate_key": "fixed"}
    )
    assert fixed.status_code == 200
    assert fixed.json()["check_run"]["verdict"] == "passed"

    # 3. Unrelated change passes (does not false-trigger)
    unrelated = client.post(
        "/api/v1/bug-memory/demo/check", json={"candidate_key": "unrelated"}
    )
    assert unrelated.status_code == 200
    assert unrelated.json()["check_run"]["verdict"] == "passed"


def test_bug_memory_verdict_rules_persistence_and_isolation(client_for, workspace):
    # Strict verdict invariants
    assert compute_verdict("failed", "failed") == "baseline_failed"
    assert compute_verdict("passed", "skipped") == "skipped"
    assert compute_verdict("unavailable", "failed") == "runner_unavailable"
    assert compute_verdict("passed", "failed") == "regression_confirmed"
    assert compute_verdict("passed", "passed") == "passed"

    client = client_for()
    reg_a = client.post(
        "/api/v1/auth/register",
        json={
            "email": "mem-a@example.com",
            "full_name": "Mem A",
            "password": "StrongPassword123!",
        },
    ).json()
    hdr_a = {"Authorization": f"Bearer {reg_a['access_token']}"}

    reg_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": "mem-b@example.com",
            "full_name": "Mem B",
            "password": "StrongPassword123!",
        },
    ).json()
    hdr_b = {"Authorization": f"Bearer {reg_b['access_token']}"}

    proj = client.post(
        "/api/v1/projects",
        headers=hdr_a,
        json={"name": "Orders API", "local_path": str(workspace)},
    ).json()

    created = client.post(
        f"/api/v1/bug-memory/projects/{proj['id']}/memories",
        headers=hdr_a,
        json={
            "incident_title": "Zero quantity dropped",
            "original_symptom": "CSV export omitted 0 qty",
            "expected_behavior": "Write '0' for 0 and blank for None",
            "source_fix_ref": "commit abc123",
            "regression_test_name": "test_bulk_export_preserves_zero_quantity",
        },
    )
    assert created.status_code == 201
    mem_id = created.json()["id"]

    # Persists on reload
    listed = client.get(
        f"/api/v1/bug-memory/projects/{proj['id']}/memories", headers=hdr_a
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["id"] == mem_id

    # Runner disabled without supplied CI results returns runner_unavailable (never executes host code)
    unavail = client.post(
        f"/api/v1/bug-memory/memories/{mem_id}/check",
        headers=hdr_a,
        json={"candidate_label": "PR #99"},
    )
    assert unavail.status_code == 201
    assert unavail.json()["verdict"] == "runner_unavailable"

    # Baseline failure is never labeled regression_confirmed
    both_fail = client.post(
        f"/api/v1/bug-memory/memories/{mem_id}/check",
        headers=hdr_a,
        json={
            "candidate_label": "PR #100",
            "baseline_status": "failed",
            "candidate_status": "failed",
        },
    )
    assert both_fail.status_code == 201
    assert both_fail.json()["verdict"] == "baseline_failed"

    # Cross-user isolation
    assert (
        client.get(
            f"/api/v1/bug-memory/projects/{proj['id']}/memories", headers=hdr_b
        ).status_code
        in (403, 404)
    )
    assert (
        client.post(
            f"/api/v1/bug-memory/memories/{mem_id}/check",
            headers=hdr_b,
            json={"candidate_label": "Hijack"},
        ).status_code
        in (403, 404)
    )


def test_features_a_through_e_and_release_checks(client_for, workspace):
    assert compute_replay_outcome("passed", "passed") == "bug_not_reproduced"
    assert compute_replay_outcome("failed", "failed") == "fix_not_verified"
    assert compute_replay_outcome("error", "passed") == "setup_failed"
    assert compute_replay_outcome("skipped", "passed") == "skipped"
    assert compute_replay_outcome("unavailable", "passed") == "runner_unavailable"
    assert compute_replay_outcome("failed", "passed") == "replay_verified"

    client = client_for()

    # Feature A: Customer report draft
    draft = client.post(
        "/api/v1/bug-memory/demo/draft-from-report",
        json={"report_text": "Quantity zero thi, lekin order export mein cell blank aaya."},
    )
    assert draft.status_code == 200
    assert draft.json()["status"] == "draft"
    assert draft.json()["needs_developer_input"] is True
    assert "export_orders_baseline" in draft.json()["generated_test_code"]

    # Feature B: Missed bug replay
    replay = client.get("/api/v1/bug-memory/demo/replay").json()
    assert replay["outcome"] == "replay_verified"
    assert replay["bad_status"] == "failed"
    assert replay["fixed_status"] == "passed"

    # Feature C: Cross-path (single passes, bulk fails; and baseline_has_bulk=False)
    cross = client.post(
        "/api/v1/bug-memory/demo/cross-path",
        json={"candidate_key": "broken", "baseline_has_bulk": True},
    ).json()
    assert cross["paths"][0]["verdict"] == "passed"
    assert cross["paths"][1]["verdict"] == "regression_confirmed"

    cross_new = client.post(
        "/api/v1/bug-memory/demo/cross-path",
        json={"candidate_key": "broken", "baseline_has_bulk": False},
    ).json()
    assert cross_new["paths"][1]["verdict"] == "new_path_failed"
    assert "exist nahi karta" in cross_new["paths"][1]["headline"]

    # Feature D: New head SHA triggers fresh check (no stale green carry-forward)
    fixed_sha1 = client.post(
        "/api/v1/bug-memory/demo/check",
        json={"candidate_key": "fixed", "head_sha": "sha-green-1"},
    ).json()
    assert fixed_sha1["pr_preview"]["status"] == "passed"
    broken_sha2 = client.post(
        "/api/v1/bug-memory/demo/check",
        json={"candidate_key": "broken", "head_sha": "sha-broken-2"},
    ).json()
    assert broken_sha2["pr_preview"]["head_sha"] == "sha-broken-2"
    assert broken_sha2["pr_preview"]["status"] == "regression_confirmed"

    # Feature E: Release check counts
    rel_broken = client.post(
        "/api/v1/bug-memory/demo/release-check",
        json={"candidate_key": "broken", "release_candidate_sha": "rc-1"},
    ).json()
    assert rel_broken["counts"]["passed"] == 1
    assert rel_broken["counts"]["failed"] == 1
    rel_fixed = client.post(
        "/api/v1/bug-memory/demo/release-check",
        json={"candidate_key": "fixed", "release_candidate_sha": "rc-2"},
    ).json()
    assert rel_fixed["counts"]["passed"] == 2
    assert rel_fixed["counts"]["failed"] == 0


def test_feature_f_demo2_idempotency_resume_and_guards(client_for):
    client = client_for(
        github_app_slug="bugdna-ai-by-prans",
        github_app_client_id="Iv1.test",
        github_app_client_secret="secret",
    )

    # Demo 2: Mutable default list -> Local PR preview (idempotent)
    d1 = client.post("/api/v1/bug-memory/demo/fix-pr")
    assert d1.status_code == 200
    j1 = d1.json()
    assert j1["mode"] == "Local PR preview"
    assert j1["published"] is False
    assert j1["syntax_valid"] is True
    assert j1["tests_passed"] is True
    assert "expected ['b']" in j1["before_evidence"]
    assert "(PASS)" in j1["after_evidence"]
    assert len(j1["commit_sha"]) >= 7

    d2 = client.post("/api/v1/bug-memory/demo/fix-pr").json()
    assert d2["commit_sha"] == j1["commit_sha"]

    # Authenticated Fix & Open PR edge cases
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "fixpr@example.com",
            "full_name": "Fix PR",
            "password": "StrongPassword123!",
        },
    ).json()
    hdr = {"Authorization": f"Bearer {reg['access_token']}"}

    assert (
        client.post(
            "/api/v1/bug-memory/fix-and-open-pr",
            headers=hdr,
            json={"finding_id": "f1", "expected_behavior_clear": False},
        ).json()["status"]
        == "needs_developer_input"
    )
    assert (
        client.post(
            "/api/v1/bug-memory/fix-and-open-pr",
            headers=hdr,
            json={"finding_id": "f1", "runner_available": False},
        ).json()["status"]
        == "verification_pending"
    )
    assert (
        client.post(
            "/api/v1/bug-memory/fix-and-open-pr",
            headers=hdr,
            json={"finding_id": "f1", "supported": False},
        ).json()["status"]
        == "unsupported"
    )
    preserved = client.post(
        "/api/v1/bug-memory/fix-and-open-pr",
        headers=hdr,
        json={"finding_id": "f1", "has_write_access": False},
    ).json()
    assert preserved["status"] == "verified_diff_preserved"
    assert "items=None" in preserved["diff_text"]

    # Connect GitHub OAuth & test push-then-PR-failure resume + duplicate trigger + new SHA
    pr_calls = 0

    def mock_gh(request: httpx.Request) -> httpx.Response:
        nonlocal pr_calls
        url = str(request.url)
        if url.endswith("/login/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "ghu_fix_pr"})
        if url.endswith("/user"):
            return httpx.Response(200, json={"id": 3333, "login": "pr-owner"})
        if url.endswith("/user/installations"):
            return httpx.Response(200, json={"installations": [{"id": 1}]})
        if url.endswith("/repos/pr-owner/app/pulls"):
            pr_calls += 1
            return httpx.Response(
                201,
                json={"number": 88 + pr_calls, "html_url": f"https://github.com/pr-owner/app/pull/{88 + pr_calls}"},
            )
        return httpx.Response(404)

    client.app.state.github.transport = httpx.MockTransport(mock_gh)
    client.app.state.fix_pr.transport = httpx.MockTransport(mock_gh)

    st = parse_qs(
        urlparse(client.post("/api/v1/github/oauth/start", headers=hdr).json()["authorize_url"]).query
    )["state"][0]
    client.get(f"/api/v1/github/oauth/callback?code=c&state={st}", follow_redirects=False)

    # Simulate PR creation failure after push -> 502, then retry resumes existing branch
    fail_resp = client.post(
        "/api/v1/bug-memory/fix-and-open-pr",
        headers=hdr,
        json={
            "finding_id": "f-resume",
            "target_repo": "pr-owner/app",
            "source_sha": "sha-1",
            "simulate_pr_failure": True,
        },
    )
    assert fail_resp.status_code == 502

    resumed = client.post(
        "/api/v1/bug-memory/fix-and-open-pr",
        headers=hdr,
        json={
            "finding_id": "f-resume",
            "target_repo": "pr-owner/app",
            "source_sha": "sha-1",
        },
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "draft_pr_opened"
    assert pr_calls == 1

    # Duplicate trigger returns exact same PR without second GitHub API call
    dup = client.post(
        "/api/v1/bug-memory/fix-and-open-pr",
        headers=hdr,
        json={
            "finding_id": "f-resume",
            "target_repo": "pr-owner/app",
            "source_sha": "sha-1",
        },
    ).json()
    assert dup["pr_number"] == resumed.json()["pr_number"]
    assert pr_calls == 1

    # Stale/new source_sha re-verifies and opens a new draft PR
    newer = client.post(
        "/api/v1/bug-memory/fix-and-open-pr",
        headers=hdr,
        json={
            "finding_id": "f-resume",
            "target_repo": "pr-owner/app",
            "source_sha": "sha-2",
        },
    ).json()
    assert newer["pr_number"] != dup["pr_number"]
    assert pr_calls == 2
