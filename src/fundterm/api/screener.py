import asyncio
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request

from fundterm.api.company import service
from fundterm.services.screener import Scope, SortDir, parse_filter, screen_companies

router = APIRouter(prefix="/api/screener")


@router.get("")
async def screener(
    request: Request,
    scope: Scope = "all",
    tickers: str | None = None,
    q: str | None = None,
    sort: str | None = None,
    dir: SortDir = "desc",
    filter: Annotated[list[str] | None, Query()] = None,
) -> dict:
    """Screen, filter, and compare locally cached companies without network calls."""
    rules = []
    for raw in filter or []:
        try:
            rules.append(parse_filter(raw))
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
    ticker_list = [item for item in (tickers or "").split(",") if item.strip()] if tickers else None
    repo = service(request).repo
    return await asyncio.to_thread(
        screen_companies,
        repo,
        scope=scope,
        tickers=ticker_list,
        query=q,
        filters=rules,
        sort_by=sort,
        sort_dir=dir,
    )
