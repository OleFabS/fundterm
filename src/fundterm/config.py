import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, field_validator

from fundterm import text


class Identity(BaseModel):
    name: str
    email: str

    @field_validator("name", "email")
    @classmethod
    def clean(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 200 or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid SEC identity")
        return value

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        if not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", value):
            raise ValueError(text.ENTER_A_VALID_EMAIL_ADDRESS)
        return value

    @property
    def user_agent(self) -> str:
        return f"fundterm {self.name} {self.email}"


class LlmSettings(BaseModel):
    provider: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None

    @field_validator("provider")
    @classmethod
    def known_provider(cls, value: str | None) -> str | None:
        if value not in {None, "chatgpt", "openrouter", "gemini", "anthropic", "openai"}:
            raise ValueError(text.UNKNOWN_LANGUAGE_MODEL_PROVIDER)
        return value

    @field_validator("base_url")
    @classmethod
    def local_or_https(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlsplit(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError(text.INVALID_BASE_URL)
        return value.strip()

    def public(self) -> dict:
        """Everything except the key, which never leaves the process."""
        return {
            "provider": self.provider,
            "base_url": self.base_url,
            "model": self.model,
            "has_api_key": bool(self.api_key),
        }


class StoredConfig(BaseModel):
    identity: Identity | None = None
    llm: LlmSettings = LlmSettings()


class Config:
    def __init__(self, directory: Path) -> None:
        self.path = directory / "config.json"

    def _read_file(self) -> str | None:
        try:
            return self.path.read_text()
        except FileNotFoundError:
            return None

    def _load(self) -> StoredConfig:
        text = self._read_file()
        if text is None:
            return StoredConfig()
        data = json.loads(text)
        # Older versions wrote the identity at the top level; keep reading them.
        if "identity" not in data and "llm" not in data:
            return StoredConfig(identity=Identity.model_validate(data))
        llm_data = data.get("llm")
        if isinstance(llm_data, dict):
            try:
                llm = LlmSettings.model_validate(llm_data)
            except ValueError:
                llm = LlmSettings()
        else:
            llm = LlmSettings()
        identity_data = data.get("identity")
        identity = Identity.model_validate(identity_data) if identity_data is not None else None
        return StoredConfig(identity=identity, llm=llm)

    def read(self) -> Identity | None:
        return self._load().identity

    def read_llm(self) -> LlmSettings:
        return self._load().llm

    def save(self, identity: Identity) -> None:
        self._write(StoredConfig(identity=identity, llm=self.read_llm()))

    def save_llm(self, settings: LlmSettings) -> None:
        self._write(StoredConfig(identity=self.read(), llm=settings))

    def _write(self, config: StoredConfig) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.path.parent, prefix=".config-")
        try:
            with os.fdopen(fd, "w") as stream:
                if hasattr(os, "fchmod"):
                    os.fchmod(stream.fileno(), 0o600)
                json.dump(config.model_dump(), stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            Path(name).unlink(missing_ok=True)
