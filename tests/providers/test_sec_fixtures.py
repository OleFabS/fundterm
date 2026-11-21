import json
from pathlib import Path

import pytest

from fundterm.services.financials import financials

FIXTURES = Path(__file__).parents[1] / "fixtures" / "sec"


@pytest.mark.parametrize(
    ("ticker", "cik", "foreign", "unit"),
    [
        ("NFLX", 1065280, False, "USD"),
        ("AAPL", 320193, False, "USD"),
        ("ASML", 937966, True, "EUR"),
        ("NBIS", 1513845, True, "USD"),
    ],
)
def test_genuine_companyfacts(ticker, cik, foreign, unit):
    payload = json.loads((FIXTURES / f"{ticker}.json").read_text())
    assert payload["cik"] == cik
    rows = financials(payload, foreign)["values"]
    assert {row["metric"] for row in rows if row["unit"] == unit} >= {
        "assets",
        "revenue",
        "net_income",
    }
    if foreign:
        assert {row["period"] for row in rows} == {"annual", "instant"}
        annual_ends = {row["end"] for row in rows if row["period"] == "annual"}
        assets = {row["end"] for row in rows if row["metric"] == "assets"}
        assert assets
        assert assets <= annual_ends


def test_netflix_net_income_prefers_10k_over_rounded_proxy_value():
    payload = json.loads((FIXTURES / "NFLX.json").read_text())
    rows = financials(payload, False)["values"]
    assert [
        row["value"]
        for row in rows
        if row["metric"] == "net_income"
        and row["period"] == "annual"
        and row["fiscal_year"] == 2021
        and row["unit"] == "USD"
    ] == [5_116_228_000]


def test_netflix_derives_2025_quarters_across_filings():
    payload = json.loads((FIXTURES / "NFLX.json").read_text())
    rows = financials(payload, False)["values"]
    derived = {
        (row["metric"], row["fiscal_quarter"]): (row["value"], row["accessions"])
        for row in rows
        if row["fiscal_year"] == 2025 and row["unit"] == "USD" and row["derived"]
    }
    assert derived["operating_cash_flow", 2] == (
        2_423_258_000,
        ["0001065280-25-000323", "0001065280-25-000176"],
    )
    assert derived["operating_cash_flow", 3] == (
        2_825_174_000,
        ["0001065280-25-000406", "0001065280-25-000323"],
    )
    assert derived["operating_cash_flow", 4] == (
        2_111_642_000,
        ["0001065280-26-000034", "0001065280-25-000406"],
    )
    assert derived["revenue", 4] == (
        12_050_762_000,
        ["0001065280-26-000034", "0001065280-25-000406"],
    )
