import pytest

from app.core.config import Settings


def test_production_rejects_default_auth_secret():
    with pytest.raises(ValueError, match="authentication signing key"):
        Settings(app_env="production")


def test_production_disables_local_filesystem_scan(client_for, workspace):
    client = client_for(
        app_env="production",
        auth_secret_key="prod-secret-key-with-at-least-32-characters!!",
    )
    proj = workspace / "prod_proj"
    proj.mkdir()
    (proj / "a.py").write_text("x = 1\n", encoding="utf-8")
    res = client.post("/api/v1/scanner/scan", json={"project_path": str(proj)})
    assert res.status_code == 403


def test_secret_finding_redacts_credential_value(client_for, workspace):
    client = client_for()
    proj = workspace / "sec_proj"
    proj.mkdir()
    secret_val = "sk_live_very_secret_token_987654321"
    (proj / "cfg.py").write_text(f'API_KEY = "{secret_val}"\n', encoding="utf-8")
    res = client.post("/api/v1/scanner/scan", json={"project_path": str(proj)})
    assert res.status_code == 200
    assert secret_val not in res.text
    findings = res.json()["files"][0]["findings"]
    assert any(f["rule_id"] == "BD107" for f in findings)


def test_health_endpoints_expose_no_secrets(client_for):
    client = client_for(auth_secret_key="super-secret-value-at-least-32-chars-long")
    h1 = client.get("/health")
    h2 = client.get("/api/v1/scanner/health")
    assert h1.status_code == 200
    assert h1.json() == {"status": "ok"}
    assert h2.status_code == 200
    assert "super-secret" not in h1.text
    assert "super-secret" not in h2.text
