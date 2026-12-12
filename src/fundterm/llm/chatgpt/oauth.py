import asyncio
import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from fundterm.llm.chatgpt.tokens import ChatGptTokens, TokenStore

AUTH_BASE = "https://auth.openai.com"
AUTHORIZE_URL = f"{AUTH_BASE}/oauth/authorize"
TOKEN_URL = f"{AUTH_BASE}/oauth/token"
DYNAMIC_CLIENT_ID = "dynamic_agent_client"
AGENT_NAME = "fundterm"
DEFAULT_SCOPES = "openid profile email offline_access chatgpt.tokens.use.direct"
CALLBACK_PATH = "/auth/callback"
PENDING_TTL_SECONDS = 600.0


class OAuthError(RuntimeError):
    """Sign in with ChatGPT OAuth flow or token refresh failed."""


def generate_verifier() -> str:
    return secrets.token_urlsafe(64)


def code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class PendingAuth:
    state: str
    nonce: str
    verifier: str
    redirect_uri: str
    client_id: str
    created_at: float


class ChatGptOAuth:
    """PKCE OAuth client with dynamic client registration for Sign in with ChatGPT."""

    def __init__(
        self,
        store: TokenStore,
        *,
        authorize_url: str = AUTHORIZE_URL,
        token_url: str = TOKEN_URL,
        scopes: str = DEFAULT_SCOPES,
    ) -> None:
        self.store = store
        self.authorize_url = authorize_url
        self.token_url = token_url
        self.scopes = scopes
        self._pending: dict[str, PendingAuth] = {}
        self._refresh_lock = asyncio.Lock()

    def _prune_pending(self, now: float) -> None:
        expired = [
            key
            for key, item in self._pending.items()
            if now - item.created_at > PENDING_TTL_SECONDS
        ]
        for key in expired:
            self._pending.pop(key, None)

    def start(self, redirect_uri: str) -> tuple[str, PendingAuth]:
        now = time.time()
        self._prune_pending(now)
        tokens = self.store.read()
        host_id = self.store.ensure_host_id()
        client_id = tokens.client_id or DYNAMIC_CLIENT_ID
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        verifier = generate_verifier()
        pending = PendingAuth(
            state=state,
            nonce=nonce,
            verifier=verifier,
            redirect_uri=redirect_uri,
            client_id=client_id,
            created_at=now,
        )
        self._pending[state] = pending
        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": self.scopes,
            "code_challenge": code_challenge(verifier),
            "code_challenge_method": "S256",
            "state": state,
            "nonce": nonce,
            "ext_agent_host_id": host_id,
            "agent_name_hint": AGENT_NAME,
        }
        return f"{self.authorize_url}?{urlencode(params)}", pending

    async def complete_callback(
        self,
        *,
        code: str,
        state: str,
        returned_client_id: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> ChatGptTokens:
        now = time.time()
        self._prune_pending(now)
        pending = self._pending.pop(state, None)
        if pending is None:
            raise OAuthError("Invalid or expired OAuth state.")
        if not code.strip():
            raise OAuthError("Missing authorization code.")

        effective_client_id = (returned_client_id or "").strip() or pending.client_id
        payload = {
            "grant_type": "authorization_code",
            "code": code.strip(),
            "redirect_uri": pending.redirect_uri,
            "client_id": effective_client_id,
            "code_verifier": pending.verifier,
        }
        body = await self._post_token(payload, client=client)
        return self._persist_token_response(body, fallback_client_id=effective_client_id)

    async def refresh(self, *, client: httpx.AsyncClient | None = None) -> ChatGptTokens:
        async with self._refresh_lock:
            tokens = self.store.read()
            if not tokens.refresh_token:
                raise OAuthError("ChatGPT session expired. Sign in again.")
            effective_client_id = tokens.client_id or DYNAMIC_CLIENT_ID
            payload = {
                "grant_type": "refresh_token",
                "refresh_token": tokens.refresh_token,
                "client_id": effective_client_id,
            }
            body = await self._post_token(payload, client=client)
            return self._persist_token_response(
                body,
                fallback_client_id=effective_client_id,
                fallback_refresh_token=tokens.refresh_token,
            )

    async def valid_access_token(self, *, client: httpx.AsyncClient | None = None) -> str:
        tokens = self.store.read()
        if not tokens.is_signed_in():
            raise OAuthError("Sign in with ChatGPT first.")
        if not tokens.is_expired() and tokens.access_token:
            return tokens.access_token
        refreshed = await self.refresh(client=client)
        if not refreshed.access_token:
            raise OAuthError("ChatGPT token refresh returned no access token.")
        return refreshed.access_token

    async def _post_token(
        self, payload: dict[str, str], *, client: httpx.AsyncClient | None = None
    ) -> dict[str, object]:
        try:
            if client is not None:
                response = await client.post(self.token_url, data=payload)
            else:
                async with httpx.AsyncClient(
                    timeout=30, follow_redirects=False, trust_env=False
                ) as own_client:
                    response = await own_client.post(self.token_url, data=payload)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as error:
            detail = _extract_oauth_error(error.response)
            raise OAuthError(
                f"ChatGPT authentication failed ({error.response.status_code}): {detail}"
            ) from error
        except (httpx.HTTPError, ValueError) as error:
            raise OAuthError(f"ChatGPT authentication request failed: {error}") from error
        if not isinstance(body, dict):
            raise OAuthError("ChatGPT authentication returned an unexpected response.")
        return body

    def _persist_token_response(
        self,
        body: dict[str, object],
        *,
        fallback_client_id: str,
        fallback_refresh_token: str | None = None,
    ) -> ChatGptTokens:
        access_token = body.get("access_token")
        if not isinstance(access_token, str) or not access_token.strip():
            raise OAuthError("ChatGPT authentication returned no access token.")

        refresh_raw = body.get("refresh_token")
        refresh_token = (
            refresh_raw.strip()
            if isinstance(refresh_raw, str) and refresh_raw.strip()
            else fallback_refresh_token
        )

        expires_in = body.get("expires_in")
        expires_at: float | None = None
        if isinstance(expires_in, int | float) and expires_in > 0:
            expires_at = time.time() + float(expires_in)

        existing = self.store.read()
        raw_client_id = body.get("client_id")
        candidate_client_id = (
            raw_client_id.strip()
            if isinstance(raw_client_id, str) and raw_client_id.strip()
            else fallback_client_id
        )
        persisted_client_id = (
            candidate_client_id
            if candidate_client_id and candidate_client_id != DYNAMIC_CLIENT_ID
            else existing.client_id
        )

        updated = ChatGptTokens(
            client_id=persisted_client_id,
            host_id=existing.host_id or self.store.ensure_host_id(),
            access_token=access_token.strip(),
            refresh_token=refresh_token,
            expires_at=expires_at,
        )
        self.store.save(updated)
        return updated


def _extract_oauth_error(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text.strip()[:200] or "unknown error"
    if isinstance(payload, dict):
        for key in ("error_description", "error", "detail"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return "unknown error"
