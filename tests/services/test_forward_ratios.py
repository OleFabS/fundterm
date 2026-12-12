import asyncio
from datetime import UTC, datetime

import pytest

from fundterm.db.repo import Repository
from fundterm.services.forward_ratios import FORWARD_CATALOG, forward_cells, forward_series
from fundterm.services.market import MarketCache
from fundterm.services.valuation import FiledFundamentals, Valuation


def stamp(day):
    return datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp()


def estimate(value, unit, year, analysts=8):
    return {"value": value, "unit": unit, "end": year, "analysts": analysts}


def snapshot():
    return {
        "date": "2024-09-30",
        "source": "Yahoo · Konsens",
        "eps": [estimate(3, "USD", "2024-12-31"), estimate(7, "USD", "2025-12-31", 12)],
        "revenue": [estimate(80, "USD", "2024-12-31"), estimate(120, "USD", "2025-12-31")],
    }


def valuation(days):
    source = FiledFundamentals({}, "1231")
    source._snapshots["2024-01-01"] = {
        "revenue": {"value": 100, "unit": "USD"},
        "shares_outstanding": {"value": 3, "unit": "shares"},
        "debt": {"value": 12, "unit": "USD"},
        "cash_and_investments": {"value": 4, "unit": "USD"},
    }
    source.dates = ["2024-01-01"]
    return Valuation(
        source, {"currency": "USD", "points": [{"time": day, "value": 60} for day in days]}, {}
    )


def test_forward_multiples_for_known_estimates():
    point = snapshot()
    cells = forward_cells(valuation([point["date"]]), point)
    multiplier = {
        "forward_pe": 10,
        "forward_ev_sales": 188 / 110,
        "peg": 0.075,
        "forward_price_sales": 180 / 110,
        "forward_earnings_yield": 10,
    }
    assert {item.key for item in FORWARD_CATALOG} == multiplier.keys()
    for key, value in multiplier.items():
        assert cells[key]["value"] == pytest.approx(value, abs=0.00005)
    eps = next(item for item in cells["forward_pe"]["inputs"] if item["key"] == "forward_eps")
    assert [row["weight"] for row in eps["components"]] == [0.25, 0.75]
    assert [row["analysts"] for row in eps["components"]] == [8, 12]
    assert [row["end"] for row in eps["components"]] == ["2024-12-31", "2025-12-31"]


def test_two_fetches_persist_with_only_the_yahoo_estimate_points(tmp_path):
    repo = Repository(tmp_path / "ratios.duckdb")
    now = stamp("2024-09-30")
    market = MarketCache(repo, clock=lambda: now)
    data = snapshot()
    eps = data["eps"]
    data["eps_trend"] = {"7": eps, "30": eps, "60": eps, "90": eps}

    async def fetch():
        return {"forward_consensus": data, "ratings": []}

    try:

        async def run_two() -> None:
            nonlocal now
            for _ in range(2):
                await market.load("analysts", "EXAMPLE", "Yahoo", 60, fetch)
                await market.flight.drain()
                now += 86400 * 2

        asyncio.run(run_two())
        records = repo.consensus_snapshots("EXAMPLE")
        assert [row["date"] for row in records] == ["2024-09-30", "2024-10-02"]
        days = [
            "2024-07-02",
            "2024-07-04",
            "2024-08-01",
            "2024-08-03",
            "2024-08-31",
            "2024-09-02",
            "2024-09-23",
            "2024-09-25",
            "2024-09-30",
            "2024-10-02",
        ]
        points = forward_series(valuation(days), records)
        assert [point["end"] for point in points["forward_pe"]] == days
        assert [point["end"] for point in points["forward_ev_sales"]] == days[-2:]
        assert all(point["value"] is not None for point in points["forward_pe"])
    finally:
        repo.close()


def test_rebased_yahoo_trend_uses_rebased_close_and_keeps_fiscal_years():
    data = snapshot()
    source = valuation(["2024-09-30"])
    source.market["splits"] = [{"time": "2024-10-15", "value": 2}]
    assert forward_cells(source, data)["forward_pe"]["value"] == 20
    assert (
        forward_cells(source, {**data, "trend": True, "basis_date": "2024-10-15"})["forward_pe"][
            "value"
        ]
        == 10
    )
    assert forward_cells(source, {**data, "date": "2023-10-01"})["forward_pe"]["value"] is None


def test_latest_snapshot_peg_uses_current_quote_and_both_fiscal_eps_estimates():
    from fundterm.services.company_ratios import latest_cells

    data = snapshot()
    data["eps"] = [estimate(5, "USD", "2024-12-31"), estimate(5.8, "USD", "2025-12-31")]
    source = valuation(["2024-09-30", "2024-10-01"])
    source.prices.rows["2024-10-01"] = 112
    current = latest_cells(source, [data], "2024-10-01")
    assert current["forward_pe"]["value"] == pytest.approx(20)
    assert current["peg"]["value"] == pytest.approx(1.25)
    growth = next(
        item for item in current["peg"]["inputs"] if item["key"] == "eps_growth_consensus"
    )
    assert [part["value"] for part in growth["components"]] == [5, 5.8]


def test_forward_consensus_columns_use_fiscal_and_ntm_estimates():
    from fundterm.services.forward_ratios import forward_columns

    data = snapshot()
    columns = forward_columns(valuation([data["date"]]), data, data["date"])
    assert [col["id"] for col in columns] == ["current_fy", "next_fy", "ntm"]
    assert [col["cells"]["forward_pe"]["value"] for col in columns] == [20, 60 / 7, 10]
    assert [col["cells"]["forward_price_sales"]["value"] for col in columns] == [
        180 / 80,
        180 / 120,
        180 / 110,
    ]
