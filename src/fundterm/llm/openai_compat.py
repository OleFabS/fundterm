import json
from typing import Any

from pydantic import BaseModel

from fundterm import text as messages
from fundterm.llm.base import LlmError, validate


def strict_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """Build a flat JSON schema for OpenAI-compatible endpoints.

    Nested `$ref` and union types are silently dropped by some local servers, so
    the extraction schemas are deliberately flat. Required keys stay required;
    an optional value is expressed as `null` in the type list.
    """
    model = schema.model_json_schema()
    if "$defs" in model or "$ref" in str(model):
        raise ValueError("Schema must be flat: no $ref or $defs")
    model["additionalProperties"] = False
    for field in model.get("properties", {}).values():
        field.pop("title", None)
    return model


def _local(base_url: str) -> bool:
    host = base_url.split("//", 1)[-1].split("/", 1)[0]
    return host.split(":")[0] in {"127.0.0.1", "localhost"}


def request_extras(base_url: str) -> dict[str, Any]:
    """Options only a local server takes.

    `think: false` stops Ollama and llama-server from spending the token budget
    on reasoning, which otherwise leaves the content field empty. Remote
    providers reject unknown keys, so the option stays local.
    """
    return {"think": False} if _local(base_url) else {}


class OpenAICompatible:
    """Calls any OpenAI-compatible endpoint through the official SDK.

    Ollama, llama-server, OpenRouter and the OpenAI API all expose the same
    chat-completions shape, so one adapter covers them by `base_url`.
    """

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        name: str = "OpenAI-kompatibel",
    ) -> None:
        self.base_url, self.model, self.name = base_url, model, name
        self._api_key = api_key
        self._cached: Any = None

    def _client(self) -> Any:
        """One client per provider.

        Importing the OpenAI SDK is expensive, and a client keeps its connection
        pool; building a new one per call would repeat that cost for every KPI.
        """
        if self._cached is None:
            from openai import AsyncOpenAI

            self._cached = AsyncOpenAI(
                base_url=self.base_url, api_key=self._api_key or "not-needed", max_retries=1
            )
        return self._cached

    async def aclose(self) -> None:
        if self._cached is not None:
            await self._cached.close()
            self._cached = None

    async def complete[Schema: BaseModel](
        self, *, instructions: str, text: str, schema: type[Schema], context: str = ""
    ) -> Schema:
        client = self._client()
        try:
            response = await client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": text},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": schema.__name__.lower(),
                        "schema": strict_schema(schema),
                    },
                },
                # Structured extraction does not benefit from reasoning output, and
                # some servers reject it alongside a JSON schema.
                temperature=0,
                # Ollama and llama-server accept `think`; on a model that reasons,
                # leaving it on spends the token budget on thinking and can return
                # an empty content field.
                extra_body=request_extras(self.base_url),
            )
        except Exception as error:
            raise LlmError(messages.MODEL_UNREACHABLE.format(self.name, error)) from error
        choice = response.choices[0] if response.choices else None
        content = choice.message.content if choice else None
        if not content:
            raise LlmError(messages.MODEL_EMPTY_RESPONSE.format(self.name))
        try:
            payload = json.loads(content)
        except ValueError as error:
            raise LlmError(messages.MODEL_INVALID_JSON.format(self.name)) from error
        return validate(schema, payload, self.name)
