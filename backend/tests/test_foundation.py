import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app


def test_health():
    with TestClient(create_app()) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


def test_environment(monkeypatch):
    monkeypatch.setenv("APP_NAME", "Custom")
    monkeypatch.setenv("PORT", "8123")
    app = create_app()
    assert app.title == "Custom"
    assert app.state.settings.port == 8123


@pytest.mark.parametrize(
    "values",
    [
        {"port": 0},
        {"app_env": "production", "debug": True},
        {"api_v1_prefix": "v1"},
        {"cors_origins": ["https://*"]},
    ],
)
def test_invalid_configuration(values):
    with pytest.raises(ValidationError):
        Settings(**values)


def test_cors():
    client = TestClient(create_app())
    for origin, allowed in [
        ("http://localhost:3000", True),
        ("https://elsewhere.test", False),
    ]:
        headers = client.get("/health", headers={"Origin": origin}).headers
        assert (headers.get("access-control-allow-origin") == origin) == allowed


def test_local_host_header():
    client = TestClient(create_app())
    assert client.get("/health", headers={"Host": "outside.example"}).status_code == 400


def test_liveness_has_no_database_dependency(tmp_path):
    target = tmp_path / "unused" / "absent.db"
    with TestClient(create_app(Settings(database_url=f"sqlite:///{target}"))) as client:
        assert client.get("/health").json() == {"status": "ok"}
    assert not target.exists()
