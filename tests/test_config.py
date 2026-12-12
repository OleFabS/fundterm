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
        response = client.post("/api/llm", json={"provider": "unknown-provider"})
    assert response.status_code == 422


def test_claude_choice_hidden_without_dev(tmp_path, monkeypatch):
    monkeypatch.delenv("FUNDTERM_DEV", raising=False)
    app = create_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        keys = [choice["key"] for choice in client.get("/api/llm").json()["choices"]]
    assert keys == ["chatgpt", "openrouter", "gemini", "anthropic", "openai"]


@pytest.mark.parametrize("url", ["file:///tmp/x", "not a url"])
def test_invalid_base_url_is_refused(tmp_path, url):
    config = Config(tmp_path)
    with pytest.raises(ValueError):
        config.save_llm(LlmSettings(provider="openai", base_url=url, model="qwen"))


def test_saved_claude_availability_depends_on_dev(tmp_path, monkeypatch):
    monkeypatch.delenv("FUNDTERM_DEV", raising=False)
    app = create_app(tmp_path)
    app.state.config.save_llm(LlmSettings(provider="claude", model="Haiku 5.5 low"))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        result = client.get("/api/llm").json()
        assert result["provider"] == "claude"
        assert result["available"] is False
        assert "FUNDTERM_DEV=1" in result["reason"]
        assert app.state.config.read_llm().model == "Haiku 5.5 low"
        monkeypatch.setenv("FUNDTERM_DEV", "1")
        result = client.get("/api/llm").json()
        assert result["available"] is True
        assert result["reason"] is None


def test_model_without_provider_is_rejected(tmp_path):
    app = create_app(tmp_path)
    app.state.config.save_llm(LlmSettings(provider="claude"))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.post("/api/llm", json={"provider": None, "model": "Haiku 5.5 low"})
    assert response.status_code == 422
    assert app.state.config.read_llm().provider == "claude"


@pytest.fixture
def mock_endpoint(monkeypatch):
    import httpx

    from fundterm.api import llm

    requests = []
    real_client = httpx.AsyncClient

    def handle(request):
        requests.append(request)
        if request.url.path.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": "qwen"}]})
        if request.url.path.endswith("/redirect/models"):
            return httpx.Response(307, headers={"Location": "https://other.example/models"})
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "b"}, {"id": "a"}, {"id": "a"}, {}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    def client(**kwargs):
        return real_client(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(llm.httpx, "AsyncClient", client)
    return requests


def test_models_keep_key_at_saved_endpoint(tmp_path, mock_endpoint):
    app = create_app(tmp_path)
    settings = LlmSettings(
        provider="openai",
        base_url="https://example.org/v1",
        model="b",
        api_key="secret",
    )
    app.state.config.save_llm(settings)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/api/llm/models").json() == {"models": ["a", "b"]}
        assert client.get(
            "/api/llm/models", params={"base_url": "https://example.org/other"}
        ).json() == {"models": ["a", "b"]}
        assert client.get("/api/llm/models", params={"base_url": ""}).json() == {"models": ["qwen"]}
    saved, edited, ollama = mock_endpoint
    assert str(saved.url) == "https://example.org/v1/models"
    assert saved.headers["Authorization"] == "Bearer secret"
    assert str(edited.url) == "https://example.org/other/models"
    assert "Authorization" not in edited.headers
    assert str(ollama.url) == "http://127.0.0.1:11434/api/tags"
    assert "Authorization" not in ollama.headers


def test_models_do_not_follow_redirect(tmp_path, mock_endpoint):
    app = create_app(tmp_path)
    app.state.config.save_llm(
        LlmSettings(
            provider="openai",
            base_url="https://example.org/redirect",
            api_key="secret",
        )
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/api/llm/models").status_code == 502
    assert len(mock_endpoint) == 1


def test_connection_uses_draft_without_saving(tmp_path, mock_endpoint):
    app = create_app(tmp_path)
    settings = LlmSettings(
        provider="openai",
        base_url="https://example.org/v1",
        model="old",
        api_key="secret",
    )
    app.state.config.save_llm(settings)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.post(
            "/api/llm/test",
            json={
                "provider": "openai",
                "base_url": "https://other.example/v1",
                "model": "new",
            },
        )
        assert response.json() == {"ok": True}
    (upstream,) = mock_endpoint
    assert str(upstream.url) == "https://other.example/v1/chat/completions"
    assert "Authorization" not in upstream.headers
    assert json.loads(upstream.content)["model"] == "new"
    assert app.state.config.read_llm() == settings
