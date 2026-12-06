import pytest

from fundterm.services.valuation import FiledFundamentals, SecurityRatio, Valuation, security_ratio

TAGS = {
    "revenue": "Revenues",
    "eps": "EarningsPerShareDiluted",
    "net_income": "NetIncomeLoss",
    "operating_income": "OperatingIncomeLoss",
    "depreciation": "DepreciationDepletionAndAmortization",
    "cash_flow": "NetCashProvidedByUsedInOperatingActivities",
    "capex": "PaymentsToAcquirePropertyPlantAndEquipment",
    "debt": "DebtCurrentAndNoncurrent",
    "cash": "CashAndCashEquivalentsAtCarryingValue",
    "investments": "ShortTermInvestments",
    "equity": "StockholdersEquity",
    "shares": "CommonStockSharesOutstanding",
}


def filing(payload, start, end, filed, currency="USD", **values):
    form = "10-K" if start and start.endswith("01-01") and end.endswith("12-31") else "10-Q"
    for metric, value in values.items():
        unit = {"shares": "shares", "eps": f"{currency}/shares"}.get(metric, currency)
        item = {"end": end, "filed": filed, "accn": filed, "form": form, "val": value}
        if start:
            item["start"] = start
        units = payload["facts"]["us-gaap"].setdefault(TAGS[metric], {"units": {}})["units"]
        units.setdefault(unit, []).append(item)


def market(*dates, price=30, currency="USD", dividend=0.5):
    return {
        "currency": currency,
        "points": [{"time": day, "value": price} for day in dates],
        "dividends": [{"time": "2023-08-01", "value": dividend}],
        "splits": [],
    }


def fixture(currency="USD"):
    payload = {"facts": {"us-gaap": {}}}
    filing(
        payload,
        "2023-01-01",
        "2023-12-31",
        "2024-02-01",
        currency,
        revenue=200,
        eps=3,
        net_income=24,
        operating_income=40,
        depreciation=10,
        cash_flow=35,
        capex=15,
    )
    filing(
        payload,
        None,
        "2023-12-31",
        "2024-02-01",
        currency,
        debt=40,
        cash=10,
        investments=5,
        equity=100,
        shares=8,
    )
    filing(payload, "2023-01-01", "2023-03-31", "2023-04-15", currency, eps=0.5)
    filing(payload, "2024-01-01", "2024-03-31", "2024-04-15", currency, eps=1.5)
    filing(payload, "2024-01-01", "2024-03-31", "2024-05-01", currency, eps=2.5)
    return payload


def test_point_in_time_uses_filing_day_and_restates_only_after_publication():
    source = FiledFundamentals(fixture(), "1231")
    quotes = market("2023-06-30", "2024-04-14", "2024-04-15", "2024-05-01")
    val = Valuation(source, quotes, {})
    assert [row["value"] for row in val.series("pe")] == [None, 10, 7.5, 6]
    assert val.cell("pe", "2024-03-31")["value"] is None
    expected = {
        "ev_ebitda": 5.3,
        "ev_sales": 1.325,
        "price_sales": 1.2,
        "price_book": 2.4,
        "fcf_yield": 100 / 12,
        "dividend_yield": 100 / 60,
    }
    for key, value in expected.items():
        assert val.cell(key, "2024-04-14")["value"] == pytest.approx(value, abs=0.00005)


def test_negative_earnings_and_bank_ev_are_unavailable():
    raw = fixture()
    filing(raw, "2023-01-01", "2023-12-31", "2024-03-10", eps=-3)
    source = FiledFundamentals(raw, "1231")
    val = Valuation(source, market("2024-04-14"), {}, bank=True)
    assert val.cell("pe", "2024-04-14")["value"] is None
    assert val.cell("pe", "2024-04-14")["reason"] == "negativer Gewinn"
    assert val.cell("ev_ebitda", "2024-04-14")["reason"] == "für Banken nicht anwendbar"


def test_foreign_multiples_use_ads_and_fx_with_provenance():
    source = FiledFundamentals(fixture("TWD"), "1231")
    day = "2024-04-14"
    fx = market("2024-04-12", price=30, currency="TWD")
    val = Valuation(source, market(day), fx, [SecurityRatio("2024-02-01", 5, "20-F")], foreign=True)
    cell = val.cell("pe", day)
    assert cell["value"] == 60
    assert val.cell("ev_sales", day)["value"] == pytest.approx(7.325)
    priced = next(item for item in cell["inputs"] if item["key"] == "share_price")
    assert [item["value"] for item in priced["components"]] == [30, 30, 5]
    assert Valuation(source, market(day), fx, foreign=True).cell("pe", day)["reason"] == (
        "ADR-Verhältnis nicht belegt"
    )


def test_registrations_only_accept_explicit_ratios_or_direct_listing():
    assert security_ratio("<p>each ADS represents five (5) common shares</p>", "TSM") == 5
    assert security_ratio("<p>each ADS represents five (4) common shares</p>", "TSM") is None
    assert (
        security_ratio(
            "<p>each ADS represents 5 common shares</p><p>each ADS represents 2 common shares</p>",
            "TSM",
        )
        is None
    )
    assert (
        security_ratio(
            "<table><td>Registered Ordinary Shares</td><td>ASML</td>"
            "<td>Nasdaq Stock Market</td></table>",
            "ASML",
        )
        == 1
    )
    assert (
        security_ratio("<p>American Depositary Shares representing Common Shares</p>", "TSM")
        is None
    )


def test_yahoo_split_adjusted_history_is_converted_to_trading_day_basis():
    day = "2024-04-14"
    quotes = market(day, price=3)
    quotes["splits"] = [{"time": "2024-06-01", "value": 10}]
    val = Valuation(FiledFundamentals(fixture(), "1231"), quotes, {})
    assert val.cell("pe", day)["value"] == 10
    assert val.cell("price_sales", day)["value"] == 1.2


def test_split_between_filing_and_close_rebases_disclosed_eps_and_shares():
    day = "2024-06-02"
    quotes = market(day, price=3)
    quotes["splits"] = [{"time": "2024-06-01", "value": 10}]
    val = Valuation(FiledFundamentals(fixture(), "1231"), quotes, {})
    assert val.cell("pe", day)["value"] == pytest.approx(6)
    assert val.cell("price_sales", day)["value"] == pytest.approx(1.2)


def test_direct_listing_ignores_hidden_ixbrl_metadata_before_the_cover():
    html = (
        "<ix:header><ix:hidden>" + "x " * 20_000 + "</ix:hidden></ix:header><table><tr>"
        "<td>Title of each class</td><td>Trading Symbol</td><td>Name of each exchange</td>"
        "</tr><tr><td>Ordinary Shares</td><td>ASML</td><td>Nasdaq Stock Market LLC</td>"
        "</tr></table>"
    )
    assert security_ratio(html, "ASML") == 1
