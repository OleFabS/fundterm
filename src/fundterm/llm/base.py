from typing import Any, Protocol

from pydantic import BaseModel


class LlmError(RuntimeError):
    """A model call failed or returned a response that does not match the schema."""


class LlmProvider(Protocol):
    name: str

    async def complete[Schema: BaseModel](
        self, *, instructions: str, text: str, schema: type[Schema], context: str = ""
    ) -> Schema: ...


class SchemaValidationError(LlmError):
    def __init__(self, message: str, payload: Any = None) -> None:
        super().__init__(message)
        self.payload = payload


def validate[Schema: BaseModel](schema: type[Schema], payload: Any, provider: str) -> Schema:
    """Validate a model response without filling gaps.

    A response that misses or mistypes a required field is a failure, not a
    partial value. Callers must never store a partially parsed result.
    """
    try:
        return schema.model_validate(payload)
    except Exception as error:
        raise SchemaValidationError(
            f"{provider} lieferte keine gültige Antwort im erwarteten Schema.", payload
        ) from error
