import os
import stat
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from fundterm.llm.openrouter import (
    OpenRouterAuth,
    OpenRouterError,
    OpenRouterOAuth,
    OpenRouterStore,
)


def test_openrouter_store_writes_0600_atomically(tmp_path: Path) -> None:
    store = OpenRouterStore(tmp_path)
    assert not store.read().is_connected()

    store.save(OpenRouterAuth(api_key="sk-or-v1-secret"))
    mode = stat.S_IMODE(os.stat(store.path).st_mode)
    assert mode == 0o600
    assert store.read().is_connected()
    assert store.read().api_key == "sk-or-v1-secret"

    store.clear()
    assert not store.read().is_connected()
    assert store.read().api_key is None


@pytest.mark.anyio
async def test_openrouter_pkce_flow_exchanges_code_and_persists_key(tmp_path: Path) -> None:
    store = OpenRouterStore(tmp_path)
    oauth = OpenRouterOAuth(store)
    auth_url, pending = oauth.start("http://127.0.0.1:8000/auth/openrouter/callback")

    parsed = urlsplit(auth_url)
    query = parse_qs(parsed.query)
    assert parsed.scheme == "https"
    assert parsed.netloc == "openrouter.ai"
    assert parsed.path == "/auth"
    assert query["code_challenge_method"] == ["S256"]
    assert "code_challenge" in query
    cb_query = parse_qs(urlsplit(query["callback_url"][0]).query)
    assert cb_query["state"] == [pending.state]

    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == oauth.key_exchange_url
        import json

        captured.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"key": "sk-or-v1-issued-123", "user_id": "user_1"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        key = await oauth.complete_callback(code="or-code-1", state=pending.state, client=client)

    assert key == "sk-or-v1-issued-123"
    assert captured == {
        "code": "or-code-1",
        "code_verifier": pending.verifier,
        "code_challenge_method": "S256",
    }
    assert store.read().api_key == "sk-or-v1-issued-123"
    assert stat.S_IMODE(os.stat(store.path).st_mode) == 0o600


@pytest.mark.anyio
async def test_openrouter_callback_rejects_wrong_state(tmp_path: Path) -> None:
    oauth = OpenRouterOAuth(OpenRouterStore(tmp_path))
    oauth.start("http://127.0.0.1:8000/auth/openrouter/callback")

    with pytest.raises(OpenRouterError, match="state"):
        await oauth.complete_callback(code="or-code-1", state="forged")


@pytest.mark.anyio
async def test_api_openrouter_and_gemini_anthropic_registry(tmp_path: Path) -> None:
    from fundterm.app import create_app
    from fundterm.config import LlmSettings
    from fundterm.llm.anthropic import AnthropicAdapter
    from fundterm.llm.openai_compat import OpenAICompatible
    from fundterm.llm.registry import GEMINI_BASE_URL, build, unavailable_reason

    app = create_app(tmp_path)
    assert (
        unavailable_reason(
            LlmSettings(provider="openrouter", model="google/gemini-2.5-flash-lite"),
            directory=tmp_path,
        )
        is not None
    )
    assert (
        unavailable_reason(
            LlmSettings(provider="gemini", model="gemini-2.5-flash-lite"),
            directory=tmp_path,
        )
        is not None
    )
    assert (
        unavailable_reason(
            LlmSettings(provider="anthropic", model="claude-haiku-4-5"),
            directory=tmp_path,
        )
        is not None
    )

    gemini_provider = build(
        LlmSettings(provider="gemini", model="gemini-2.5-flash-lite", api_key="gem-key"),
        directory=tmp_path,
    )
    assert isinstance(gemini_provider, OpenAICompatible)
    assert gemini_provider.base_url == GEMINI_BASE_URL

    anthropic_provider = build(
        LlmSettings(provider="anthropic", model="claude-haiku-4-5", api_key="ant-key"),
        directory=tmp_path,
    )
    assert isinstance(anthropic_provider, AnthropicAdapter)

    transport = httpx.ASGITransport(app=app)
    headers = {"host": "127.0.0.1:8000", "content-type": "application/json"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
        start_resp = await client.post("/api/llm/openrouter/start", headers=headers, json={})
        assert start_resp.status_code == 200
        assert "openrouter.ai/auth" in start_resp.json()["auth_url"]

        bad_cb = await client.get(
            "/auth/openrouter/callback?code=abc&state=forged",
            headers={"host": "127.0.0.1:8000"},
            follow_redirects=False,
        )
        assert bad_cb.status_code == 302
        assert bad_cb.headers["location"] == "/settings?openrouter=error"

        app.state.openrouter_oauth.store.save(OpenRouterAuth(api_key="sk-or-v1-live"))
        settings_resp = await client.get("/api/llm", headers={"host": "127.0.0.1:8000"})
        assert settings_resp.status_code == 200
        assert settings_resp.json()["openrouter_connected"] is True

        or_provider = build(
            LlmSettings(provider="openrouter", model="google/gemini-2.5-flash-lite"),
            directory=tmp_path,
        )
        assert isinstance(or_provider, OpenAICompatible)

        logout_resp = await client.post("/api/llm/openrouter/logout", headers=headers, json={})
        assert logout_resp.status_code == 200
        assert logout_resp.json()["openrouter_connected"] is False
