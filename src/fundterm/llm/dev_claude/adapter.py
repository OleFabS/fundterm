import json
import os
import shutil
from typing import Any

from pydantic import BaseModel

from fundterm.llm.base import LlmError, validate


def enabled() -> bool:
    """The Claude CLI adapter is a development tool only."""
    return os.environ.get("FUNDTERM_DEV") == "1"


class DevClaude:
    """Runs `claude -p` as a subprocess for local development.

    Never registered outside `FUNDTERM_DEV=1` and excluded from the wheel, since
    Anthropic's terms forbid distributing a CLI subscription integration.
    """

    name = "Claude Code (Entwicklung)"

    def __init__(self, command: str = "claude", timeout: float = 300) -> None:
        self.command, self.timeout = command, timeout

    def available(self) -> bool:
        return shutil.which(self.command) is not None

    async def complete[Schema: BaseModel](
        self, *, instructions: str, text: str, schema: type[Schema], context: str = ""
    ) -> Schema:
        import asyncio

        if not enabled():
            raise LlmError("Der Claude-Adapter ist nur mit FUNDTERM_DEV=1 verfügbar.")
        if not self.available():
            raise LlmError(
                "Der Befehl `claude` wurde nicht gefunden. Installiere die Claude CLI oder "
                "wähle einen anderen Anbieter."
            )
        schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        prompt = (
            f"{instructions}\n\nAntworte ausschließlich mit JSON nach diesem Schema:\n"
            f"{schema_json}\n\n{text}"
        )
        try:
            process = await asyncio.create_subprocess_exec(
                self.command,
                "-p",
                prompt,
                "--output-format",
                "json",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(process.communicate(), self.timeout)
        except TimeoutError as error:
            process.kill()
            raise LlmError("Claude hat nicht rechtzeitig geantwortet.") from error
        except OSError as error:
            raise LlmError("Claude konnte nicht gestartet werden.") from error
        if process.returncode != 0:
            detail = stderr.decode("utf-8", "replace").strip().splitlines()
            tail = detail[-1] if detail else f"Exit-Code {process.returncode}"
            raise LlmError(f"Claude-Aufruf fehlgeschlagen: {_friendly(tail)}")
        return validate(schema, _extract(stdout.decode("utf-8", "replace")), self.name)


def _friendly(message: str) -> str:
    """Turn the CLI's own wording into something a user can act on."""
    lowered = message.casefold()
    if "not logged in" in lowered or "please run /login" in lowered:
        return (
            "Die Claude CLI ist nicht angemeldet. Führe `claude` im Terminal aus und melde dich an."
        )
    if "unrecognized_model" in lowered:
        return (
            "Die Claude CLI kennt das eingestellte Modell nicht. Setze in der Umgebung "
            "ANTHROPIC_DEFAULT_SONNET_MODEL auf ein gültiges Modell."
        )
    if "rate limited" in lowered or "rate_limit" in lowered:
        return "Das Abo-Limit ist erreicht. Bitte später erneut versuchen."
    return message


def _extract(stdout: str) -> Any:
    """Read the assistant text out of `claude -p --output-format json` output."""
    try:
        envelope = json.loads(stdout)
    except ValueError as error:
        raise LlmError("Claude lieferte keine gültige JSON-Antwort.") from error
    if isinstance(envelope, dict) and envelope.get("is_error"):
        detail = envelope.get("result")
        raise LlmError(
            "Claude meldet einen Fehler: "
            + _friendly(detail if isinstance(detail, str) else "unbekannt")
        )
    result = envelope.get("result") if isinstance(envelope, dict) else None
    if not isinstance(result, str):
        raise LlmError("Claude-Antwort enthielt keinen Text.")
    return _json_block(result)


def _json_block(text: str) -> Any:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.split("\n", 1)[1] if "\n" in stripped else ""
        stripped = stripped.rsplit("```", 1)[0]
    try:
        return json.loads(stripped)
    except ValueError:
        start, end = stripped.find("{"), stripped.rfind("}")
        if start == -1 or end <= start:
            raise LlmError("Claude lieferte kein gültiges JSON.") from None
        try:
            return json.loads(stripped[start : end + 1])
        except ValueError as error:
            raise LlmError("Claude lieferte kein gültiges JSON.") from error
