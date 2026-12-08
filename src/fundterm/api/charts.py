import asyncio

from fastapi import APIRouter, Request

from fundterm.api.company import financial_data, service
from fundterm.api.kpi import stored_kpi_values
from fundterm.services.charts import build_catalog
from fundterm.services.company_ratios import chart_ratio_rows
from fundterm.services.segments import company_segments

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
