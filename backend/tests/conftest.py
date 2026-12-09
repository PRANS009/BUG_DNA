import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def workspace(tmp_path):
    return tmp_path.resolve()


@pytest.fixture
def client_for(workspace):
    clients = []

    def make(**changes):
        changes.setdefault("auth_secret_key", "fixture-only-signing-key-for-restart-checks")
        changes.setdefault("database_url", f"sqlite:///{workspace / 'bugdna_test.db'}")
        client = TestClient(
            create_app(Settings(_env_file=None, scanner_authorized_roots=[workspace], **changes))
        )

        clients.append(client)
        return client

    yield make
    for client in clients:
        client.close()
        client.app.state.db_engine.dispose()


@pytest.fixture
def run_scan(workspace, client_for):
    def run(**changes):
        response = client_for(**changes).post(
            "/api/v1/scanner/scan", json={"project_path": str(workspace)}
        )
        assert response.status_code == 200
        return response.json()

    return run
