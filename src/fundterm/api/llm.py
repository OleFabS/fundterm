import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from fundterm import text
from fundterm.config import LlmSettings
from fundterm.llm.anthropic import list_models as list_anthropic_models
from fundterm.llm.base import LlmError
from fundterm.llm.chatgpt.adapter import list_models as list_chatgpt_models
from fundterm.llm.chatgpt.oauth import CALLBACK_PATH, OAuthError
from fundterm.llm.chatgpt.tokens import TokenStore
from fundterm.llm.openrouter import (
    OPENROUTER_BASE_URL,
    OPENROUTER_CALLBACK_PATH,
    OpenRouterError,
    OpenRouterStore,
)
from fundterm.llm.registry import (
    DEFAULT_BASE_URL,
    GEMINI_BASE_URL,
    available_choices,
    build,
    is_ollama,
    ollama_root,
    openrouter_api_key,
    unavailable_reason,
)

router = APIRouter(prefix="/api/llm")
auth_router = APIRouter()


class LlmUpdate(BaseModel):
    provider: Literal["chatgpt", "openrouter", "gemini", "anthropic", "openai", "claude"] | None = (
        None
    )
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None


class ConnectionReply(BaseModel):
    ok: bool


def public_settings(settings: LlmSettings, directory: Path) -> dict:
    reason = unavailable_reason(settings, directory=directory)
    return {
        **settings.public(),
        "chatgpt_signed_in": TokenStore(directory).read().is_signed_in(),
        "openrouter_connected": OpenRouterStore(directory).read().is_connected(),
        "available": reason is None,
        "reason": reason,
        "choices": [{"key": c.key, "label": c.label} for c in available_choices()],
        "claude_model": os.environ.get("FUNDTERM_CLAUDE_MODEL", "haiku"),
        "claude_effort": os.environ.get("FUNDTERM_CLAUDE_EFFORT", "low"),
    }


def validated_url(base_url: str) -> str:
    try:
        parsed = urlsplit(base_url)
        port = parsed.port
        if (
            parsed.scheme in {"http", "https"}
            and parsed.hostname
            and (port is None or port > 0)
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
        ):
            return base_url
    except ValueError:
        pass
    raise HTTPException(422, text.INVALID_BASE_URL)


def draft_settings(update: LlmUpdate, current: LlmSettings) -> LlmSettings:
    model = (update.model or "").strip() or None
    if model and update.provider is None:
        raise HTTPException(422, text.SELECT_A_MODEL_PROVIDER_FIRST)
    base_url = (update.base_url or "").strip() or None
    if base_url:
        validated_url(base_url)
    api_key = (update.api_key or "").strip() or None
    same_endpoint = update.provider != "openai" or (base_url or DEFAULT_BASE_URL) == (
        current.base_url or DEFAULT_BASE_URL
    )
    if not api_key and update.provider == current.provider and same_endpoint:
        api_key = current.api_key
    return LlmSettings(provider=update.provider, base_url=base_url, model=model, api_key=api_key)


@router.get("")
async def llm_settings(request: Request) -> dict:
    return public_settings(request.app.state.config.read_llm(), request.app.state.directory)


@router.post("")
async def save_llm_settings(update: LlmUpdate, request: Request) -> dict:
    config = request.app.state.config
    settings = draft_settings(update, config.read_llm())
    config.save_llm(settings)
    return public_settings(settings, request.app.state.directory)


def _chatgpt_redirect_uri(request: Request) -> str:
    configured_port = os.environ.get("FUNDTERM_CHATGPT_CALLBACK_PORT", "").strip()
    if configured_port.isdigit():
        return f"http://127.0.0.1:{configured_port}{CALLBACK_PATH}"
    port = request.url.port
    port_suffix = f":{port}" if port else ""
    return f"http://127.0.0.1{port_suffix}{CALLBACK_PATH}"


@router.post("/chatgpt/start")
async def start_chatgpt_login(request: Request) -> dict:
    auth_url, _pending = request.app.state.chatgpt_oauth.start(_chatgpt_redirect_uri(request))
    return {"auth_url": auth_url}


