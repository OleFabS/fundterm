from typing import Any

import httpx
from pydantic import BaseModel

from fundterm import text as messages
from fundterm.llm.base import LlmError, validate
from fundterm.llm.openai_compat import strict_schema

ANTHROPIC_BASE_URL = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2023-06-01"


def _error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text.strip()[:200] or f"HTTP {response.status_code}"
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            msg = error.get("message")
            if isinstance(msg, str) and msg.strip():
                return msg.strip()
    return f"HTTP {response.status_code}"


class AnthropicAdapter:
    """Calls the official Anthropic Messages API using a standard API key."""

    def __init__(
        self,
        model: str,
        *,
        api_key: str,
        base_url: str = ANTHROPIC_BASE_URL,
        name: str = "Anthropic Claude",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.name = name
        self._client = client

    async def complete[Schema: BaseModel](
        self, *, instructions: str, text: str, schema: type[Schema], context: str = ""
    ) -> Schema:
        tool_name = f"emit_{schema.__name__.lower()}"
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 4096,
            "temperature": 0,
            "system": instructions,
            "messages": [{"role": "user", "content": text}],
            "tools": [
                {
                    "name": tool_name,
                    "description": f"Return the structured {schema.__name__} response.",
                    "input_schema": strict_schema(schema),
                }
            ],
            "tool_choice": {"type": "tool", "name": tool_name},
        }
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        url = f"{self.base_url}/messages"
        try:
            if self._client is not None:
                response = await self._client.post(url, headers=headers, json=payload)
            else:
                async with httpx.AsyncClient(
                    timeout=120, follow_redirects=False, trust_env=False
                ) as own_client:
                    response = await own_client.post(url, headers=headers, json=payload)
            if response.status_code >= 400:
                raise LlmError(
                    messages.MODEL_UNREACHABLE.format(self.name, _error_detail(response))
                )
            body = response.json()
        except LlmError:
            raise
        except (httpx.HTTPError, ValueError) as error:
            raise LlmError(messages.MODEL_UNREACHABLE.format(self.name, error)) from error

        content = body.get("content") if isinstance(body, dict) else None
        if isinstance(content, list):
            for block in content:
                if (
                    isinstance(block, dict)
                    and block.get("type") == "tool_use"
                    and isinstance(block.get("input"), dict)
                ):
                    return validate(schema, block["input"], self.name)
        raise LlmError(messages.MODEL_EMPTY_RESPONSE.format(self.name))


async def list_models(
    api_key: str,
    *,
    base_url: str = ANTHROPIC_BASE_URL,
    client: httpx.AsyncClient | None = None,
) -> list[str]:
    headers = {
        "x-api-key": api_key,
        "anthropic-version": ANTHROPIC_VERSION,
    }
    url = f"{base_url.rstrip('/')}/models"
    if client is not None:
        response = await client.get(url, headers=headers)
    else:
        async with httpx.AsyncClient(
            timeout=15, follow_redirects=False, trust_env=False
        ) as own_client:
            response = await own_client.get(url, headers=headers)
    response.raise_for_status()
    body = response.json()
    items = body.get("data") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise LlmError(messages.THE_PROVIDER_RETURNED_AN_INVALID_MODEL_LIST)
    models = {
        item["id"].strip()
        for item in items
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].strip()
    }
    return sorted(models)
