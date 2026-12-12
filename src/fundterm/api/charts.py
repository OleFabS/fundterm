import asyncio
from collections.abc import Awaitable
from datetime import date

from fastapi import APIRouter, HTTPException, Request

from fundterm import text
from fundterm.api.company import financial_data, service
from fundterm.api.kpi import stored_kpi_entries, stored_kpi_values
from fundterm.services.chart_conversions import add_conversions
from fundterm.services.charts import build_catalog, point
from fundterm.services.company import CompanyService
from fundterm.services.company_ratios import chart_ratio_rows, daily_ratios
from fundterm.services.forward_ratios import company_consensus
from fundterm.services.segments import company_segments
from fundterm.services.valuation import VALUATIONS

router = APIRouter(prefix="/api")


@router.get("/company/{ticker}/chart-series")
async def chart_series(ticker: str, request: Request) -> dict:
    return await load_catalog(service(request), ticker)


async def load_catalog(provider: CompanyService, ticker: str) -> dict:
    issuer = await provider.company(ticker)
    warnings = []

    async def optional[T](operation: Awaitable[T], fallback: T, warning: str | None) -> T:
        try:
            return await operation
        except Exception:
            if warning:
                warnings.append(warning)
            return fallback

    financials, segments, kpis, entries, (ratios, basis), snapshots = await asyncio.gather(
        financial_data(provider, issuer),
        optional(
            company_segments(provider, issuer["ticker"]),
            {"blocks": []},
            text.SEGMENTS_TEMPORARILY_UNAVAILABLE,
        ),
        optional(
            stored_kpi_values(provider, issuer["cik"]),
            [],
            text.KPI_VALUES_TEMPORARILY_UNAVAILABLE,
        ),
        optional(
            stored_kpi_entries(provider, issuer["cik"]),
            [],
            text.KPI_LIST_TEMPORARILY_UNAVAILABLE,
        ),
        optional(
            chart_ratio_rows(provider, issuer),
            ({}, {}),
            text.RATIOS_TEMPORARILY_UNAVAILABLE,
        ),
        optional(
            company_consensus(provider, issuer["ticker"]),
            [],
            None,
        ),
    )
    catalog = build_catalog(
        issuer,
        financials,
        segments,
        kpis,
        ratios,
        basis=basis,
        kpi_entries=entries or [],
        estimates=snapshots[-1] if snapshots else None,
    )
    market = getattr(provider, "market", None)
    refreshing = (
        bool(issuer.get("refreshing"))
        or bool(financials.get("refreshing"))
        or bool(segments.get("refreshing"))
        or (
            market is not None
            and (
                market.is_refreshing("valuation_market", issuer["ticker"])
                or market.is_refreshing("analysts", issuer["ticker"])
                or market.is_refreshing("prices", issuer["ticker"])
                or market.is_refreshing("prices_max", issuer["ticker"])
                or market.is_refreshing("quarterly_ratios_v2", issuer["ticker"])
            )
        )
    )
    return text.display_payload(
        {
            **catalog,
            "refreshing": refreshing,
            "warnings": list(dict.fromkeys([*warnings, *catalog["warnings"]])),
        }
    )


@router.get("/company/{ticker}/chart-series/daily")
async def chart_daily(ticker: str, key: str, request: Request, start: date | None = None) -> dict:
    if key not in VALUATIONS:
        raise HTTPException(422, text.UNKNOWN_HISTORICAL_MULTIPLE)
    result = await daily_ratios(service(request), ticker, key, start)
    points = [point(row, source="Yahoo") for row in result["points"]]
    add_conversions(
        [{"unit": VALUATIONS[key].unit, "kind": "ratio", "points": {"daily": points}}], {}
    )
    return {"points": points}
