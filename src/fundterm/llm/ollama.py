"""Ollama's native chat API.

The OpenAI-compatible endpoint of Ollama ignores `think: false` for models that
reason: the whole token budget goes to the thinking field and the content field
comes back empty. The native `/api/chat` route honours it, so local models use
this adapter. Remote OpenAI-compatible providers use `openai_compat.py`.
"""

import json
from typing import Any

import httpx
from pydantic import BaseModel

from fundterm import text as messages
from fundterm.llm.base import LlmError, validate


class Ollama:
    name = "Ollama"

    def __init__(self, base_url: str = "http://127.0.0.1:11434", model: str = "") -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model

    async def complete[Schema: BaseModel](
        self, *, instructions: str, text: str, schema: type[Schema], context: str = ""
    ) -> Schema:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": text},
            ],
            # No `format`: small models collapse fields under a JSON schema
            # (dropping `value` into `row`), while the prompt alone yields a
            # clean object that Pydantic validates anyway.
            "format": "json",
            # Reasoning models otherwise spend every token on thinking and return
            # an empty content field.
            "think": False,
            "stream": False,
            "options": {"temperature": 0},
        }
        try:
            # A local server must not be reached through an HTTP proxy that the
            # environment sets for remote traffic.
            async with httpx.AsyncClient(timeout=300, trust_env=False) as client:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
                body = response.json()
        except httpx.TimeoutException as error:
            raise LlmError(messages.MODEL_TIMEOUT.format(self.name)) from error
        except (httpx.HTTPError, ValueError) as error:
            raise LlmError(messages.MODEL_UNREACHABLE.format(self.name, error)) from error
        message = body.get("message") or {}
        content = message.get("content") or ""
        if not content.strip():
            reason = body.get("done_reason") or "leer"
            raise LlmError(messages.MODEL_EMPTY_RESPONSE_REASON.format(self.name, reason))
        try:
            parsed = json.loads(content)
        except ValueError as error:
            raise LlmError(messages.MODEL_INVALID_JSON.format(self.name)) from error
        return validate(schema, parsed, self.name)
