import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import yfinance
from yfinance.exceptions import YFRateLimitError

from fundterm.db.repo import Repository
from fundterm.providers.base import ProviderError
from fundterm.providers.yahoo import YahooProvider
from fundterm.providers.yahoo.analysts import bank_ratings
from fundterm.services.market import ANALYST_TTL, PRICE_TTL, MarketCache


@pytest.fixture
def market_data():
    return json.loads((Path(__file__).parents[1] / "fixtures/yahoo/market.json").read_text())


def test_yahoo_prices_cache_and_analysts(tmp_path, monkeypatch, market_data):
    calls = []
    history_periods = []

    def ticker(symbol):
        calls.append(symbol)
        grades = pd.DataFrame(market_data["grades"]).set_index("date")
        grades.index = pd.to_datetime(grades.index)
        history = pd.Series(market_data["prices"], name="Close").to_frame()
        history.index = pd.to_datetime(history.index)

        def get_history(**kwargs):
            history_periods.append(kwargs.get("period"))
            return history

        return SimpleNamespace(
            history=get_history,
            analyst_price_targets={"low": 80, "mean": 100, "high": 110, "current": 91.3},
            upgrades_downgrades=grades,
            recommendations=pd.DataFrame([{"period": "0m", "buy": 20}]),
            earnings_estimate=pd.DataFrame(market_data["estimates"]).T,
            revenue_estimate=pd.DataFrame(market_data["estimates"]).T,
            earnings_history=pd.DataFrame(),
        )

    monkeypatch.setattr(yfinance, "Ticker", ticker)

    async def run():
        now = datetime(2025, 1, 5, tzinfo=UTC).timestamp()
        repo = Repository(tmp_path / "market.duckdb")
        cache = MarketCache(repo, lambda: now)
        yahoo = YahooProvider()
        try:
            prices = await cache.load(
                "prices", "NFLX", "Yahoo", PRICE_TTL, lambda: yahoo.prices("NFLX")
            )
            assert prices["points"] == [
                {"time": "2025-01-02", "value": 90.2},
                {"time": "2025-01-03", "value": 91.3},
            ]
            assert (
                await cache.load("prices", "NFLX", "Yahoo", PRICE_TTL, lambda: yahoo.prices("NFLX"))
                == prices
            )
            assert calls == ["NFLX"]
            assert history_periods == ["max"]
            assert repo.get("prices", "NFLX").value["points"] == prices["points"]
            analysts = await cache.load(
                "analysts", "NVDA", "Yahoo", ANALYST_TTL, lambda: yahoo.analysts("NVDA")
            )
            banks = {bank["firm"]: bank for bank in analysts["banks"]}
            assert len(banks) == 2
            assert banks["Bank A"]["previous_target"] == 100
            assert banks["Bank A"]["change"] == 10
            assert banks["Bank B"]["target"] is None
            for estimates in analysts["consensus"].values():
                assert estimates["current_year"] == {
                    "average": 4,
                    "low": 3,
                    "high": 5,
                    "analysts": 22,
                }
                assert estimates["next_year"] == {"average": 6, "low": 5, "high": 7, "analysts": 16}
            now += 150 * ANALYST_TTL
            stale_analysts = await cache.load(
                "analysts", "NVDA", "Yahoo", ANALYST_TTL, lambda: yahoo.analysts("NVDA")
            )
            assert stale_analysts["stale"] is True
            assert stale_analysts["refreshing"] is True
            await cache.flight.drain()
            analysts = await cache.load(
                "analysts", "NVDA", "Yahoo", ANALYST_TTL, lambda: yahoo.analysts("NVDA")
            )
            assert analysts["stale"] is False
            assert analysts["refreshing"] is False
            assert [point["month"] for point in analysts["rating_history"]] == [
                "2025-01",
                "2025-06",
            ]
        finally:
            repo.close()

    asyncio.run(run())


def test_grades_without_price_columns():
    grades = pd.DataFrame(
        [{"Firm": "Bank A", "ToGrade": "Buy"}], index=pd.to_datetime(["2025-01-03"])
    )
    bank = bank_ratings(grades)[0]
    assert bank["target"] is bank["previous_target"] is bank["change"] is None


def test_rate_limit_backoff_does_not_break_prices(monkeypatch):
    pauses = []

    class Stock:
        @property
        def analyst_price_targets(self):
            raise YFRateLimitError()

        def history(self, **kwargs):
            return pd.DataFrame()

    monkeypatch.setattr(yfinance, "Ticker", lambda _: Stock())
    monkeypatch.setattr("fundterm.providers.yahoo.random.uniform", lambda *_: 0.25)
    monkeypatch.setattr("fundterm.providers.yahoo.time.sleep", pauses.append)

    async def run():
        yahoo = YahooProvider()
        with pytest.raises(ProviderError, match="rate limit"):
            await yahoo.analysts("NVDA")
        assert await yahoo.prices("NVDA") == {"points": [], "current_price": None}

    asyncio.run(run())
    assert pauses == [1.25, 2.25]


