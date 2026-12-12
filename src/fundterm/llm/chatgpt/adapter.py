import json
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from fundterm import text as messages
from fundterm.llm.base import LlmError, validate
from fundterm.llm.chatgpt.oauth import ChatGptOAuth, OAuthError
from fundterm.llm.openai_compat import strict_schema

API_BASE = "https://api.openai.com/v1"
RESPONSES_PATH = "/responses"
MODELS_PATH = "/models"
LIMIT_ERROR_CODE = "subscription_sharing_usage_limit_exceeded"

StructuredMode = Literal["json_schema", "function_tool"]


def _is_limit_error(payload: Any, raw: str = "") -> bool:
    if LIMIT_ERROR_CODE in raw:
        return True
    if not isinstance(payload, dict):
        return False
    error = payload.get("error")
    if isinstance(error, dict):
        code = error.get("code")
        err_type = error.get("type")
        if code == LIMIT_ERROR_CODE or err_type == LIMIT_ERROR_CODE:
            return True
    response = payload.get("response")
    if isinstance(response, dict):
        return _is_limit_error(response, "")
    return False


def _error_message(payload: Any, raw: str = "") -> str:
    if _is_limit_error(payload, raw):
        return messages.CHATGPT_USAGE_LIMIT_REACHED
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            msg = error.get("message")
            if isinstance(msg, str) and msg.strip():
                return msg.strip()
        response = payload.get("response")
        if isinstance(response, dict):
            nested = _error_message(response, "")
            if nested:
                return nested
    return raw.strip()[:240] or "unknown error"


def _is_text_format_rejected(status_code: int, payload: Any, raw: str) -> bool:
    if status_code != 400:
        return False
    haystack = f"{json.dumps(payload) if isinstance(payload, dict) else ''} {raw}".lower()
    return "text.format" in haystack or "json_schema" in haystack


def _build_responses_payload(
    *,
    model: str,
    instructions: str,
    text: str,
    schema: type[BaseModel],
    mode: StructuredMode,
) -> dict[str, Any]:
    json_schema = strict_schema(schema)
    schema_name = schema.__name__.lower()
    payload: dict[str, Any] = {
        "model": model,
        "instructions": instructions,
        "input": [{"role": "user", "content": text}],
        "store": False,
        "stream": True,
    }
    if mode == "json_schema":
        payload["text"] = {
            "format": {
                "type": "json_schema",
                "name": schema_name,
                "schema": json_schema,
                "strict": True,
            }
        }
    else:
        tool_name = f"emit_{schema_name}"
        payload["tools"] = [
            {
                "type": "function",
                "name": tool_name,
                "description": f"Return the structured {schema.__name__} response.",
                "parameters": json_schema,
                "strict": True,
            }
        ]
        payload["tool_choice"] = {"type": "function", "name": tool_name}
    return payload


def _extract_from_completed_response(response_obj: dict[str, Any], mode: StructuredMode) -> str:
    output = response_obj.get("output")
    if not isinstance(output, list):
        return ""
    for item in output:
        if not isinstance(item, dict):
            continue
        if mode == "function_tool" and item.get("type") == "function_call":
            args = item.get("arguments")
            if isinstance(args, str) and args.strip():
                return args
        if item.get("type") == "message":
            content = item.get("content")
            if isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get("type") in {"output_text", "text"}:
                        val = part.get("text")
                        if isinstance(val, str) and val.strip():
                            return val
    return ""


async def _read_sse_output(response: httpx.Response, mode: StructuredMode) -> str:
    text_deltas: list[str] = []
    text_done: str | None = None
    arg_deltas: list[str] = []
    arg_done: str | None = None
    completed_fallback: str | None = None

    async for line in response.aiter_lines():
        if not line or not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        try:
            event = json.loads(data)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        event_type = event.get("type")
        if event_type in {"error", "response.failed"}:
            raise LlmError(_error_message(event, data))
        if event_type == "response.output_text.delta":
            delta = event.get("delta")
            if isinstance(delta, str):
                text_deltas.append(delta)
        elif event_type == "response.output_text.done":
            done_text = event.get("text")
            if isinstance(done_text, str):
                text_done = done_text
        elif event_type == "response.function_call_arguments.delta":
            delta = event.get("delta")
            if isinstance(delta, str):
                arg_deltas.append(delta)
        elif event_type == "response.function_call_arguments.done":
            done_args = event.get("arguments")
            if isinstance(done_args, str):
                arg_done = done_args
        elif event_type == "response.completed":
            resp_obj = event.get("response")
            if isinstance(resp_obj, dict):
                completed_fallback = _extract_from_completed_response(resp_obj, mode)

    if mode == "function_tool":
        if arg_done is not None:
            return arg_done
        if arg_deltas:
            return "".join(arg_deltas)
        if completed_fallback:
            return completed_fallback
    if text_done is not None:
        return text_done
    if text_deltas:
        return "".join(text_deltas)
    if completed_fallback:
        return completed_fallback
    return ""


