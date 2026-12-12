import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from fundterm import text
from fundterm.llm.base import LlmError, SchemaValidationError
from fundterm.llm.chatgpt.adapter import ChatGptAdapter, list_models
from fundterm.llm.chatgpt.oauth import ChatGptOAuth
from fundterm.llm.chatgpt.tokens import ChatGptTokens, TokenStore


class SampleReply(BaseModel):
    value: float | None
    quote: str | None


def _signed_in_oauth(tmp_path: Path, *, expired: bool = False) -> ChatGptOAuth:
    store = TokenStore(tmp_path)
    store.save(
        ChatGptTokens(
            client_id="oaiapp_test_1",
            host_id="host-1",
            access_token="access-valid" if not expired else "access-stale",
            refresh_token="refresh-1",
            expires_at=time.time() + (3600 if not expired else -60),
        )
    )
    return ChatGptOAuth(store)


def _sse(*events: tuple[str, dict[str, Any]]) -> str:
    chunks: list[str] = []
    for event_name, payload in events:
        chunks.append(f"event: {event_name}\ndata: {json.dumps(payload)}\n\n")
    return "".join(chunks)


@pytest.mark.anyio
async def test_responses_request_shape_and_sse_json_schema_parsing(tmp_path: Path) -> None:
    oauth = _signed_in_oauth(tmp_path)
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == "https://api.openai.com/v1/responses"
        assert request.headers["authorization"] == "Bearer access-valid"
        captured.update(json.loads(request.content.decode("utf-8")))
        stream = _sse(
            (
                "response.output_text.delta",
                {"type": "response.output_text.delta", "delta": '{"value": '},
            ),
            (
                "response.output_text.delta",
                {"type": "response.output_text.delta", "delta": '42.5, "quote": "42.5M"}'},
            ),
            (
                "response.completed",
                {"type": "response.completed", "response": {"status": "completed"}},
            ),
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=stream)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = ChatGptAdapter(oauth, "gpt-5-mini", client=client)
        result = await adapter.complete(
            instructions="Extract the metric.",
            text="Subscribers reached 42.5M.",
            schema=SampleReply,
        )

    assert result == SampleReply(value=42.5, quote="42.5M")
    assert captured["model"] == "gpt-5-mini"
    assert captured["store"] is False
    assert captured["stream"] is True
    assert captured["instructions"] == "Extract the metric."
    assert "temperature" not in captured
    assert captured["input"] == [{"role": "user", "content": "Subscribers reached 42.5M."}]
    assert all(item.get("role") != "system" for item in captured["input"])
    assert captured["text"]["format"]["type"] == "json_schema"
    assert captured["text"]["format"]["strict"] is True


@pytest.mark.anyio
async def test_falls_back_to_function_tool_when_text_format_rejected(tmp_path: Path) -> None:
    oauth = _signed_in_oauth(tmp_path)
    seen_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_bodies.append(body)
        if "text" in body:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": "unsupported_parameter",
                        "message": "text.format is not supported",
                    }
                },
            )
        stream = _sse(
            (
                "response.function_call_arguments.delta",
                {"type": "response.function_call_arguments.delta", "delta": '{"value": 7, '},
            ),
            (
                "response.function_call_arguments.delta",
                {"type": "response.function_call_arguments.delta", "delta": '"quote": "7 users"}'},
            ),
            (
                "response.completed",
                {"type": "response.completed", "response": {"status": "completed"}},
            ),
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=stream)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = ChatGptAdapter(oauth, "gpt-5-mini", client=client)
        first = await adapter.complete(instructions="Extract.", text="7 users", schema=SampleReply)
        second = await adapter.complete(instructions="Extract.", text="7 users", schema=SampleReply)

    assert first == SampleReply(value=7.0, quote="7 users")
    assert second == SampleReply(value=7.0, quote="7 users")
    assert len(seen_bodies) == 3
    assert "text" in seen_bodies[0]
    assert "tools" in seen_bodies[1]
    assert seen_bodies[1]["tool_choice"]["type"] == "function"
    assert "text" not in seen_bodies[2]
    assert "tools" in seen_bodies[2]


