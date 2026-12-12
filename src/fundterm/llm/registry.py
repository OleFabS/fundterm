import os
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

from fundterm import text
from fundterm.config import LlmSettings
from fundterm.llm.base import LlmProvider
from fundterm.llm.chatgpt.tokens import TokenStore
from fundterm.llm.openai_compat import OpenAICompatible

if TYPE_CHECKING:
    from fundterm.llm.chatgpt.oauth import ChatGptOAuth


@dataclass(frozen=True)
class Choice:
    key: str
    label: str
    requires_dev: bool = False


DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"

CHOICES = (
    Choice("chatgpt", "ChatGPT Subscription"),
    Choice("openai", "OpenAI-compatible endpoint"),
    Choice("claude", "Claude Code (dev only)", requires_dev=True),
)


def is_ollama(base_url: str) -> bool:
    """True for a local Ollama endpoint, which needs its native API."""
    host = base_url.split("//", 1)[-1].split("/", 1)[0]
    return host.split(":")[0] in {"127.0.0.1", "localhost"} and ":11434" in host


def ollama_root(base_url: str) -> str:
    return base_url.split("/v1", 1)[0].rstrip("/")


def claude_unavailable_reason() -> str | None:
    if os.environ.get("FUNDTERM_DEV") != "1":
        return text.CLAUDE_DEV_DISABLED
    if find_spec("fundterm.llm.dev_claude") is None:
        return text.CLAUDE_CODE_IS_AVAILABLE_ONLY_IN_THE_DEVELOPMENT_CHECKOUT
    return None


def available_choices() -> list[Choice]:
    return [
        choice
        for choice in CHOICES
        if not choice.requires_dev or claude_unavailable_reason() is None
    ]


def unavailable_reason(settings: LlmSettings, *, directory: Path | None = None) -> str | None:
    if settings.provider is None:
        return text.NO_PROVIDER_CONFIGURED
    if settings.provider == "claude":
        return claude_unavailable_reason()
    if settings.provider == "chatgpt":
        if directory is not None and not TokenStore(directory).read().is_signed_in():
            return text.SIGN_IN_WITH_CHATGPT_FIRST
        if not settings.model:
            return text.SELECT_A_MODEL_FOR_THE_PROVIDER
        return None
    if settings.provider == "openai" and not settings.model:
        return text.SELECT_A_MODEL_FOR_THE_PROVIDER
    return None


def build(
    settings: LlmSettings | None,
    *,
    directory: Path | None = None,
    oauth: "ChatGptOAuth | None" = None,
) -> LlmProvider | None:
    """Create the configured provider, or None when nothing is set up yet.

    A request with no configured model never silently falls back to a default:
    the KPI tab explains how to set a provider up instead.
    """
    if settings is None or unavailable_reason(settings, directory=directory) is not None:
        return None
    if settings.provider == "chatgpt":
        if not settings.model:
            return None
        from fundterm.llm.chatgpt.adapter import ChatGptAdapter
        from fundterm.llm.chatgpt.oauth import ChatGptOAuth

        if oauth is None:
            if directory is None:
                from platformdirs import user_data_path

                directory = user_data_path("fundterm", appauthor=False)
            oauth = ChatGptOAuth(TokenStore(directory))
        return ChatGptAdapter(oauth, settings.model)
    if settings.provider == "openai":
        if not settings.model:
            return None
        base_url = settings.base_url or DEFAULT_BASE_URL
        if is_ollama(base_url):
            from fundterm.llm.ollama import Ollama

            return Ollama(ollama_root(base_url), settings.model)
        return OpenAICompatible(base_url, settings.model, api_key=settings.api_key)
    if settings.provider == "claude":
        from fundterm.llm.dev_claude import adapter

        return adapter.DevClaude()
    return None
