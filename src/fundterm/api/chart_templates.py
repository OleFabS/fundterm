import asyncio
import re
from datetime import date
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, field_validator, model_validator

from fundterm import text
from fundterm.api.company import service
from fundterm.providers.sec.tickers import normalize_ticker

router = APIRouter(prefix="/api/chart-templates")


class CompanySeriesOptions(BaseModel):
    style: Literal["line", "bar", "stack"] | None = None
    own_axis: bool | None = Field(default=None, alias="ownAxis")
    inverse: bool | None = None
    labels: bool | None = None
    hidden: bool | None = None
    removed: bool | None = None
    guides: list[Literal["mean", "median", "low", "high"]] | None = Field(
        default=None, max_length=4
    )


class Selection(BaseModel):
    id: str = Field(min_length=1, max_length=600)
    label: str = Field(default="", max_length=600)
    style: Literal["line", "bar"]
    transform: Literal["value", "growth", "margin", "per_share"]
    stack: bool
    companies: dict[str, CompanySeriesOptions] | None = Field(default=None, max_length=5)


class Setup(BaseModel):
    tickers: list[str] = Field(min_length=1, max_length=5)
    selections: list[Selection] = Field(min_length=1, max_length=8)
    cadence: Literal["annual", "quarter", "ltm", "daily"]
    start: date | Literal[""] = ""
    end: date | Literal[""] = ""
    title: str = Field(default="", max_length=100)

    @field_validator("tickers")
    @classmethod
    def validate_tickers(cls, tickers: list[str]) -> list[str]:
        tickers = [normalize_ticker(ticker) for ticker in tickers]
        if any(not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,15}", ticker) for ticker in tickers):
            raise ValueError(text.INVALID_TICKER)
        if len(set(tickers)) != len(tickers):
            raise ValueError(text.TICKERS_MUST_BE_UNIQUE)
        return tickers

    @model_validator(mode="after")
    def validate_setup(self) -> "Setup":
        if self.start and self.end and self.start > self.end:
            raise ValueError(text.START_DATE_IS_AFTER_END_DATE)
        if any(set(item.companies or {}) - set(self.tickers) for item in self.selections):
            raise ValueError(text.SERIES_SETTINGS_REQUIRE_A_SELECTED_COMPANY)
        if len({item.id for item in self.selections}) != len(self.selections):
            raise ValueError(text.SERIES_MUST_BE_UNIQUE)
        return self


class Template(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    setup: Setup

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, name: object) -> object:
        return name.strip() if isinstance(name, str) else name


@router.get("")
async def chart_templates(request: Request) -> list[dict]:
    return await asyncio.to_thread(service(request).repo.chart_templates)


@router.post("")
async def save_chart_template(request: Request, body: Template) -> Template:
    await asyncio.to_thread(
        service(request).repo.put,
        "chart_template",
        body.name,
        body.model_dump(mode="json", by_alias=True, exclude_none=True),
        "local",
    )
    return body
