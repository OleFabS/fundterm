import os
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from fundterm.config import LlmSettings
from fundterm.llm.base import LlmError
from fundterm.llm.registry import (
    DEFAULT_BASE_URL,
    available_choices,
    build,
    is_ollama,
    ollama_root,
    unavailable_reason,
)

router = APIRouter(prefix="/api/llm")


class LlmUpdate(BaseModel):
    provider: Literal["openai", "claude"] | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None


class ConnectionReply(BaseModel):
    ok: bool


def public_settings(settings: LlmSettings) -> dict:
    reason = unavailable_reason(settings)
    return {
        **settings.public(),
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
    raise HTTPException(422, "Ungültige Basis-URL.")


def draft_settings(update: LlmUpdate, current: LlmSettings) -> LlmSettings:
    model = (update.model or "").strip() or None
    if model and update.provider is None:
        raise HTTPException(422, "Wähle zuerst einen Anbieter für das Modell.")
    base_url = (update.base_url or "").strip() or None
    if base_url:
        validated_url(base_url)
    api_key = (update.api_key or "").strip() or None
    if (
        not api_key
        and update.provider == current.provider
        and (base_url or DEFAULT_BASE_URL) == (current.base_url or DEFAULT_BASE_URL)
    ):
        api_key = current.api_key
    return LlmSettings(provider=update.provider, base_url=base_url, model=model, api_key=api_key)


@router.get("")
async def llm_settings(request: Request) -> dict:
    return public_settings(request.app.state.config.read_llm())


@router.post("")
async def save_llm_settings(update: LlmUpdate, request: Request) -> dict:
    config = request.app.state.config
    settings = draft_settings(update, config.read_llm())
    config.save_llm(settings)
    return public_settings(settings)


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
            502, f"Der Anbieter antwortet mit HTTP {error.response.status_code}."
        ) from error
    except httpx.TimeoutException as error:
        raise HTTPException(504, "Der Anbieter hat nicht rechtzeitig geantwortet.") from error
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
        raise HTTPException(
            502, "Der Anbieter ist nicht erreichbar oder liefert kein gültiges JSON."
        ) from error
    if not isinstance(body, dict):
        raise HTTPException(502, "Der Anbieter liefert ein unerwartetes Antwortformat.")
    return body


@router.get("/models")
async def llm_models(request: Request, base_url: str | None = None) -> dict:
    current = request.app.state.config.read_llm()
    stored_url = current.base_url or DEFAULT_BASE_URL
    url = validated_url(stored_url if base_url is None else base_url.strip() or DEFAULT_BASE_URL)
    ollama = is_ollama(url)
    # The stored key belongs to the exact configured base URL. Never follow redirects.
    key = current.api_key if current.provider == "openai" and url == stored_url else None
    endpoint = f"{ollama_root(url)}/api/tags" if ollama else f"{url.rstrip('/')}/models"
    body = await endpoint_json("GET", endpoint, None if ollama else key)
    items = body.get("models" if ollama else "data")
    if not isinstance(items, list):
        raise HTTPException(502, "Der Anbieter liefert keine gültige Modellliste.")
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
    reason = unavailable_reason(settings)
    if reason:
        raise HTTPException(422, reason)

    if settings.provider == "claude":
        provider = build(settings)
        assert provider is not None
        try:
            await provider.complete(
                instructions='Antworte mit {"ok": true}.', text="Ping", schema=ConnectionReply
            )
        except LlmError as error:
            raise HTTPException(502, str(error)) from error
    else:
        url = settings.base_url or DEFAULT_BASE_URL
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
                settings.api_key,
                {**payload, "max_completion_tokens": 16},
            )
            valid_reply = bool(body.get("choices"))
        if not valid_reply:
            raise HTTPException(502, "Der Anbieter hat keine Modellantwort geliefert.")
    return {"ok": True}
