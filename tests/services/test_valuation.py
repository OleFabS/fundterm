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
    "current_assets": "AssetsCurrent",
    "receivables": "AccountsReceivableNetCurrent",
    "inventory": "InventoryNet",
    "prepaid": "PrepaidExpenseAndOtherAssetsCurrent",
    "other_detail": "OtherAssetsCurrent",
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
    assert val.cell("pe", "2024-04-14")["reason"] == "Negative earnings"
    assert val.cell("ev_ebitda", "2024-04-14")["reason"] == "Not applicable to banks"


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
        "ADR ratio unavailable"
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


def cash_only_fixture(reconciles=True):
    raw = fixture()
    # Replace the tagged investments with a balance sheet whose reported
    # current-asset components are cash, receivables, inventory and the
    # prepaid aggregate. The smaller other-assets detail must not be added.
    del raw["facts"]["us-gaap"]["ShortTermInvestments"]
    prepaid = 35 if reconciles else 30
    filing(
        raw,
        None,
        "2023-12-31",
        "2024-02-01",
        cash=10,
        current_assets=95,
        receivables=20,
        inventory=30,
        prepaid=prepaid,
        other_detail=5,
    )
    return raw


def test_cash_only_current_assets_restore_enterprise_value():
    val = Valuation(FiledFundamentals(cash_only_fixture(), "1231"), market("2024-04-14"), {})
    values, _ = val.inputs("2024-04-14")
    assert values["cash_and_investments"]["value"] == 10
    assert values["cash_and_investments"]["derived"]
    assert "reconcile" in values["cash_and_investments"]["formula"]
    assert values["enterprise_value"]["value"] == 270
    assert val.cell("ev_sales", "2024-04-14")["value"] == pytest.approx(270 / 200)
    assert val.cell("ev_ebitda", "2024-04-14")["value"] == pytest.approx(270 / 50)
    assert val.series("ev_sales")[0]["value"] == pytest.approx(270 / 200)


def test_sparse_balance_sheet_keeps_enterprise_value_missing():
    val = Valuation(
        FiledFundamentals(cash_only_fixture(reconciles=False), "1231"),
        market("2024-04-14"),
        {},
    )
    values, _ = val.inputs("2024-04-14")
    assert "cash_and_investments" not in values
    assert val.cell("enterprise_value", "2024-04-14")["value"] is None
    assert val.cell("ev_sales", "2024-04-14")["reason"] == "Missing input: Enterprise Value"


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


def test_foreign_yahoo_quarters_switch_on_publication_without_mixing_periods():
    raw = fixture("TWD")
    dates = ("2023-12-31", "2024-03-31", "2024-06-30", "2024-09-30")
    releases = ("2024-02-01", "2024-04-15", "2024-08-29", "2024-10-15")
    rows = []
    for end, filed in zip(dates, releases, strict=True):
        flow = {
            "period": "quarter",
            "filed": filed,
            "end": end,
            "source": "Yahoo",
            "unit": "TWD",
        }
        rows.extend(
            {"metric": metric, "value": value, **flow}
            for metric, value in {
                "revenue": 100,
                "operating_income": 25,
                "depreciation": 5,
                "operating_cash_flow": 18,
                "capital_expenditure": 8,
            }.items()
        )
        rows.append(
            {
                **flow,
                "metric": "eps_diluted",
                "value": 2,
                "unit": "USD/shares",
                "share_basis": "listed",
            }
        )
        rows.extend(
            {**flow, "period": "instant", "metric": metric, "value": value}
            for metric, value in {
                "equity": 200,
                "debt": 50,
                "cash_and_investments": 15,
            }.items()
        )

    before, after = "2024-10-14", "2024-10-15"
    quotes = market(before, after, price=48)
    fx = market(*dates, before, after, price=30, currency="TWD")
    for observation in fx["points"][:4]:
        observation["value"] = 25
    val = Valuation(
        FiledFundamentals(raw, "1231"),
        quotes,
        fx,
        [SecurityRatio("2024-02-01", 5, "20-F")],
        foreign=True,
        quarter_rows=rows,
    )
    assert val.cell("pe", before)["value"] is None
    assert val.cell("pe", after)["value"] == pytest.approx(6)
    assert val.cell("pe", after)["basis_end"] == "2024-09-30"
    assert val.cell("ev_ebitda", after)["value"] == pytest.approx((48 * 30 / 5 * 8 + 50 - 15) / 120)
    assert val.cell("ev_sales", after)["value"] == pytest.approx((48 * 30 / 5 * 8 + 50 - 15) / 400)
    assert val.cell("fcf_yield", after)["value"] == pytest.approx(40 / (48 * 30 / 5 * 8) * 100)
    assert val.cell("price_book", after)["value"] == pytest.approx(48 * 30 / 5 * 8 / 200)
    assert val.cell("pe", after)["inputs"][1]["source"].startswith("Yahoo")


