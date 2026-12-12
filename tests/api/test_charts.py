from fastapi.testclient import TestClient

from fundterm.app import create_app
from fundterm.providers.sec.client import SecError


def test_chart_catalog_uses_all_existing_sources(tmp_path, monkeypatch):
    end = "2025-01-26"
    fact = {
        "metric": "revenue",
        "unit": "USD",
        "end": end,
        "period": "quarter",
        "value": 20,
        "derived": True,
        "source": "SEC",
    }
    issuer = {"ticker": "NVDA", "cik": "123", "fiscal_year_end": "0126", "financials": {}}

    async def financials(*args):
        return {"values": [fact], "ltm": None}

    async def segments(*args):
        return {
            "blocks": [
                {
                    "title": "Umsatz nach Region",
                    "axis": "Region",
                    "total": {
                        "label": "Summe",
                        "values": [fact],
                    },
                    "rows": [{"label": "Asien", "parent": None, "values": [fact]}],
                }
            ]
        }

    async def kpis(*args):
        return [
            {
                "name": "Trips",
                "period": end,
                "unit": "count",
                "value": 30,
                "status": "unbestaetigt",
                "document": "filing.htm",
                "quote": "30 trips",
            }
        ]

    async def entries(*args):
        return [{"name": "Bookings", "unit": "USD"}]

    async def ratios(*args):
        return {
            "quarter": [
                {
                    "key": "pe",
                    "name": "P/E",
                    "unit": "×",
                    "cells": [
                        {"end": end, "value": 12, "inputs": [{"source": "Yahoo"}]},
                    ],
                }
            ]
        }, {}

    class Company:
        async def company(self, ticker):
            return issuer

        async def close(self):
            pass

    app = create_app(tmp_path)
    app.state.company_service = Company()
    monkeypatch.setattr(app.state.config, "read", lambda: object())
    for name, stub in (
        ("financial_data", financials),
        ("company_segments", segments),
        ("stored_kpi_values", kpis),
        ("stored_kpi_entries", entries),
        ("chart_ratio_rows", ratios),
    ):
        monkeypatch.setattr(f"fundterm.api.charts.{name}", stub, raising=False)

    with TestClient(app, base_url="http://localhost") as client:
        response = client.get("/api/company/NVDA/chart-series")
    assert response.status_code == 200
    payload = response.json()
    assert payload["fiscal_year_end"] == "0126"
    rows = {row["name"]: row for row in payload["series"]}
    assert {row["kind"] for row in rows.values()} == {"financial", "segment", "kpi", "ratio"}
    revenue = rows["Total Revenues"]["points"]["quarter"][0]
    assert revenue["calendar_quarter"] == "2025-Q1"
    assert revenue["derived"] and revenue["source"] == "SEC"
    assert rows["Bookings"]["points"]["quarter"] == []
    trips = rows["Trips"]["points"]["quarter"][0]
    assert trips["confirmed"] is False
    assert trips["document"] == "filing.htm"
    assert rows["P/E"]["points"]["quarter"][0]["source"] == "Yahoo"

    async def segment_outage(*args):
        raise SecError("Test-Ausfall", 503)

    monkeypatch.setattr("fundterm.api.charts.company_segments", segment_outage)
    with TestClient(app, base_url="http://localhost") as client:
        partial = client.get("/api/company/NVDA/chart-series")
    assert partial.status_code == 200
    assert partial.json()["warnings"] == ["Segments temporarily unavailable."]
    assert {row["kind"] for row in partial.json()["series"]} == {"financial", "kpi", "ratio"}

    async def unavailable(*args):
        raise RuntimeError("internal detail")

    monkeypatch.setattr("fundterm.api.charts.company_segments", unavailable)
    monkeypatch.setattr("fundterm.api.charts.chart_ratio_rows", unavailable)
    monkeypatch.setattr("fundterm.api.charts.stored_kpi_values", unavailable)
    with TestClient(app, base_url="http://localhost") as client:
        partial = client.get("/api/company/NVDA/chart-series")
    assert partial.status_code == 200
    assert {row["name"] for row in partial.json()["series"]} == {"Total Revenues", "Bookings"}
    assert len(partial.json()["warnings"]) == 3
    assert "internal detail" not in partial.text

    monkeypatch.setattr("fundterm.api.charts.financial_data", unavailable)
    with TestClient(app, base_url="http://localhost", raise_server_exceptions=False) as client:
        assert client.get("/api/company/NVDA/chart-series").status_code == 500


def test_templates_survive_restart_and_validate_limits(tmp_path, monkeypatch):
    from fundterm.db.repo import Repository
    from fundterm.providers.sec.client import SecClient
    from fundterm.services.company import CompanyService

    document = {
        "name": "Wachstum",
        "setup": {
            "tickers": ["NFLX", "META"],
            "cadence": "quarter",
            "start": "2024-01-01",
            "end": "",
            "title": "Quartale",
            "selections": [
                {
                    "id": "financial:revenue:USD",
                    "label": "Umsatz",
                    "transform": "growth",
                    "style": "bar",
                    "stack": False,
                    "companies": {
                        "NFLX": {
                            "style": "stack",
                            "ownAxis": True,
                            "inverse": True,
                            "guides": ["mean"],
                        },
                        "META": {"removed": True},
                    },
                }
            ],
        },
    }

    def configured_app():
        app = create_app(tmp_path)
        monkeypatch.setattr(app.state.config, "read", lambda: object())
        app.state.company_service = CompanyService(
            Repository(tmp_path / "test.duckdb"), SecClient(lambda: None)
        )
        return app

    with TestClient(configured_app(), base_url="http://localhost") as client:
        assert client.get("/api/chart-templates").json() == []
        assert client.post("/api/chart-templates", json=document).status_code == 200
        duplicate = {**document, "setup": {**document["setup"], "tickers": ["NFLX"] * 6}}
        assert client.post("/api/chart-templates", json=duplicate).status_code == 422
    with TestClient(configured_app(), base_url="http://localhost") as client:
        assert client.get("/api/chart-templates").json() == [document]


