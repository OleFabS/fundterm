import asyncio
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from fundterm.app import create_app
from fundterm.config import Identity
from fundterm.db.repo import Repository
from fundterm.providers.base import ProviderError
from fundterm.providers.sec.client import SecClient
from fundterm.services.company import COMPANY_TTL, CompanyService
from fundterm.services.market import PRICE_TTL, REVALIDATE_ERROR_TTL, MarketCache


def test_market_cache_swr_returns_immediately_and_deduplicates(tmp_path: Path) -> None:
    async def run() -> None:
        now = 1_000_000.0
        repo = Repository(tmp_path / "market.duckdb")
        cache = MarketCache(repo, clock=lambda: now)
        release = asyncio.Event()
        calls = 0

        async def fetch() -> dict:
            nonlocal calls
            calls += 1
            if calls == 1:
                return {"current_price": 100.0, "points": [{"time": "2025-01-01", "value": 100.0}]}
            await release.wait()
            return {"current_price": 125.0, "points": [{"time": "2025-01-02", "value": 125.0}]}

        try:
            initial = await cache.load("prices", "ACME", "Yahoo", PRICE_TTL, fetch)
            assert initial["current_price"] == 100.0
            assert initial["stale"] is False
            assert initial["refreshing"] is False
            assert calls == 1

            # Expire TTL: multiple concurrent callers receive cached data immediately
            # without blocking on `release`, and only one background fetch starts.
            now += PRICE_TTL + 1
            first, second = await asyncio.gather(
                cache.load("prices", "ACME", "Yahoo", PRICE_TTL, fetch),
                cache.load("prices", "ACME", "Yahoo", PRICE_TTL, fetch),
            )
            assert first["current_price"] == 100.0
            assert first["stale"] is True
            assert first["refreshing"] is True
            assert second["current_price"] == 100.0
            assert second["stale"] is True
            assert second["refreshing"] is True
            assert cache.is_refreshing("prices", "ACME") is True

            # Let background refresh finish.
            release.set()
            await cache.flight.drain()
            assert calls == 2
            assert cache.is_refreshing("prices", "ACME") is False

            # Next read serves updated DuckDB data immediately as fresh.
            fresh = await cache.load("prices", "ACME", "Yahoo", PRICE_TTL, fetch)
            assert fresh["current_price"] == 125.0
            assert fresh["stale"] is False
            assert fresh["refreshing"] is False
        finally:
            await cache.flight.cancel_background()
            repo.close()

    asyncio.run(run())


def test_market_cache_swr_offline_fallback_and_cooldown(tmp_path: Path) -> None:
    async def run() -> None:
        now = 1_000_000.0
        repo = Repository(tmp_path / "market.duckdb")
        cache = MarketCache(repo, clock=lambda: now)
        calls = 0
        fail = False

        async def fetch() -> dict:
            nonlocal calls
            calls += 1
            if fail:
                raise ProviderError("Yahoo offline")
            return {"current_price": 50.0 + calls, "points": []}

        try:
            initial = await cache.load("prices", "ACME", "Yahoo", PRICE_TTL, fetch)
            assert initial["current_price"] == 51.0

            # Expire TTL while offline: serves stale immediately, attempts background once,
            # then enters cooldown so subsequent reads don't hammer the dead upstream.
            now += PRICE_TTL + 1
            fail = True
            first = await cache.load("prices", "ACME", "Yahoo", PRICE_TTL, fetch)
            assert first["current_price"] == 51.0
            assert first["stale"] is True
            assert first["refreshing"] is True

            await cache.flight.drain()
            assert calls == 2

            during_cooldown = await cache.load("prices", "ACME", "Yahoo", PRICE_TTL, fetch)
            assert during_cooldown["current_price"] == 51.0
            assert during_cooldown["stale"] is True
            assert during_cooldown["refreshing"] is False
            assert calls == 2

            # After cooldown expires and provider recovers, background revalidation updates cache.
            now += REVALIDATE_ERROR_TTL + 1
            fail = False
            retry = await cache.load("prices", "ACME", "Yahoo", PRICE_TTL, fetch)
            assert retry["refreshing"] is True
            await cache.flight.drain()
            assert calls == 3

            recovered = await cache.load("prices", "ACME", "Yahoo", PRICE_TTL, fetch)
            assert recovered["current_price"] == 53.0
            assert recovered["stale"] is False
            assert recovered["refreshing"] is False
        finally:
            await cache.flight.cancel_background()
            repo.close()

    asyncio.run(run())


