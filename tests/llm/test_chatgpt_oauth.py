import base64
import hashlib
import os
import stat
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from fundterm.llm.chatgpt.oauth import (
    DEFAULT_SCOPES,
    DYNAMIC_CLIENT_ID,
    ChatGptOAuth,
    OAuthError,
    code_challenge,
)
from fundterm.llm.chatgpt.tokens import ChatGptTokens, TokenStore


def test_token_store_writes_atomically_with_0600_permissions(tmp_path: Path) -> None:
    store = TokenStore(tmp_path)
    assert store.read() == ChatGptTokens()
    assert not store.read().is_signed_in()

    saved = ChatGptTokens(
        client_id="oaiapp_dynamic_123",
        host_id="host-uuid-1",
        access_token="access-1",
        refresh_token="refresh-1",
        expires_at=time.time() + 3600,
    )
    store.save(saved)

    mode = stat.S_IMODE(os.stat(store.path).st_mode)
    assert mode == 0o600
    assert store.read() == saved
    assert store.read().is_signed_in()
    assert not list(tmp_path.glob(".chatgpt-tokens-*"))


def test_clear_tokens_preserves_dynamic_client_id_and_host_id(tmp_path: Path) -> None:
    store = TokenStore(tmp_path)
    store.save(
        ChatGptTokens(
            client_id="oaiapp_saved_456",
            host_id="host-uuid-2",
            access_token="access-1",
            refresh_token="refresh-1",
            expires_at=time.time() + 3600,
        )
    )
    store.clear_tokens()

    loaded = store.read()
    assert not loaded.is_signed_in()
    assert loaded.access_token is None
    assert loaded.refresh_token is None
    assert loaded.expires_at is None
    assert loaded.client_id == "oaiapp_saved_456"
    assert loaded.host_id == "host-uuid-2"


