import json
import stat

import pytest
from fastapi.testclient import TestClient

from fundterm.app import create_app
from fundterm.config import Config, Identity, LlmSettings


def test_identity_and_llm_settings_share_one_file(tmp_path):
    config = Config(tmp_path)
    identity = Identity(name="Alice", email="alice@example.org")
    config.save(identity)
    config.save_llm(
        LlmSettings(provider="openai", base_url="http://127.0.0.1:11434/v1", model="qwen")
    )
    assert config.read() == identity
    assert config.read_llm().model == "qwen"
    assert stat.S_IMODE((tmp_path / "config.json").stat().st_mode) == 0o600


def test_legacy_identity_file_still_reads(tmp_path):
    (tmp_path / "config.json").write_text(
        json.dumps({"name": "Alice", "email": "alice@example.org"})
    )
    config = Config(tmp_path)
    assert config.read().name == "Alice"
    assert config.read_llm().provider is None


def test_api_key_never_returned(tmp_path):
    app = create_app(tmp_path)
    app.state.config.save(Identity(name="Alice", email="alice@example.org"))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        saved = client.post(
            "/api/llm",
            json={"provider": "openai", "model": "qwen", "api_key": "sk-secret"},
        )
        assert saved.status_code == 200
        assert "sk-secret" not in saved.text
        assert saved.json()["has_api_key"] is True
        assert "sk-secret" not in client.get("/api/llm").text
        # A blank key keeps the stored one rather than clearing it.
        client.post("/api/llm", json={"provider": "openai", "model": "qwen2", "api_key": ""})
        assert app.state.config.read_llm().api_key == "sk-secret"


def test_unknown_provider_is_refused(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.post("/api/llm", json={"provider": "gemini"})
    assert response.status_code == 422


def test_claude_choice_hidden_without_dev(tmp_path, monkeypatch):
    monkeypatch.delenv("FUNDTERM_DEV", raising=False)
    app = create_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        keys = [choice["key"] for choice in client.get("/api/llm").json()["choices"]]
    assert keys == ["openai"]


@pytest.mark.parametrize("url", ["file:///tmp/x", "not a url"])
def test_invalid_base_url_is_refused(tmp_path, url):
    config = Config(tmp_path)
    with pytest.raises(ValueError):
        config.save_llm(LlmSettings(provider="openai", base_url=url, model="qwen"))