def test_manual_refresh_fetches_synchronously_and_clears_cooldown(tmp_path: Path) -> None:
    now = 2_000_000.0
    cik = "0000999999"
    state = {"down": False, "revenue": 100}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if state["down"]:
            return httpx.Response(503)
        if path == "/files/company_tickers_exchange.json":
            return httpx.Response(
                200,
                json={
                    "fields": ["cik", "name", "ticker", "exchange"],
                    "data": [[int(cik), "Acme Corp", "ACME", "NASDAQ"]],
                },
            )
        if path == f"/submissions/CIK{cik}.json":
            accn = f"0000000001-25-00000{1 if state['revenue'] == 100 else 2}"
            return httpx.Response(
                200,
                json={
                    "cik": cik,
                    "name": "Acme Corp",
                    "sic": "7372",
                    "sicDescription": "Software",
                    "fiscalYearEnd": "1231",
                    "filings": {
                        "recent": {
                            "accessionNumber": [accn],
                            "form": ["10-K"],
                            "filingDate": ["2025-02-01"],
                            "reportDate": ["2024-12-31"],
                            "primaryDocument": ["acme-10k.htm"],
                            "isXBRL": [0],
                        },
                        "files": [],
                    },
                },
            )
        if path == f"/api/xbrl/companyfacts/CIK{cik}.json":
            accn = f"0000000001-25-00000{1 if state['revenue'] == 100 else 2}"
            return httpx.Response(
                200,
                json={
                    "facts": {
                        "us-gaap": {
                            "Revenues": {
                                "units": {
                                    "USD": [
                                        {
                                            "start": "2024-01-01",
                                            "end": "2024-12-31",
                                            "val": state["revenue"],
                                            "form": "10-K",
                                            "accn": accn,
                                            "filed": "2025-02-01",
                                        }
                                    ]
                                }
                            }
                        }
                    }
                },
            )
        return httpx.Response(404)

    repo = Repository(tmp_path / "fundterm.duckdb")
    identity = Identity(name="Test User", email="test@example.com")
    app = create_app(tmp_path)
    app.state.config.save(identity)
    sec = SecClient(lambda: identity, transport=httpx.MockTransport(handler))
    service = CompanyService(repo, sec, clock=lambda: now)
    app.state.company_service = service

    with TestClient(app, base_url="http://127.0.0.1") as client:
        first = client.get("/api/company/ACME/financials").json()
        assert first["stale"] is False
        assert first["refreshing"] is False
        assert first["values"][0]["value"] == 100

        # Expire cache while SEC is down -> background fails, enters cooldown.
        now += COMPANY_TTL + 1
        state["down"] = True
        stale = client.get("/api/company/ACME").json()
        assert stale["stale"] is True
        assert stale["refreshing"] is True
        if client.portal is not None:
            client.portal.call(service.wait_for_revalidation)

        after_fail = client.get("/api/company/ACME").json()
        assert after_fail["stale"] is True
        assert after_fail["refreshing"] is False

        # Manual refresh clears cooldown and sets fetched_at=0 -> next GET fetches synchronously!
        state["down"] = False
        state["revenue"] = 250
        assert client.post("/api/company/ACME/refresh", json={}).status_code == 200
        refreshed = client.get("/api/company/ACME/financials").json()
        assert refreshed["stale"] is False
        assert refreshed["refreshing"] is False
        assert refreshed["values"][0]["value"] == 250
