from fastapi.testclient import TestClient

from fundterm.app import create_app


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

    async def ratios(*args):
        return {
            "quarter": [
                {
                    "key": "pe",
                    "name": "KGV",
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
    revenue = rows["Umsatz"]["points"]["quarter"][0]
    assert revenue["calendar_quarter"] == "2025-Q1"
    assert revenue["derived"] and revenue["source"] == "SEC"
    trips = rows["Trips"]["points"]["quarter"][0]
    assert trips["confirmed"] is False
    assert trips["document"] == "filing.htm"
    assert rows["KGV"]["points"]["quarter"][0]["source"] == "Yahoo"
