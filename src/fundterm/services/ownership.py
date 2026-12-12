"""Combine SEC Form 4 insider transactions with Yahoo institutional holders & events."""

import asyncio
from typing import Any

from fundterm.providers.base import ProviderError
from fundterm.providers.sec.client import SecError
from fundterm.providers.sec.form4 import fetch_insider_transactions
from fundterm.providers.yahoo.ownership import fetch_yahoo_ownership
from fundterm.services.company import CompanyService

OWNERSHIP_TTL = 24 * 3600


async def company_ownership(service: CompanyService, ticker: str) -> dict[str, Any]:
    """Return insider trades (SEC Form 4), institutional holders (13F), and upcoming events.

    Each source is cached independently in DuckDB (24h TTL) and fails in isolation
    so a Yahoo outage never blocks SEC Form 4 insider data.
    """
    issuer = await service.company(ticker)
    cik = issuer["cik"]
    canonical = issuer["ticker"]
    warnings: list[str] = []

    insiders: list[dict[str, Any]] = []
    insiders_stale = False
    insiders_refreshing = False
    try:
        insider_data = await service.market.load(
            "insiders",
            cik,
            "SEC",
            OWNERSHIP_TTL,
            lambda: _load_insiders(service, cik, issuer.get("filings", [])),
        )
        insiders = list(insider_data.get("transactions") or [])
        insiders_stale = bool(insider_data.get("stale"))
        insiders_refreshing = bool(insider_data.get("refreshing"))
    except (SecError, ProviderError) as error:
        warnings.append(f"SEC Form 4 unavailable: {error}")

    institutions: list[dict[str, Any]] = []
    major_holders: dict[str, Any] = {
        "insiders_pct": None,
        "institutions_pct": None,
        "institutions_float_pct": None,
        "institutions_count": None,
    }
    events: dict[str, Any] = {
        "earnings_dates": [],
        "eps_estimate": None,
        "revenue_estimate": None,
        "ex_dividend_date": None,
        "dividend_date": None,
    }
    market_stale = False
    market_refreshing = False
    try:
        market_data = await service.market.load(
            "ownership_market",
            canonical,
            "Yahoo",
            OWNERSHIP_TTL,
            lambda: fetch_yahoo_ownership(canonical),
        )
        institutions = list(market_data.get("institutions") or [])
        if isinstance(market_data.get("major_holders"), dict):
            major_holders = market_data["major_holders"]
        if isinstance(market_data.get("events"), dict):
            events = market_data["events"]
        market_stale = bool(market_data.get("stale"))
        market_refreshing = bool(market_data.get("refreshing"))
    except ProviderError as error:
        warnings.append(str(error))

    return {
        "ticker": canonical,
        "insiders": insiders,
        "institutions": institutions,
        "major_holders": major_holders,
        "events": events,
        "stale": insiders_stale or market_stale,
        "refreshing": bool(issuer.get("refreshing")) or insiders_refreshing or market_refreshing,
        "warnings": warnings,
    }


async def _load_insiders(service: CompanyService, cik: str, filings: list[dict]) -> dict[str, Any]:
    txns = await fetch_insider_transactions(service.sec, cik, filings)
    return {"transactions": txns}


def empty_ownership(ticker: str) -> dict[str, Any]:
    return {
        "ticker": ticker,
        "insiders": [],
        "institutions": [],
        "major_holders": {
            "insiders_pct": None,
            "institutions_pct": None,
            "institutions_float_pct": None,
            "institutions_count": None,
        },
        "events": {
            "earnings_dates": [],
            "eps_estimate": None,
            "revenue_estimate": None,
            "ex_dividend_date": None,
            "dividend_date": None,
        },
        "stale": False,
        "warnings": [],
    }


_ = asyncio  # keep module ready for async helpers