def test_same_currency_ordinary_listing_omits_unit_conversion_and_reports_basis():
    day = "2024-05-01"
    val = Valuation(FiledFundamentals(fixture(), "1231"), market(day), {})
    cell = val.cell("pe", day)
    assert cell["basis_end"] == "2024-03-31"
    assert cell["inputs"][0]["source"] == "Yahoo"
    assert not cell["inputs"][0].get("components")


def test_dimensioned_share_classes_are_summed_by_filing():
    from fundterm.providers.sec.instances import merge_instance, parse_instance

    raw = fixture()
    xml = """<xbrl xmlns="http://www.xbrl.org/2003/instance"
        xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
        xmlns:dei="http://xbrl.sec.gov/dei/2024">
      <context id="A"><entity><segment>
        <xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis"
          >co:ClassA</xbrldi:explicitMember></segment></entity>
        <period><instant>2024-04-04</instant></period></context>
      <context id="B"><entity><segment>
        <xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis"
          >co:ClassB</xbrldi:explicitMember></segment></entity>
        <period><instant>2024-04-04</instant></period></context>
      <unit id="shares"><measure>shares</measure></unit>
      <dei:EntityCommonStockSharesOutstanding contextRef="A" unitRef="shares"
        >7</dei:EntityCommonStockSharesOutstanding>
      <dei:EntityCommonStockSharesOutstanding contextRef="B" unitRef="shares"
        >3</dei:EntityCommonStockSharesOutstanding>
    </xbrl>"""
    merge_instance(
        raw,
        parse_instance(
            xml,
            {
                "accessionNumber": "1",
                "form": "10-Q",
                "filingDate": "2024-04-15",
            },
        ),
    )
    val = Valuation(FiledFundamentals(raw, "1231"), market("2024-04-14", "2024-04-15"), {})
    assert val.inputs("2024-04-14")[0]["market_cap"]["value"] == 240
    shares = val.inputs("2024-04-15")[0]["shares_outstanding"]
    assert shares["value"] == 10
    assert [fact["value"] for fact in shares["components"]] == [7, 3]
    assert val.inputs("2024-04-15")[0]["market_cap"]["value"] == 300


def test_market_cap_falls_back_to_weighted_diluted_shares():
    raw = fixture()
    del raw["facts"]["us-gaap"]["CommonStockSharesOutstanding"]
    raw["facts"]["us-gaap"]["WeightedAverageNumberOfDilutedSharesOutstanding"] = {
        "units": {
            "shares": [
                {
                    "start": "2023-01-01",
                    "end": "2023-12-31",
                    "filed": "2024-02-01",
                    "form": "10-K",
                    "val": 9,
                }
            ]
        },
    }
    val = Valuation(FiledFundamentals(raw, "1231"), market("2024-04-14"), {})
    values, _ = val.inputs("2024-04-14")
    assert values["market_cap"]["value"] == 270
    assert values["shares_outstanding"]["derived"]


def test_period_valuation_uses_fiscal_eps_and_daily_keeps_the_filing_cutoff():
    from fundterm.services.company_ratios import ratio_rows, reporting_periods

    raw = fixture()
    filing(raw, "2022-01-01", "2022-12-31", "2023-02-01", eps=2)
    day = "2023-12-31"
    val = Valuation(FiledFundamentals(raw, "1231"), market(day), {})
    periods = reporting_periods(val, "2024-06-01")
    rows = {row["key"]: row for row in ratio_rows(periods, val, "annual", [day])}
    pe = rows["pe"]["cells"][0]
    assert pe["value"] == 10
    assert pe["basis_end"] == day
    assert "fiscal period" in pe["convention"]
    assert val.series("pe", day)[0]["value"] == 15


def test_period_valuation_rebases_eps_retroactively_reported_after_a_split():
    from fundterm.services.company_ratios import ratio_rows, reporting_periods

    raw = fixture()
    end = "2023-12-31"
    # The annual filing follows a split, so fiscal EPS was reported per post-split share.
    filing(raw, "2023-01-01", end, "2024-02-02", eps=0.3)
    quotes = market(end, price=3)
    quotes["splits"] = [{"time": "2024-01-10", "value": 10}]
    val = Valuation(FiledFundamentals(raw, "1231"), quotes, {})
    rows = ratio_rows(reporting_periods(val, "2024-06-01"), val, "annual", [end])
    assert next(row for row in rows if row["key"] == "pe")["cells"][0]["value"] == pytest.approx(10)
