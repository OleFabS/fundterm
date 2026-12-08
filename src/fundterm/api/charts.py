import asyncio
from datetime import date

from fastapi import APIRouter, HTTPException, Request

from fundterm.api.company import financial_data, service
from fundterm.api.kpi import stored_kpi_values
from fundterm.services.chart_conversions import add_conversions
from fundterm.services.charts import build_catalog, point
from fundterm.services.company_ratios import chart_ratio_rows, daily_ratios
from fundterm.services.segments import company_segments
from fundterm.services.valuation import VALUATIONS

router = APIRouter(prefix="/api")


@router.get("/company/{ticker}/chart-series")
async def chart_series(ticker: str, request: Request) -> dict:
    provider = service(request)
    issuer = await provider.company(ticker)
    financials, segments, kpis, (ratios, basis) = await asyncio.gather(
        financial_data(provider, issuer),
        company_segments(provider, issuer["ticker"]),
        stored_kpi_values(provider, issuer["cik"]),
        chart_ratio_rows(provider, issuer),
    )
    return build_catalog(issuer, financials, segments, kpis, ratios, basis=basis)


@router.get("/company/{ticker}/chart-series/daily")
async def chart_daily(ticker: str, key: str, request: Request, start: date | None = None) -> dict:
    if key not in VALUATIONS:
        raise HTTPException(422, "Unbekanntes historisches Multiple")
    result = await daily_ratios(service(request), ticker, key, start)
    points = [point(row, source="Yahoo") for row in result["points"]]
    add_conversions(
        [{"unit": VALUATIONS[key].unit, "kind": "ratio", "points": {"daily": points}}], {}
    )
    return {"points": points}