def test_stored_kpi_evidence_includes_document_url_and_extraction_period(tmp_path):
    from fundterm.db.repo import Repository
    from fundterm.kpi.extract import JOB_PROMPT_VERSION

    repo = Repository(tmp_path / "test.duckdb")
    try:
        repo.put(
            "kpi_document",
            "123:abc",
            {
                "url": "https://www.sec.gov/example.htm",
                "period": "2025-Q1",
                "period_end": "2025-03-29",
            },
            "SEC",
        )
        repo.save_kpi(
            "123",
            "Take Rate",
            "2025-Q1",
            0.1,
            "%",
            "bestaetigt",
            "abc",
            "10%",
            0,
            3,
            "fixture",
            JOB_PROMPT_VERSION,
        )
        [value] = repo.kpi_values("123")
        assert value["document_url"] == "https://www.sec.gov/example.htm"
        assert value["period_end"] == "2025-03-29"
    finally:
        repo.close()


def test_segment_blocks_with_the_same_title_remain_separate():
    from fundterm.services.charts import build_catalog

    def block(axis, value):
        point = {"end": "2025-03-31", "unit": "USD", "period": "quarter", "value": value}
        return {
            "tag": "Revenue",
            "axis": axis,
            "title": "Umsatz nach Region",
            "rows": [{"label": "Asien", "parent": None, "values": [point]}],
            "total": {"label": "Gesamt", "values": []},
        }

    catalog = build_catalog(
        {"ticker": "NFLX"},
        {"values": []},
        {"blocks": [block("RegionAxis", 20), block("CountryAxis", 30)]},
        [],
        {},
    )
    assert len({row["id"] for row in catalog["series"]}) == 2
    assert len({row["group_key"] for row in catalog["series"]}) == 2
    assert [row["points"]["quarter"][0]["value"] for row in catalog["series"]] == [20, 30]


def test_invalid_optional_points_do_not_hide_healthy_rows():
    from fundterm.services.charts import build_catalog

    catalog = build_catalog(
        {"ticker": "META"},
        {"values": []},
        {"blocks": []},
        [
            {"name": "Bad", "period": "invalid", "status": "bestaetigt", "value": 2},
            {"name": "Good", "period": "2025-03-31", "status": "bestaetigt", "value": 3},
        ],
        {},
    )
    good = next(row for row in catalog["series"] if row["name"] == "Good")
    assert good["points"]["quarter"][0]["value"] == 3
    assert good["unit"] == ""
    assert len(catalog["warnings"]) == 1


def test_build_catalog_appends_future_analyst_estimates_without_overwriting_reported():
    from fundterm.services.charts import build_catalog

    reported = [
        {
            "metric": "revenue",
            "statement": "income",
            "period": "annual",
            "fiscal_year": 2025,
            "fiscal_quarter": None,
            "fiscal_year_end": "2025-12-31",
            "start": "2025-01-01",
            "end": "2025-12-31",
            "filed": "2026-02-01",
            "unit": "USD",
            "value": 100.0,
            "source": "SEC",
            "accessions": ["0001"],
            "derived": False,
        },
        {
            "metric": "eps_diluted",
            "statement": "income",
            "period": "annual",
            "fiscal_year": 2025,
            "fiscal_quarter": None,
            "fiscal_year_end": "2025-12-31",
            "start": "2025-01-01",
            "end": "2025-12-31",
            "filed": "2026-02-01",
            "unit": "USD/shares",
            "value": 2.0,
            "source": "SEC",
            "accessions": ["0001"],
            "derived": False,
        },
    ]
    estimates = {
        "date": "2026-04-01",
        "source": "Yahoo · earningsTrend",
        "revenue": [
            {"end": "2025-12-31", "value": 99.0, "unit": "USD", "analysts": 10},
            {
                "end": "2027-12-31",
                "value": 150.0,
                "unit": "USD",
                "analysts": 18,
                "low": 140.0,
                "high": 160.0,
            },
            {
                "end": "2026-12-31",
                "value": 125.0,
                "unit": "USD",
                "analysts": 22,
                "low": 120.0,
                "high": 130.0,
            },
        ],
        "eps": [
            {"end": "2026-12-31", "value": 2.5, "unit": "USD", "analysts": 20},
        ],
    }
    catalog = build_catalog(
        {"ticker": "ACME", "name": "Acme", "filings": []},
        {"values": reported},
        {"blocks": []},
        [],
        {},
        estimates=estimates,
    )
    revenue = next(row for row in catalog["series"] if row["id"] == "financial:revenue:USD")
    eps = next(row for row in catalog["series"] if row["id"] == "financial:eps_diluted:USD/shares")
    assert [point["end"] for point in revenue["points"]["annual"]] == [
        "2025-12-31",
        "2026-12-31",
        "2027-12-31",
    ]
    assert revenue["points"]["annual"][0]["value"] == 100.0
    assert not revenue["points"]["annual"][0].get("estimate")
    est_2026 = revenue["points"]["annual"][1]
    assert est_2026["estimate"] is True
    assert est_2026["analysts"] == 22
    assert est_2026["estimate_low"] == 120.0
    assert est_2026["estimate_high"] == 130.0
    assert est_2026["conversions"]["growth"]["value"] == 25.0
    assert eps["points"]["annual"][1]["end"] == "2026-12-31"
    assert eps["points"]["annual"][1]["estimate"] is True
    assert eps["points"]["annual"][1]["value"] == 2.5
