from pathlib import Path

from fundterm.db.repo import Repository
from fundterm.services.screener import FilterRule, parse_filter, screen_companies


def _seed_company(
    repo: Repository,
    *,
    cik: str,
    ticker: str,
    name: str,
    industry: str,
    revenue: float,
    gross_profit: float,
    operating_income: float,
    net_income: float,
    eps_diluted: float,
    shares_diluted: float,
    price: float,
    equity: float,
    cash: float,
    debt: float,
    ocf: float,
    capex: float,
    prior_revenue: float,
) -> None:
    def row(
        metric: str, value: float, *, end: str, period: str = "annual", unit: str = "USD"
    ) -> dict:
        return {
            "metric": metric,
            "period": period,
            "end": end,
            "start": f"{int(end[:4]) - 1}-12-31" if period == "annual" else None,
            "filed": f"{int(end[:4]) + 1}-02-01",
            "unit": unit,
            "value": value,
            "derived": False,
        }

    values = [
        row("revenue", prior_revenue, end="2024-12-31"),
        row("revenue", revenue, end="2025-12-31"),
        row("gross_profit", gross_profit, end="2025-12-31"),
        row("operating_income", operating_income, end="2025-12-31"),
        row("net_income", net_income, end="2025-12-31"),
        row("eps_diluted", eps_diluted, end="2025-12-31", unit="USD/shares"),
        row("shares_diluted", shares_diluted, end="2025-12-31", unit="shares"),
        row("equity", equity, end="2025-12-31", period="instant"),
        row("cash", cash, end="2025-12-31", period="instant"),
        row("debt", debt, end="2025-12-31", period="instant"),
        row("operating_cash_flow", ocf, end="2025-12-31"),
        row("capex", capex, end="2025-12-31"),
    ]
    repo.put(
        "company",
        cik,
        {
            "cik": cik,
            "ticker": ticker,
            "name": name,
            "sic_description": industry,
            "foreign_issuer": False,
            "financials": {"values": values, "source": "SEC"},
        },
        "SEC",
    )
    repo.put(
        "prices",
        ticker,
        {"current_price": price, "points": [{"time": "2026-12-11", "value": price}]},
        "Yahoo",
    )


def test_screener_computes_metrics_filters_sorts_and_scopes(tmp_path: Path) -> None:
    repo = Repository(tmp_path / "fundterm.duckdb")
    _seed_company(
        repo,
        cik="0000000001",
        ticker="ALFA",
        name="Alfa Corp",
        industry="Software",
        revenue=1000.0,
        gross_profit=700.0,
        operating_income=300.0,
        net_income=200.0,
        eps_diluted=2.0,
        shares_diluted=100.0,
        price=40.0,
        equity=800.0,
        cash=200.0,
        debt=100.0,
        ocf=320.0,
        capex=70.0,
        prior_revenue=800.0,
    )
    _seed_company(
        repo,
        cik="0000000002",
        ticker="BETA",
        name="Beta Industrial",
        industry="Machinery",
        revenue=2000.0,
        gross_profit=600.0,
        operating_income=200.0,
        net_income=100.0,
        eps_diluted=1.0,
        shares_diluted=100.0,
        price=10.0,
        equity=1000.0,
        cash=100.0,
        debt=500.0,
        ocf=180.0,
        capex=80.0,
        prior_revenue=1900.0,
    )
    repo.set_watchlist("ALFA", True)

    all_result = screen_companies(repo, sort_by="pe", sort_dir="asc")
    assert all_result["total_loaded"] == 2
    assert [row["ticker"] for row in all_result["rows"]] == ["BETA", "ALFA"]
    alfa = next(row for row in all_result["rows"] if row["ticker"] == "ALFA")
    assert alfa["watched"] is True
    assert alfa["metrics"]["market_cap"] == 4000.0
    assert alfa["metrics"]["enterprise_value"] == 3900.0
    assert alfa["metrics"]["pe"] == 20.0
    assert alfa["metrics"]["gross_margin"] == 70.0
    assert alfa["metrics"]["operating_margin"] == 30.0
    assert alfa["metrics"]["revenue_growth"] == 25.0

    # Watchlist scope
    wl = screen_companies(repo, scope="watchlist")
    assert [row["ticker"] for row in wl["rows"]] == ["ALFA"]

    # Peer scope
    peers = screen_companies(repo, scope="peers", tickers=["BETA", "ALFA"])
    assert [row["ticker"] for row in peers["rows"]] == ["BETA", "ALFA"]

    # Numeric filter: P/E <= 15
    cheap = screen_companies(repo, filters=[parse_filter("pe:lte:15")])
    assert [row["ticker"] for row in cheap["rows"]] == ["BETA"]

    # High margin filter: gross_margin >= 50
    high_margin = screen_companies(repo, filters=[FilterRule("gross_margin", "gte", 50.0)])
    assert [row["ticker"] for row in high_margin["rows"]] == ["ALFA"]

    # Text query matches industry
    software = screen_companies(repo, query="soft")
    assert [row["ticker"] for row in software["rows"]] == ["ALFA"]
    repo.close()


def test_screener_api_endpoint_supports_scopes_and_rejects_bad_filters(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from fundterm.app import create_app
    from fundterm.config import Identity

    app = create_app(tmp_path)
    app.state.config.save(Identity(name="Test User", email="test@example.com"))
    repo = Repository(tmp_path / "fundterm.duckdb")
    _seed_company(
        repo,
        cik="0000000001",
        ticker="ALFA",
        name="Alfa Corp",
        industry="Software",
        revenue=1000.0,
        gross_profit=700.0,
        operating_income=300.0,
        net_income=200.0,
        eps_diluted=2.0,
        shares_diluted=100.0,
        price=40.0,
        equity=800.0,
        cash=200.0,
        debt=100.0,
        ocf=320.0,
        capex=70.0,
        prior_revenue=800.0,
    )
    repo.set_watchlist("ALFA", True)
    repo.close()

    with TestClient(app, base_url="http://127.0.0.1") as client:
        resp = client.get("/api/screener?scope=watchlist&filter=pe:lte:25")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_loaded"] == 1
        assert [row["ticker"] for row in body["rows"]] == ["ALFA"]

        bad = client.get("/api/screener?filter=unknown:lte:10")
        assert bad.status_code == 422
