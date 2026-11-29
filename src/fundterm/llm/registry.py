import os
from dataclasses import dataclass
from importlib.util import find_spec

from fundterm.config import LlmSettings
from fundterm.llm.base import LlmProvider
from fundterm.llm.openai_compat import OpenAICompatible


@dataclass(frozen=True)
class Choice:
    key: str
    label: str
    requires_dev: bool = False


DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"

CHOICES = (
    Choice("openai", "OpenAI-kompatibler Endpunkt"),
    Choice("claude", "Claude Code (nur Entwicklung)", requires_dev=True),
)


def is_ollama(base_url: str) -> bool:
    """True for a local Ollama endpoint, which needs its native API."""
    host = base_url.split("//", 1)[-1].split("/", 1)[0]
    return host.split(":")[0] in {"127.0.0.1", "localhost"} and ":11434" in host


def ollama_root(base_url: str) -> str:
    return base_url.split("/v1", 1)[0].rstrip("/")


def claude_unavailable_reason() -> str | None:
    if os.environ.get("FUNDTERM_DEV") != "1":
        return "Claude Code gespeichert, Server läuft ohne FUNDTERM_DEV=1."
    if find_spec("fundterm.llm.dev_claude") is None:
        return "Claude Code ist nur im Entwicklungscheckout verfügbar."
    return None


def available_choices() -> list[Choice]:
    return [
        choice
        for choice in CHOICES
        if not choice.requires_dev or claude_unavailable_reason() is None
    ]


def unavailable_reason(settings: LlmSettings) -> str | None:
    if settings.provider is None:
        return "Kein Anbieter eingerichtet."
    if settings.provider == "claude":
        return claude_unavailable_reason()
    if settings.provider == "openai" and not settings.model:
        return "Für den Anbieter ist noch kein Modell ausgewählt."
    return None


def build(settings: LlmSettings | None) -> LlmProvider | None:
    """Create the configured provider, or None when nothing is set up yet.

    A request with no configured model never silently falls back to a default:
    the KPI tab explains how to set a provider up instead.
    """
    if settings is None or unavailable_reason(settings) is not None:
        return None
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
