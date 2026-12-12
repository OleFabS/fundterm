import json
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from fundterm.llm.anthropic import ANTHROPIC_VERSION, AnthropicAdapter, list_models
from fundterm.llm.base import LlmError, SchemaValidationError


class SampleReply(BaseModel):
    value: float | None
    quote: str | None


@pytest.mark.anyio
async def test_anthropic_adapter_sends_forced_tool_call_and_parses_input() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == "https://api.anthropic.com/v1/messages"
        assert request.headers["x-api-key"] == "sk-ant-test"
        assert request.headers["anthropic-version"] == ANTHROPIC_VERSION
        captured.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "emit_samplereply",
                        "input": {"value": 12.5, "quote": "12.5 million"},
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = AnthropicAdapter("claude-haiku-4-5", api_key="sk-ant-test", client=client)
        result = await adapter.complete(
            instructions="Extract metric.", text="12.5 million users.", schema=SampleReply
        )

    assert result == SampleReply(value=12.5, quote="12.5 million")
    assert captured["model"] == "claude-haiku-4-5"
    assert captured["system"] == "Extract metric."
    assert captured["temperature"] == 0
    assert captured["tool_choice"] == {"type": "tool", "name": "emit_samplereply"}
    assert captured["tools"][0]["input_schema"]["additionalProperties"] is False


@pytest.mark.anyio
async def test_anthropic_adapter_rejects_schema_mismatch_and_http_errors() -> None:
    def bad_schema(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "content": [
                    {"type": "tool_use", "name": "emit_samplereply", "input": {"value": "bad"}}
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(bad_schema)) as client:
        adapter = AnthropicAdapter("claude-haiku-4-5", api_key="sk-ant-test", client=client)
        with pytest.raises(SchemaValidationError):
            await adapter.complete(instructions="Extract.", text="bad", schema=SampleReply)

    def http_error(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "invalid x-api-key"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(http_error)) as client:
        adapter = AnthropicAdapter("claude-haiku-4-5", api_key="sk-ant-test", client=client)
        with pytest.raises(LlmError, match="invalid x-api-key"):
            await adapter.complete(instructions="Extract.", text="hi", schema=SampleReply)


@pytest.mark.anyio
async def test_anthropic_list_models_returns_sorted_ids() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert str(request.url) == "https://api.anthropic.com/v1/models"
        assert request.headers["x-api-key"] == "sk-ant-test"
        assert request.headers["anthropic-version"] == ANTHROPIC_VERSION
        return httpx.Response(
            200, json={"data": [{"id": "claude-sonnet-4-5"}, {"id": "claude-haiku-4-5"}]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        models = await list_models("sk-ant-test", client=client)

    assert models == ["claude-haiku-4-5", "claude-sonnet-4-5"]
