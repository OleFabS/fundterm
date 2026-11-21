from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from fundterm.config import LlmSettings
from fundterm.llm.registry import available_choices

router = APIRouter(prefix="/api/llm")


class LlmUpdate(BaseModel):
    provider: Literal["openai", "claude"] | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None


@router.get("")
async def llm_settings(request: Request) -> dict:
    settings = request.app.state.config.read_llm()
    return {
        **settings.public(),
        "choices": [{"key": c.key, "label": c.label} for c in available_choices()],
    }


@router.post("")
async def save_llm_settings(update: LlmUpdate, request: Request) -> dict:
    current = request.app.state.config.read_llm()
    settings = LlmSettings(
        provider=update.provider,
        base_url=update.base_url or None,
        model=(update.model or "").strip() or None,
        # An empty key field means "keep the stored key"; a key is never echoed back.
        api_key=(update.api_key or "").strip() or current.api_key,
    )
    try:
        request.app.state.config.save_llm(settings)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return settings.public()