class ChatGptAdapter:
    """Calls OpenAI /v1/responses directly using a Sign in with ChatGPT OAuth token."""

    def __init__(
        self,
        oauth: ChatGptOAuth,
        model: str,
        *,
        api_base: str = API_BASE,
        mode: StructuredMode = "json_schema",
        name: str = "ChatGPT",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.oauth = oauth
        self.model = model
        self.api_base = api_base.rstrip("/")
        self.mode: StructuredMode = mode
        self.name = name
        self._client = client

    async def complete[Schema: BaseModel](
        self, *, instructions: str, text: str, schema: type[Schema], context: str = ""
    ) -> Schema:
        raw_content = await self._call_with_fallback(
            instructions=instructions, text=text, schema=schema
        )
        if not raw_content.strip():
            raise LlmError(messages.MODEL_EMPTY_RESPONSE.format(self.name))
        try:
            payload = json.loads(raw_content)
        except ValueError as error:
            raise LlmError(messages.MODEL_INVALID_JSON.format(self.name)) from error
        return validate(schema, payload, self.name)

    async def _call_with_fallback(
        self, *, instructions: str, text: str, schema: type[BaseModel]
    ) -> str:
        try:
            return await self._request_once(
                instructions=instructions, text=text, schema=schema, mode=self.mode
            )
        except _TextFormatUnsupported:
            self.mode = "function_tool"
            return await self._request_once(
                instructions=instructions, text=text, schema=schema, mode=self.mode
            )

    async def _request_once(
        self,
        *,
        instructions: str,
        text: str,
        schema: type[BaseModel],
        mode: StructuredMode,
        retried_auth: bool = False,
    ) -> str:
        try:
            token = await self.oauth.valid_access_token(client=self._client)
        except OAuthError as error:
            raise LlmError(str(error)) from error

        payload = _build_responses_payload(
            model=self.model,
            instructions=instructions,
            text=text,
            schema=schema,
            mode=mode,
        )
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        url = f"{self.api_base}{RESPONSES_PATH}"

        try:
            if self._client is not None:
                return await self._stream_request(
                    self._client, url, headers, payload, mode=mode, retried_auth=retried_auth
                )
            async with httpx.AsyncClient(
                timeout=120, follow_redirects=False, trust_env=False
            ) as own_client:
                return await self._stream_request(
                    own_client, url, headers, payload, mode=mode, retried_auth=retried_auth
                )
        except _NeedsAuthRefresh:
            try:
                await self.oauth.refresh(client=self._client)
            except OAuthError as error:
                raise LlmError(messages.CHATGPT_SESSION_EXPIRED) from error
            return await self._request_once(
                instructions=instructions,
                text=text,
                schema=schema,
                mode=mode,
                retried_auth=True,
            )
        except (_TextFormatUnsupported, LlmError):
            raise
        except httpx.HTTPError as error:
            raise LlmError(messages.MODEL_UNREACHABLE.format(self.name, error)) from error

    async def _stream_request(
        self,
        client: httpx.AsyncClient,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        *,
        mode: StructuredMode,
        retried_auth: bool,
    ) -> str:
        async with client.stream("POST", url, headers=headers, json=payload) as response:
            if response.status_code == 401:
                if not retried_auth:
                    raise _NeedsAuthRefresh()
                raise LlmError(messages.CHATGPT_SESSION_EXPIRED)
            if response.status_code >= 400:
                raw_bytes = await response.aread()
                raw_text = raw_bytes.decode("utf-8", errors="replace")
                try:
                    error_body = json.loads(raw_text)
                except ValueError:
                    error_body = None
                if mode == "json_schema" and _is_text_format_rejected(
                    response.status_code, error_body, raw_text
                ):
                    raise _TextFormatUnsupported()
                if _is_limit_error(error_body, raw_text):
                    raise LlmError(messages.CHATGPT_USAGE_LIMIT_REACHED)
                detail = _error_message(error_body, raw_text)
                raise LlmError(
                    messages.MODEL_UNREACHABLE.format(
                        self.name, f"HTTP {response.status_code}: {detail}"
                    )
                )
            return await _read_sse_output(response, mode)


class _TextFormatUnsupported(Exception):
    pass


class _NeedsAuthRefresh(Exception):
    pass


async def list_models(
    oauth: ChatGptOAuth,
    *,
    api_base: str = API_BASE,
    client: httpx.AsyncClient | None = None,
) -> list[str]:
    token = await oauth.valid_access_token(client=client)
    url = f"{api_base.rstrip('/')}{MODELS_PATH}"
    headers = {"Authorization": f"Bearer {token}"}
    if client is not None:
        response = await client.get(url, headers=headers)
    else:
        async with httpx.AsyncClient(
            timeout=15, follow_redirects=False, trust_env=False
        ) as own_client:
            response = await own_client.get(url, headers=headers)
    if response.status_code == 401:
        refreshed = await oauth.refresh(client=client)
        headers = {"Authorization": f"Bearer {refreshed.access_token}"}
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
