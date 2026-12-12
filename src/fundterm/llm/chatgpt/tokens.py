import json
import os
import tempfile
import time
import uuid
from pathlib import Path

from pydantic import BaseModel


class ChatGptTokens(BaseModel):
    client_id: str | None = None
    host_id: str | None = None
    access_token: str | None = None
    refresh_token: str | None = None
    expires_at: float | None = None

    def is_signed_in(self) -> bool:
        return bool(self.access_token or self.refresh_token)

    def is_expired(self, *, now: float | None = None, leeway: float = 60.0) -> bool:
        if not self.access_token:
            return True
        if self.expires_at is None:
            return False
        current = time.time() if now is None else now
        return current >= self.expires_at - leeway


class TokenStore:
    """Atomic 0600 local store for ChatGPT OAuth tokens and dynamic client ID."""

    def __init__(self, directory: Path) -> None:
        self.path = directory / "chatgpt_tokens.json"

    def read(self) -> ChatGptTokens:
        try:
            raw = self.path.read_text()
        except FileNotFoundError:
            return ChatGptTokens()
        return ChatGptTokens.model_validate(json.loads(raw))

    def ensure_host_id(self) -> str:
        tokens = self.read()
        if tokens.host_id:
            return tokens.host_id
        host_id = str(uuid.uuid4())
        self.save(tokens.model_copy(update={"host_id": host_id}))
        return host_id

    def clear_tokens(self) -> ChatGptTokens:
        tokens = self.read()
        cleared = ChatGptTokens(client_id=tokens.client_id, host_id=tokens.host_id)
        self.save(cleared)
        return cleared

    def save(self, tokens: ChatGptTokens) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.path.parent, prefix=".chatgpt-tokens-")
        try:
            with os.fdopen(fd, "w") as stream:
                if hasattr(os, "fchmod"):
                    os.fchmod(stream.fileno(), 0o600)
                json.dump(tokens.model_dump(), stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            Path(name).unlink(missing_ok=True)
