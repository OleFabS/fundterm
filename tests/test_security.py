import pytest
from fastapi.testclient import TestClient

from fundterm.app import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1:8123") as client:
        yield client


def test_host_and_origin_boundaries(client):
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 403
    assert client.get("/api/health", headers={"host": "127.0.0.1.evil"}).status_code == 403
    assert (
        client.post(
            "/api/settings", json={}, headers={"origin": "https://evil.example"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/settings", json={}, headers={"origin": "http://127.0.0.1:9999"}
        ).status_code
        == 403
    )
    assert client.post("/api/settings", data={"name": "Alice"}).status_code == 415
    assert client.get("/api/kpi/extract").status_code == 404


def test_setup_and_validation(client):
    assert client.get("/api/company/NFLX").status_code == 428
    assert client.post("/api/settings", json={"name": "Alice", "email": "bad"}).status_code == 422
    result = client.post("/api/settings", json={"name": "Alice", "email": "alice@example.org"})
    assert result.status_code == 200
    assert result.json()["configured"]


def test_config_survives_restart(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        client.post("/api/settings", json={"name": "Alice", "email": "alice@example.org"})
    assert (tmp_path / "config.json").stat().st_mode & 0o777 == 0o600
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        assert client.get("/api/settings").json() == {"configured": True}


def test_localhost_host_is_accepted(client):
    assert client.get("/api/health", headers={"host": "localhost:8123"}).status_code == 200
    assert client.get("/api/health", headers={"host": "localhost.evil"}).status_code == 403


@pytest.mark.parametrize("fetch_site", ["cross-site", "same-site"])
def test_api_rejects_requests_not_from_same_origin(client, fetch_site):
    assert client.get("/api/health", headers={"sec-fetch-site": fetch_site}).status_code == 403
    assert (
        client.get("/api/company/NFLX", headers={"sec-fetch-site": fetch_site}).status_code == 403
    )


@pytest.mark.parametrize("fetch_site", ["same-origin", "none"])
def test_api_accepts_same_origin_and_direct_navigation(client, fetch_site):
    assert client.get("/api/health", headers={"sec-fetch-site": fetch_site}).status_code == 200
