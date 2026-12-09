import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from pydantic import BaseModel

from fundterm.config import LlmSettings
from fundterm.llm.base import LlmError, SchemaValidationError
from fundterm.llm.openai_compat import OpenAICompatible, strict_schema


class Answer(BaseModel):
    value: float
    quote: str


class FakeEndpoint:
    """A real HTTP endpoint that speaks the chat-completions shape.

    Using a socket rather than a mocked SDK keeps the request the adapter sends
    under test: URL, JSON-schema payload, and the response handling behind it.
    """

    def __init__(self, body: dict | str, status: int = 200) -> None:
        self.requests: list[dict] = []
        endpoint = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", 0))
                endpoint.requests.append(
                    {"path": self.path, "body": json.loads(self.rfile.read(length))}
                )
                payload = body if isinstance(body, str) else json.dumps(body)
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload.encode())))
                self.end_headers()
                self.wfile.write(payload.encode())

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> "FakeEndpoint":
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}/v1"


def completion(content: str) -> dict:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": "fake",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
    }


def run(provider: OpenAICompatible):
    return asyncio.run(
        provider.complete(instructions="Extrahiere.", text="Total Revenues 1,234", schema=Answer)
    )


def test_valid_response_becomes_the_model():
    with FakeEndpoint(
        completion('{"value": 1234000000.0, "quote": "Total Revenues 1,234"}')
    ) as endpoint:
        answer = run(OpenAICompatible(endpoint.base_url, "fake"))
    assert answer == Answer(value=1234000000.0, quote="Total Revenues 1,234")


def test_request_carries_flat_schema_and_no_reasoning():
    with FakeEndpoint(completion('{"value": 1.0, "quote": "x"}')) as endpoint:
        run(OpenAICompatible(endpoint.base_url, "fake", api_key="secret"))
    body = endpoint.requests[0]["body"]
    assert endpoint.requests[0]["path"].endswith("/chat/completions")
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == strict_schema(Answer)
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][1]["content"] == "Total Revenues 1,234"
    assert "secret" not in json.dumps(body)


def test_response_missing_a_field_is_a_validation_error_not_a_partial_value():
    with FakeEndpoint(completion('{"value": 1.0}')) as endpoint:
        with pytest.raises(SchemaValidationError):
            run(OpenAICompatible(endpoint.base_url, "fake"))


def test_invalid_json_is_rejected():
    with FakeEndpoint(completion("Der Total Revenues betrug 1.234 Euro.")) as endpoint:
        with pytest.raises(LlmError, match="invalid JSON"):
            run(OpenAICompatible(endpoint.base_url, "fake"))


def test_empty_response_is_rejected():
    with FakeEndpoint(completion("")) as endpoint:
        with pytest.raises(LlmError, match="empty response"):
            run(OpenAICompatible(endpoint.base_url, "fake"))


def test_unreachable_endpoint_is_a_readable_error():
    with pytest.raises(LlmError, match="unreachable"):
        run(OpenAICompatible("http://127.0.0.1:9/v1", "fake"))


def test_nested_schema_is_refused_before_a_request():
    class Nested(BaseModel):
        inner: Answer

    with pytest.raises(ValueError, match="flat"):
        strict_schema(Nested)


def test_local_endpoint_asks_the_server_to_skip_reasoning():
    from fundterm.llm.openai_compat import request_extras

    assert request_extras("http://127.0.0.1:11434/v1") == {"think": False}
    assert request_extras("https://openrouter.ai/api/v1") == {}


def test_ollama_endpoint_is_detected_from_the_base_url():
    from fundterm.llm.ollama import Ollama
    from fundterm.llm.registry import build, is_ollama

    assert is_ollama("http://127.0.0.1:11434/v1")
    assert not is_ollama("https://openrouter.ai/api/v1")
    provider = build(
        LlmSettings(provider="openai", base_url="http://127.0.0.1:11434/v1", model="qwen")
    )
    assert isinstance(provider, Ollama)
    assert provider.base_url == "http://127.0.0.1:11434"
