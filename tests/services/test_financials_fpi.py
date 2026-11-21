import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from fundterm.providers.yahoo.financials import quarterly
from fundterm.services.financials import financials, with_quarterly


def test_quarterly_values_keep_sec_annual_values():
    fixture = Path(__file__).parents[1] / "fixtures/yahoo/market.json"
    income = pd.DataFrame(json.loads(fixture.read_text())["quarterly"])
    income.columns = pd.to_datetime(income.columns)
    stock = SimpleNamespace(
        get_info=lambda: {"financialCurrency": "USD"},
        quarterly_income_stmt=income,
        quarterly_balance_sheet=pd.DataFrame(),
        quarterly_cashflow=pd.DataFrame(),
    )
    sec = financials(
        {
            "facts": {
                "us-gaap": {
                    "Revenues": {
                        "units": {
                            "USD": [
                                {
                                    "start": "2024-01-01",
                                    "end": "2024-12-31",
                                    "val": 100,
                                    "form": "20-F",
                                    "accn": "0000000000-25-000001",
                                }
                            ]
                        }
                    }
                }
            },
        },
        True,
    )

    merged = with_quarterly(sec, {"values": quarterly(stock), "stale": False})
    assert [row for row in merged["values"] if row["period"] == "annual"] == sec["values"]
    assert len(sec["values"]) == 1
    quarters = [row for row in merged["values"] if row["period"] == "quarter"]
    assert [(row["fiscal_year"], row["fiscal_quarter"], row["value"]) for row in quarters] == [
        (2024, 4, 44),
        (2025, 1, 55),
    ]
    assert all(row["source"] == "Yahoo" for row in quarters)
