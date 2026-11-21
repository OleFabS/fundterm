import json
import os
import re
import tempfile
from pathlib import Path

from pydantic import BaseModel, field_validator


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
            raise ValueError("Bitte eine gültige E-Mail eingeben")
        return value

    @property
    def user_agent(self) -> str:
        return f"fundterm {self.name} {self.email}"


class Config:
    def __init__(self, directory: Path) -> None:
        self.path = directory / "config.json"

    def read(self) -> Identity | None:
        try:
            text = self.path.read_text()
        except FileNotFoundError:
            return None
        return Identity.model_validate_json(text)

    def save(self, identity: Identity) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.path.parent, prefix=".config-")
        try:
            with os.fdopen(fd, "w") as stream:
                if hasattr(os, "fchmod"):
                    os.fchmod(stream.fileno(), 0o600)
                json.dump(identity.model_dump(), stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            Path(name).unlink(missing_ok=True)
