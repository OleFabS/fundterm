import asyncio

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from fundterm.api.company import service
from fundterm.providers.sec.tickers import normalize_ticker

router = APIRouter(prefix="/api/watchlist")


class WatchlistEntry(BaseModel):
    ticker: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9.\-^]+$")


@router.get("")
async def watchlist(request: Request) -> list[str]:
    return await asyncio.to_thread(service(request).repo.watchlist)


@router.post("")
async def add_watchlist(entry: WatchlistEntry, request: Request) -> list[str]:
    company_service = service(request)
    match = await company_service.exact_match(entry.ticker)
    await asyncio.to_thread(company_service.repo.set_watchlist, match["ticker"], True)
    return await asyncio.to_thread(company_service.repo.watchlist)


@router.delete("")
async def remove_watchlist(entry: WatchlistEntry, request: Request) -> list[str]:
    company_service = service(request)
    ticker = normalize_ticker(entry.ticker)
    await asyncio.to_thread(company_service.repo.set_watchlist, ticker, False)
    return await asyncio.to_thread(company_service.repo.watchlist)