@pytest.mark.anyio
async def test_usage_limit_error_in_http_and_sse_maps_to_clear_message(tmp_path: Path) -> None:
    oauth = _signed_in_oauth(tmp_path)

    def http_429(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={
                "error": {
                    "code": "subscription_sharing_usage_limit_exceeded",
                    "message": "Usage limit reached",
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(http_429)) as client:
        adapter = ChatGptAdapter(oauth, "gpt-5-mini", client=client)
        with pytest.raises(LlmError, match=text.CHATGPT_USAGE_LIMIT_REACHED):
            await adapter.complete(instructions="Extract.", text="Hi", schema=SampleReply)

    def sse_error(_request: httpx.Request) -> httpx.Response:
        stream = _sse(
            (
                "response.failed",
                {
                    "type": "response.failed",
                    "response": {
                        "error": {
                            "code": "subscription_sharing_usage_limit_exceeded",
                            "message": "Usage limit reached",
                        }
                    },
                },
            )
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=stream)

    async with httpx.AsyncClient(transport=httpx.MockTransport(sse_error)) as client:
        adapter = ChatGptAdapter(oauth, "gpt-5-mini", client=client)
        with pytest.raises(LlmError, match=text.CHATGPT_USAGE_LIMIT_REACHED):
            await adapter.complete(instructions="Extract.", text="Hi", schema=SampleReply)


@pytest.mark.anyio
async def test_401_triggers_refresh_and_retries_once(tmp_path: Path) -> None:
    oauth = _signed_in_oauth(tmp_path)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url}")
        if str(request.url) == oauth.token_url:
            return httpx.Response(
                200,
                json={
                    "access_token": "access-refreshed",
                    "refresh_token": "refresh-2",
                    "expires_in": 3600,
                },
            )
        if request.headers["authorization"] == "Bearer access-valid":
            return httpx.Response(401, json={"error": {"message": "expired"}})
        assert request.headers["authorization"] == "Bearer access-refreshed"
        stream = _sse(
            (
                "response.output_text.done",
                {"type": "response.output_text.done", "text": '{"value": 1, "quote": "1"}'},
            ),
            (
                "response.completed",
                {"type": "response.completed", "response": {"status": "completed"}},
            ),
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=stream)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = ChatGptAdapter(oauth, "gpt-5-mini", client=client)
        result = await adapter.complete(instructions="Extract.", text="1", schema=SampleReply)

    assert result == SampleReply(value=1.0, quote="1")
    assert len(calls) == 3


@pytest.mark.anyio
async def test_schema_mismatch_raises_schema_validation_error(tmp_path: Path) -> None:
    oauth = _signed_in_oauth(tmp_path)

    def handler(_request: httpx.Request) -> httpx.Response:
        stream = _sse(
            (
                "response.output_text.done",
                {"type": "response.output_text.done", "text": '{"value": "bad"}'},
            ),
            (
                "response.completed",
                {"type": "response.completed", "response": {"status": "completed"}},
            ),
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=stream)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = ChatGptAdapter(oauth, "gpt-5-mini", client=client)
        with pytest.raises(SchemaValidationError):
            await adapter.complete(instructions="Extract.", text="bad", schema=SampleReply)


@pytest.mark.anyio
async def test_list_models_fetches_account_models(tmp_path: Path) -> None:
    oauth = _signed_in_oauth(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert str(request.url) == "https://api.openai.com/v1/models"
        assert request.headers["authorization"] == "Bearer access-valid"
        return httpx.Response(200, json={"data": [{"id": "gpt-5-mini"}, {"id": "gpt-5"}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        models = await list_models(oauth, client=client)

    assert models == ["gpt-5", "gpt-5-mini"]