@router.post("/chatgpt/logout")
async def logout_chatgpt(request: Request) -> dict:
    request.app.state.chatgpt_oauth.store.clear_tokens()
    return public_settings(request.app.state.config.read_llm(), request.app.state.directory)


@auth_router.get(CALLBACK_PATH)
async def chatgpt_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    client_id: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    if error or not code or not state:
        return RedirectResponse(url="/settings?chatgpt=error", status_code=302)
    try:
        await request.app.state.chatgpt_oauth.complete_callback(
            code=code, state=state, returned_client_id=client_id
        )
    except OAuthError:
        return RedirectResponse(url="/settings?chatgpt=error", status_code=302)
    return RedirectResponse(url="/settings?chatgpt=connected", status_code=302)


def _local_callback_url(request: Request, path: str) -> str:
    port = request.url.port
    port_suffix = f":{port}" if port else ""
    return f"http://127.0.0.1{port_suffix}{path}"


@router.post("/openrouter/start")
async def start_openrouter_login(request: Request) -> dict:
    callback = _local_callback_url(request, OPENROUTER_CALLBACK_PATH)
    auth_url, _pending = request.app.state.openrouter_oauth.start(callback)
    return {"auth_url": auth_url}


@router.post("/openrouter/logout")
async def logout_openrouter(request: Request) -> dict:
    request.app.state.openrouter_oauth.store.clear()
    return public_settings(request.app.state.config.read_llm(), request.app.state.directory)


@auth_router.get(OPENROUTER_CALLBACK_PATH)
async def openrouter_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    if error or not code or not state:
        return RedirectResponse(url="/settings?openrouter=error", status_code=302)
    try:
        await request.app.state.openrouter_oauth.complete_callback(code=code, state=state)
    except OpenRouterError:
        return RedirectResponse(url="/settings?openrouter=error", status_code=302)
    return RedirectResponse(url="/settings?openrouter=connected", status_code=302)


async def endpoint_json(
    method: str, url: str, api_key: str | None, payload: dict | None = None
) -> dict:
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as client:
            response = await client.request(method, url, headers=headers, json=payload)
            response.raise_for_status()
            body = response.json()
    except httpx.HTTPStatusError as error:
        raise HTTPException(
            502, text.PROVIDER_HTTP_STATUS.format(error.response.status_code)
        ) from error
    except httpx.TimeoutException as error:
        raise HTTPException(504, text.THE_PROVIDER_TIMED_OUT) from error
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
        raise HTTPException(
            502, text.THE_PROVIDER_IS_UNREACHABLE_OR_RETURNED_INVALID_JSON
        ) from error
    if not isinstance(body, dict):
        raise HTTPException(502, text.THE_PROVIDER_RETURNED_AN_UNEXPECTED_RESPONSE_FORMAT)
    return body


