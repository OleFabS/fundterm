from fastapi.testclient import TestClient

from fundterm import __version__
from fundterm.app import create_app


def test_health_and_spa(tmp_path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "index.html").write_text("<!doctype html><title>fundterm</title>")
    with TestClient(
        create_app(tmp_path / "data", frontend=frontend), base_url="http://127.0.0.1"
    ) as client:
        assert client.get("/api/health").json()["version"] == __version__
        assert "fundterm" in client.get("/").text
        assert "fundterm" in client.get("/company/NFLX").text
        assert client.get("/assets/missing.js").status_code == 404


def test_setup_saves_when_fchmod_is_unavailable(tmp_path, monkeypatch):
    import os

    from fundterm.config import Config, Identity

    monkeypatch.delattr(os, "fchmod", raising=False)
    identity = Identity(name="Windows User", email="windows@example.org")
    config = Config(tmp_path)
    config.save(identity)
    assert config.read() == identity