@pytest.mark.anyio
async def test_first_login_uses_dynamic_client_and_saves_issued_client_id(tmp_path: Path) -> None:
    store = TokenStore(tmp_path)
    oauth = ChatGptOAuth(store)
    redirect_uri = "http://127.0.0.1:8765/auth/callback"

    url, pending = oauth.start(redirect_uri)
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    assert parsed.scheme == "https"
    assert parsed.netloc == "auth.openai.com"
    assert parsed.path == "/oauth/authorize"
    assert query["client_id"] == [DYNAMIC_CLIENT_ID]
    assert query["redirect_uri"] == [redirect_uri]
    assert query["response_type"] == ["code"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["scope"] == [DEFAULT_SCOPES]
    assert query["agent_name_hint"] == ["fundterm"]
    assert query["ext_agent_host_id"] == [store.read().host_id]
    expected_challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(pending.verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    assert query["code_challenge"] == [expected_challenge]
    assert code_challenge(pending.verifier) == expected_challenge

    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == oauth.token_url
        body = parse_qs(request.content.decode("utf-8"))
        captured.update({k: v[0] for k, v in body.items()})
        return httpx.Response(
            200,
            json={
                "access_token": "tok-access-1",
                "refresh_token": "tok-refresh-1",
                "expires_in": 3600,
                "client_id": "oaiapp_assigned_789",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        tokens = await oauth.complete_callback(
            code="auth-code-1",
            state=pending.state,
            returned_client_id="oaiapp_assigned_789",
            client=client,
        )

    assert captured["grant_type"] == "authorization_code"
    assert captured["code"] == "auth-code-1"
    assert captured["client_id"] == "oaiapp_assigned_789"
    assert captured["code_verifier"] == pending.verifier
    assert captured["redirect_uri"] == redirect_uri
    assert tokens.client_id == "oaiapp_assigned_789"
    assert tokens.access_token == "tok-access-1"
    assert tokens.refresh_token == "tok-refresh-1"
    assert stat.S_IMODE(os.stat(store.path).st_mode) == 0o600

    # Second login reuses the dynamically assigned client_id.
    second_url, second_pending = oauth.start(redirect_uri)
    second_query = parse_qs(urlsplit(second_url).query)
    assert second_query["client_id"] == ["oaiapp_assigned_789"]
    assert second_pending.client_id == "oaiapp_assigned_789"


@pytest.mark.anyio
async def test_callback_rejects_wrong_state(tmp_path: Path) -> None:
    store = TokenStore(tmp_path)
    oauth = ChatGptOAuth(store)
    oauth.start("http://127.0.0.1:8765/auth/callback")

    with pytest.raises(OAuthError, match="state"):
        await oauth.complete_callback(code="auth-code-1", state="wrong-state")


@pytest.mark.anyio
async def test_expired_access_token_refreshes_and_rotates_refresh_token(tmp_path: Path) -> None:
    store = TokenStore(tmp_path)
    store.save(
        ChatGptTokens(
            client_id="oaiapp_assigned_789",
            host_id="host-uuid-3",
            access_token="old-access",
            refresh_token="old-refresh",
            expires_at=time.time() - 10,
        )
    )
    oauth = ChatGptOAuth(store)
    calls: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = parse_qs(request.content.decode("utf-8"))
        calls.append({k: v[0] for k, v in body.items()})
        return httpx.Response(
            200,
            json={
                "access_token": "new-access",
                "refresh_token": "new-refresh",
                "expires_in": 7200,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        token = await oauth.valid_access_token(client=client)

    assert token == "new-access"
    assert len(calls) == 1
    assert calls[0]["grant_type"] == "refresh_token"
    assert calls[0]["refresh_token"] == "old-refresh"
    assert calls[0]["client_id"] == "oaiapp_assigned_789"

    persisted = store.read()
    assert persisted.access_token == "new-access"
    assert persisted.refresh_token == "new-refresh"
    assert persisted.expires_at is not None and persisted.expires_at > time.time() + 3600
    assert stat.S_IMODE(os.stat(store.path).st_mode) == 0o600


@pytest.mark.anyio
async def test_api_chatgpt_start_callback_logout_and_registry(tmp_path: Path) -> None:
    from fundterm.app import create_app
    from fundterm.config import LlmSettings
    from fundterm.llm.chatgpt.adapter import ChatGptAdapter
    from fundterm.llm.registry import build, unavailable_reason

    app = create_app(tmp_path)
    assert (
        unavailable_reason(LlmSettings(provider="chatgpt", model="gpt-5-mini"), directory=tmp_path)
        is not None
    )
    assert build(LlmSettings(provider="chatgpt", model="gpt-5-mini"), directory=tmp_path) is None

    transport = httpx.ASGITransport(app=app)
    headers = {"host": "127.0.0.1:8000", "content-type": "application/json"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
        start_resp = await client.post("/api/llm/chatgpt/start", headers=headers, json={})
        assert start_resp.status_code == 200
        auth_url = start_resp.json()["auth_url"]
        query = parse_qs(urlsplit(auth_url).query)
        assert query["redirect_uri"] == ["http://127.0.0.1:8000/auth/callback"]

        bad_cb = await client.get(
            "/auth/callback?code=abc&state=forged",
            headers={"host": "127.0.0.1:8000"},
            follow_redirects=False,
        )
        assert bad_cb.status_code == 302
        assert bad_cb.headers["location"] == "/settings?chatgpt=error"

        # Simulate a completed login via token store and verify settings + registry + logout.
        app.state.chatgpt_oauth.store.save(
            ChatGptTokens(
                client_id="oaiapp_live_1",
                host_id="host-1",
                access_token="access-ok",
                refresh_token="refresh-ok",
                expires_at=time.time() + 3600,
            )
        )
        settings_resp = await client.get("/api/llm", headers={"host": "127.0.0.1:8000"})
        assert settings_resp.status_code == 200
        assert settings_resp.json()["chatgpt_signed_in"] is True

        provider = build(LlmSettings(provider="chatgpt", model="gpt-5-mini"), directory=tmp_path)
        assert isinstance(provider, ChatGptAdapter)

        logout_resp = await client.post("/api/llm/chatgpt/logout", headers=headers, json={})
        assert logout_resp.status_code == 200
        assert logout_resp.json()["chatgpt_signed_in"] is False
        assert app.state.chatgpt_oauth.store.read().client_id == "oaiapp_live_1"
