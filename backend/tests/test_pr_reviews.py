"""Project-scoped CI review ingestion and durable history tests."""

from app.review_engine import (
    PRReviewReport,
    ReviewCoverage,
    ReviewRevision,
    ReviewSummary,
)


def registration(client, email):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Agency Lead", "password": "test-password-123"},
    )
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def new_report(repository="acme/orders", number=7, head="a" * 40):
    coverage = ReviewCoverage(
        discovered_files=1,
        parsed_files=1,
        failed_files=0,
        skipped_files=0,
        complete=True,
        errors=[],
    )
    report = PRReviewReport(
        repository=repository,
        pull_request_number=number,
        target=ReviewRevision(ref="main", sha="b" * 40),
        base=ReviewRevision(ref="merge-base", sha="b" * 40),
        head=ReviewRevision(ref="head", sha=head),
        analyzer={
            "engine": "python-ast+ruff",
            "scanner_version": "ast-1",
            "rules": ["BD101"],
            "disabled_rules": [],
        },
        status="completed",
        summary=ReviewSummary(new=1),
        coverage={"base": coverage, "head": coverage},
        findings=[],
    )
    return report.model_dump(mode="json")


def create_project(client, headers, name, url="https://github.com/acme/orders.git"):
    response = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"name": name, "repo_url": url},
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_ci_report_is_project_scoped_idempotent_and_survives_restart(client_for):
    client1 = client_for()
    owner = registration(client1, "lead@example.test")
    project_id = create_project(client1, owner, "Orders")
    credential_response = client1.post(
        f"/api/v1/projects/{project_id}/ci-review-token", headers=owner
    )
    assert credential_response.status_code == 200
    token = credential_response.json()["token"]
    ci_headers = {"Authorization": f"Bearer {token}"}
    payload = new_report()

    first = client1.post("/api/v1/reviews/ingest", headers=ci_headers, json=payload)
    assert first.status_code == 200
    assert first.json()["duplicate"] is False
    review_id = first.json()["review"]["id"]
    assert first.json()["review"]["publication_status"] == "preview"
    second = client1.post("/api/v1/reviews/ingest", headers=ci_headers, json=payload)
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert second.json()["review"]["id"] == review_id
    published = client1.post(
        "/api/v1/reviews/ingest",
        headers={**ci_headers, "X-BugDNA-Publication-Status": "published"},
        json=payload,
    )
    assert published.json()["duplicate"] is True
    assert published.json()["review"]["publication_status"] == "published"

    client2 = client_for()
    history = client2.get(f"/api/v1/projects/{project_id}/reviews", headers=owner)
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["publication_status"] == "published"
    detail = client2.get(
        f"/api/v1/projects/{project_id}/reviews/{review_id}", headers=owner
    )
    assert detail.status_code == 200
    assert detail.json()["report"]["head"]["sha"] == "a" * 40


def test_project_ci_token_cannot_ingest_another_repository(client_for):
    client = client_for()
    owner = registration(client, "owner@example.test")
    project_id = create_project(client, owner, "Orders")
    token = client.post(
        f"/api/v1/projects/{project_id}/ci-review-token", headers=owner
    ).json()["token"]
    response = client.post(
        "/api/v1/reviews/ingest",
        headers={"Authorization": f"Bearer {token}"},
        json=new_report("attacker/other-repo"),
    )
    assert response.status_code == 403
    assert "does not match" in response.json()["detail"]


def test_project_review_history_and_token_obey_owner_boundary(client_for):
    client = client_for()
    owner = registration(client, "one@example.test")
    other = registration(client, "two@example.test")
    project_id = create_project(client, owner, "Private orders")
    other_project_id = create_project(
        client, other, "Private billing", "https://github.com/acme/billing"
    )
    token = client.post(
        f"/api/v1/projects/{project_id}/ci-review-token", headers=owner
    ).json()["token"]

    assert client.get(
        f"/api/v1/projects/{project_id}/reviews", headers=other
    ).status_code == 403
    assert client.post(
        f"/api/v1/projects/{project_id}/ci-review-token", headers=other
    ).status_code == 403
    response = client.post(
        "/api/v1/reviews/ingest",
        headers={"Authorization": f"Bearer {token}"},
        json=new_report("acme/billing"),
    )
    assert response.status_code == 403
    assert client.get(
        f"/api/v1/projects/{other_project_id}/reviews", headers=owner
    ).status_code == 403


def test_ci_review_token_is_revocable_and_upload_is_bounded(client_for):
    client = client_for()
    owner = registration(client, "security@example.test")
    project_id = create_project(client, owner, "Orders")
    token = client.post(
        f"/api/v1/projects/{project_id}/ci-review-token", headers=owner
    ).json()["token"]
    response = client.post(
        "/api/v1/reviews/ingest",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Content-Length": str(2 * 1024 * 1024 + 1),
        },
        content=b"{}",
    )
    assert response.status_code == 413
    revoked = client.delete(
        f"/api/v1/projects/{project_id}/ci-review-token", headers=owner
    )
    assert revoked.status_code == 204
    denied = client.post(
        "/api/v1/reviews/ingest",
        headers={"Authorization": f"Bearer {token}"},
        json=new_report(),
    )
    assert denied.status_code == 401
