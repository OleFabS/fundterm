import json
import os
import secrets
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel

from fundterm.llm.chatgpt.oauth import code_challenge, generate_verifier

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_AUTH_URL = "https://openrouter.ai/auth"
OPENROUTER_KEY_EXCHANGE_URL = f"{OPENROUTER_BASE_URL}/auth/keys"
OPENROUTER_CALLBACK_PATH = "/auth/openrouter/callback"
PENDING_TTL_SECONDS = 600.0


class OpenRouterError(RuntimeError):
    """OpenRouter PKCE OAuth flow failed."""


class OpenRouterAuth(BaseModel):
    api_key: str | None = None

    def is_connected(self) -> bool:
        return bool(self.api_key and self.api_key.strip())


class OpenRouterStore:
    """Atomic 0600 local store for an OpenRouter PKCE-issued API key."""

    def __init__(self, directory: Path) -> None:
        self.path = directory / "openrouter_auth.json"

    def read(self) -> OpenRouterAuth:
        try:
            raw = self.path.read_text()
        except FileNotFoundError:
            return OpenRouterAuth()
        return OpenRouterAuth.model_validate(json.loads(raw))

    def clear(self) -> OpenRouterAuth:
        empty = OpenRouterAuth()
        self.save(empty)
        return empty

    def save(self, auth: OpenRouterAuth) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.path.parent, prefix=".openrouter-auth-")
        try:
            with os.fdopen(fd, "w") as stream:
                if hasattr(os, "fchmod"):
                    os.fchmod(stream.fileno(), 0o600)
                json.dump(auth.model_dump(), stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            Path(name).unlink(missing_ok=True)


@dataclass(frozen=True)
class PendingOpenRouterAuth:
    state: str
    verifier: str
    created_at: float


class OpenRouterOAuth:
    """PKCE OAuth client for OpenRouter (no client secret required)."""

    def __init__(
        self,
        store: OpenRouterStore,
        *,
        auth_url: str = OPENROUTER_AUTH_URL,
        key_exchange_url: str = OPENROUTER_KEY_EXCHANGE_URL,
    ) -> None:
        self.store = store
        self.auth_url = auth_url
        self.key_exchange_url = key_exchange_url
        self._pending: dict[str, PendingOpenRouterAuth] = {}

    def _prune_pending(self, now: float) -> None:
        expired = [
            key
            for key, item in self._pending.items()
            if now - item.created_at > PENDING_TTL_SECONDS
        ]
        for key in expired:
            self._pending.pop(key, None)

    def start(self, callback_base_url: str) -> tuple[str, PendingOpenRouterAuth]:
        now = time.time()
        self._prune_pending(now)
        state = secrets.token_urlsafe(32)
        verifier = generate_verifier()
        pending = PendingOpenRouterAuth(state=state, verifier=verifier, created_at=now)
        self._pending[state] = pending
        callback_url = f"{callback_base_url}?{urlencode({'state': state})}"
        params = {
            "callback_url": callback_url,
            "code_challenge": code_challenge(verifier),
            "code_challenge_method": "S256",
        }
        return f"{self.auth_url}?{urlencode(params)}", pending

    async def complete_callback(
        self, *, code: str, state: str, client: httpx.AsyncClient | None = None
    ) -> str:
        now = time.time()
        self._prune_pending(now)
        pending = self._pending.pop(state, None)
        if pending is None:
            raise OpenRouterError("Invalid or expired OpenRouter OAuth state.")
        if not code.strip():
            raise OpenRouterError("Missing OpenRouter authorization code.")
        payload = {
            "code": code.strip(),
            "code_verifier": pending.verifier,
            "code_challenge_method": "S256",
        }
        try:
            if client is not None:
                response = await client.post(self.key_exchange_url, json=payload)
            else:
                async with httpx.AsyncClient(
                    timeout=30, follow_redirects=False, trust_env=False
                ) as own_client:
                    response = await own_client.post(self.key_exchange_url, json=payload)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as error:
            raise OpenRouterError(
                f"OpenRouter authentication failed ({error.response.status_code})."
            ) from error
        except (httpx.HTTPError, ValueError) as error:
            raise OpenRouterError(f"OpenRouter authentication request failed: {error}") from error

        key = body.get("key") if isinstance(body, dict) else None
        if not isinstance(key, str) or not key.strip():
            raise OpenRouterError("OpenRouter authentication returned no API key.")
        clean_key = key.strip()
        self.store.save(OpenRouterAuth(api_key=clean_key))
        return clean_key