def test_forward_consensus_preserves_yahoo_units_fiscal_dates_and_observations():
    from types import SimpleNamespace

    from fundterm.providers.yahoo.analysts import forward_consensus

    row = {
        "period": "0y",
        "endDate": "2026-12-31",
        "earningsEstimate": {
            "avg": {"raw": 17.5},
            "earningsCurrency": "USD",
            "numberOfAnalysts": {"raw": 11},
        },
        "revenueEstimate": {"avg": {"raw": 5e12}, "revenueCurrency": "TWD"},
        "epsTrend": {"7daysAgo": {"raw": 16.9}, "epsTrendCurrency": "USD"},
    }
    stock = SimpleNamespace(
        _analysis=SimpleNamespace(_fetch_earnings_trend=lambda _: {"trend": [row]}),
    )
    result = forward_consensus(stock)
    assert result["eps"][0] == {
        "value": 17.5,
        "unit": "USD",
        "analysts": 11,
        "end": "2026-12-31",
    }
    assert result["revenue"][0]["unit"] == "TWD"
    assert result["eps_trend"]["7"] == [{"value": 16.9, "unit": "USD", "end": "2026-12-31"}]
    assert result["eps_trend"]["30"] == []


def test_yahoo_quarterly_gaap_earnings_preserve_currency_and_quoted_share_basis():
    from types import SimpleNamespace

    from fundterm.providers.yahoo.financials import listed_earnings

    history = [
        {"quarter": {"fmt": "2026-09-30"}, "currency": "USD", "epsActual": {"raw": 4.60}},
        {"quarter": {"fmt": "2026-06-30"}, "currency": "USD", "epsActual": {"raw": 4.31}},
    ]

    def fetch(modules):
        assert modules == ["earningsHistoryGaap"]
        return {"quoteSummary": {"result": [{"earningsHistoryGaap": {"history": history}}]}}

    ticker = SimpleNamespace(_analysis=SimpleNamespace(_fetch=fetch))
    result = listed_earnings(ticker, {"2026-09-30"})
    assert [(row["end"], row["value"], row["unit"], row["share_basis"]) for row in result] == [
        ("2026-09-30", 4.60, "USD/shares", "listed"),
    ]


def test_forward_consensus_captures_quarterly_estimates_and_range():
    from types import SimpleNamespace

    from fundterm.providers.yahoo.analysts import forward_consensus

    rows = [
        {
            "period": "0y",
            "endDate": "2026-12-31",
            "earningsEstimate": {
                "avg": {"raw": 5.2},
                "low": {"raw": 4.9},
                "high": {"raw": 5.6},
                "earningsCurrency": "USD",
                "numberOfAnalysts": {"raw": 24},
            },
            "revenueEstimate": {
                "avg": {"raw": 120e9},
                "low": {"raw": 115e9},
                "high": {"raw": 125e9},
                "revenueCurrency": "USD",
                "numberOfAnalysts": {"raw": 22},
            },
        },
        {
            "period": "0q",
            "endDate": "2026-06-30",
            "earningsEstimate": {
                "avg": {"raw": 1.3},
                "low": {"raw": 1.2},
                "high": {"raw": 1.4},
                "earningsCurrency": "USD",
                "numberOfAnalysts": {"raw": 18},
            },
            "revenueEstimate": {
                "avg": {"raw": 30e9},
                "revenueCurrency": "USD",
                "numberOfAnalysts": {"raw": 17},
            },
        },
    ]
    stock = SimpleNamespace(
        _analysis=SimpleNamespace(_fetch_earnings_trend=lambda _: {"trend": rows}),
    )
    result = forward_consensus(stock)
    assert result["eps"] == [
        {
            "value": 5.2,
            "unit": "USD",
            "end": "2026-12-31",
            "analysts": 24,
            "low": 4.9,
            "high": 5.6,
        }
    ]
    assert result["revenue"][0]["low"] == 115e9
    assert result["revenue"][0]["high"] == 125e9
    assert result["quarterly_eps"] == [
        {
            "value": 1.3,
            "unit": "USD",
            "end": "2026-06-30",
            "analysts": 18,
            "low": 1.2,
            "high": 1.4,
        }
    ]
    assert result["quarterly_revenue"] == [
        {"value": 30e9, "unit": "USD", "end": "2026-06-30", "analysts": 17}
    ]