@router.get("/models")
async def llm_models(
    request: Request, base_url: str | None = None, provider: str | None = None
) -> dict:
    current = request.app.state.config.read_llm()
    active_provider = provider or (current.provider if base_url is None else "openai")
    if active_provider == "chatgpt":
        try:
            models_list = await list_chatgpt_models(request.app.state.chatgpt_oauth)
        except OAuthError as error:
            raise HTTPException(422, str(error)) from error
        except httpx.HTTPStatusError as error:
            raise HTTPException(
                502, text.PROVIDER_HTTP_STATUS.format(error.response.status_code)
            ) from error
        except httpx.TimeoutException as error:
            raise HTTPException(504, text.THE_PROVIDER_TIMED_OUT) from error
        except (httpx.HTTPError, LlmError, ValueError) as error:
            raise HTTPException(502, str(error)) from error
        return {"models": models_list}
    if active_provider == "openrouter":
        key = openrouter_api_key(current, request.app.state.directory)
        body = await endpoint_json("GET", f"{OPENROUTER_BASE_URL}/models", key)
        items = body.get("data")
        if not isinstance(items, list):
            raise HTTPException(502, text.THE_PROVIDER_RETURNED_AN_INVALID_MODEL_LIST)
        models = {
            item["id"].strip()
            for item in items
            if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].strip()
        }
        return {"models": sorted(models)}
    if active_provider == "gemini":
        key = current.api_key if current.provider == "gemini" else None
        if not key:
            raise HTTPException(422, text.ENTER_AN_API_KEY_FOR_THE_PROVIDER)
        body = await endpoint_json("GET", f"{GEMINI_BASE_URL}/models", key)
        items = body.get("data")
        if not isinstance(items, list):
            raise HTTPException(502, text.THE_PROVIDER_RETURNED_AN_INVALID_MODEL_LIST)
        models = {
            item["id"].removeprefix("models/").strip()
            for item in items
            if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].strip()
        }
        return {"models": sorted(models)}
    if active_provider == "anthropic":
        key = current.api_key if current.provider == "anthropic" else None
        if not key:
            raise HTTPException(422, text.ENTER_AN_API_KEY_FOR_THE_PROVIDER)
        try:
            models_list = await list_anthropic_models(key)
        except httpx.HTTPStatusError as error:
            raise HTTPException(
                502, text.PROVIDER_HTTP_STATUS.format(error.response.status_code)
            ) from error
        except httpx.TimeoutException as error:
            raise HTTPException(504, text.THE_PROVIDER_TIMED_OUT) from error
        except (httpx.HTTPError, LlmError, ValueError) as error:
            raise HTTPException(502, str(error)) from error
        return {"models": models_list}
    stored_url = current.base_url or DEFAULT_BASE_URL
    url = validated_url(stored_url if base_url is None else base_url.strip() or DEFAULT_BASE_URL)
    ollama = is_ollama(url)
    # The stored key belongs to the exact configured base URL. Never follow redirects.
    key = current.api_key if current.provider == "openai" and url == stored_url else None
    endpoint = f"{ollama_root(url)}/api/tags" if ollama else f"{url.rstrip('/')}/models"
    body = await endpoint_json("GET", endpoint, None if ollama else key)
    items = body.get("models" if ollama else "data")
    if not isinstance(items, list):
        raise HTTPException(502, text.THE_PROVIDER_RETURNED_AN_INVALID_MODEL_LIST)
    field = "name" if ollama else "id"
    models = {
        item[field]
        for item in items
        if isinstance(item, dict) and isinstance(item.get(field), str) and item[field].strip()
    }
    return {"models": sorted(models)}


@router.post("/test")
async def test_llm_connection(update: LlmUpdate, request: Request) -> dict:
    settings = draft_settings(update, request.app.state.config.read_llm())
    reason = unavailable_reason(settings, directory=request.app.state.directory)
    if reason:
        raise HTTPException(422, reason)

    if settings.provider in {"claude", "chatgpt", "anthropic"}:
        provider = build(
            settings,
            directory=request.app.state.directory,
            oauth=request.app.state.chatgpt_oauth,
        )
        assert provider is not None
        try:
            await provider.complete(
                instructions='Respond with {"ok": true}.', text="Ping", schema=ConnectionReply
            )
        except LlmError as error:
            raise HTTPException(502, str(error)) from error
    else:
        if settings.provider == "openrouter":
            url = OPENROUTER_BASE_URL
            key = openrouter_api_key(settings, request.app.state.directory)
        elif settings.provider == "gemini":
            url = GEMINI_BASE_URL
            key = settings.api_key
        else:
            url = settings.base_url or DEFAULT_BASE_URL
            key = settings.api_key
        payload = {"model": settings.model, "messages": [{"role": "user", "content": "Say OK."}]}
        if is_ollama(url):
            body = await endpoint_json(
                "POST",
                f"{ollama_root(url)}/api/chat",
                None,
                {**payload, "stream": False, "think": False, "options": {"num_predict": 16}},
            )
            valid_reply = isinstance(body.get("message"), dict)
        else:
            body = await endpoint_json(
                "POST",
                f"{url.rstrip('/')}/chat/completions",
                key,
                {**payload, "max_completion_tokens": 16},
            )
            valid_reply = bool(body.get("choices"))
        if not valid_reply:
            raise HTTPException(502, text.THE_PROVIDER_RETURNED_NO_MODEL_RESPONSE)
    return {"ok": True}
