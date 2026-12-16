import pytest

from fundterm.services.ratios import CATALOG, RatioPeriods, calculate


def facts(end, period, values, start=None, **extra):
    return [
        {
            "metric": metric,
            "value": value,
            "end": end,
            "start": start,
            "period": period,
            "unit": "shares" if metric in {"diluted_shares", "shares_outstanding"} else "USD",
            "source": "SEC",
            "filed": end,
            "accessions": ["fixture"],
            "derived": extra.pop("derived", False),
            **extra,
        }
        for metric, value in values.items()
    ]


def test_catalog_calculates_all_operating_ratios():
    today = "2024-12-31"
    rows = facts(
        today,
        "annual",
        dict(
            revenue=200,
            cost_of_revenue=100,
            gross_profit=100,
            operating_income=40,
            net_income=24,
            eps_diluted=3,
            depreciation=10,
            operating_cash_flow=35,
            capital_expenditure=15,
            interest_expense=5,
            pretax_income=32,
            income_tax=8,
            dividends_paid=6,
            repurchases=8,
            diluted_shares=8,
            eps_basic=3.1,
            dividend_per_share=0.75,
            stock_based_compensation=2,
            research_and_development=7,
            selling_general_and_administrative=10,
        ),
        "2024-01-01",
    ) + facts(
        today,
        "instant",
        dict(
            equity=100,
            assets=250,
            debt=40,
            cash=10,
            short_investments=5,
            current_assets=80,
            current_liabilities=40,
            receivables=20,
            inventory=25,
            payables=15,
            property_plant_equipment=100,
            intangible_assets=15,
            goodwill=10,
            noncurrent_debt=30,
            liabilities=150,
            shares_outstanding=10,
        ),
    )
    for year, value in [(2023, 100), (2021, 25)]:
        rows += facts(
            f"{year}-12-31",
            "annual",
            dict(
                revenue=value,
                operating_income=value / 5,
                eps_diluted=value * 0.015,
                operating_cash_flow=value * 0.175,
                capital_expenditure=value * 0.075,
                diluted_shares=10,
            ),
            f"{year}-01-01",
        )
    expected = {
        "gross_margin": 50,
        "operating_margin": 20,
        "ebitda_margin": 25,
        "net_margin": 12,
        "fcf_margin": 10,
        "revenue_growth": 100,
        "operating_growth": 100,
        "eps_growth": 100,
        "fcf_growth": 100,
        "revenue_cagr": 100,
        "operating_cagr": 100,
        "eps_cagr": 100,
        "fcf_cagr": 100,
        "roe": 24,
        "roa": 9.6,
        "roic": 24,
        "net_debt_ebitda": 0.5,
        "debt_equity": 0.4,
        "interest_coverage": 8,
        "current_ratio": 2,
        "asset_turnover": 0.8,
        "dso": 36.5,
        "dio": 91.25,
        "dpo": 54.75,
        "diluted_shares": 8,
        "share_growth": -20,
        "payout_ratio": 25,
        "repurchases": 8,
        "dividend_per_share": 0.75,
        "pretax_margin": 16,
        "effective_tax_rate": 25,
        "ocf_revenue": 17.5,
        "ocf_net_income": 100 * 35 / 24,
        "fcf_ocf": 100 * 20 / 35,
        "fcf_net_income": 100 * 20 / 24,
        "fcf_ebitda": 40,
        "roce": 100 * 40 / 210,
        "return_tangible_assets": 100 * 24 / 225,
        "receivables_turnover": 10,
        "payables_turnover": 100 / 15,
        "cash_conversion_cycle": 73,
        "fixed_asset_turnover": 2,
        "capex_ocf": 100 * 15 / 35,
        "capex_revenue": 7.5,
        "capex_depreciation": 150,
        "total_debt": 40,
        "net_debt": 25,
        "quick_ratio": 0.875,
        "cash_ratio": 0.375,
        "debt_ratio": 16,
        "equity_multiplier": 2.5,
        "cash_flow_debt": 87.5,
        "long_term_debt_assets": 12,
        "intangibles_assets": 10,
        "goodwill_assets": 4,
        "debt_capital": 100 * 40 / 140,
        "revenue_per_share": 25,
        "eps_basic": 3.1,
        "eps_diluted": 3,
        "book_value_per_share": 10,
        "tangible_book_value_per_share": 7.5,
        "cash_per_share": 1,
        "ocf_per_share": 35 / 8,
        "fcf_per_share": 2.5,
        "capex_per_share": 15 / 8,
        "research_revenue": 3.5,
        "sga_revenue": 5,
        "sbc_revenue": 1,
    }
    periods = RatioPeriods(rows)
    assert {item.key for item in CATALOG} == expected.keys()
    for item in CATALOG:
        result = calculate(item, periods.inputs("annual", today), bank=False)
        assert result["value"] == pytest.approx(expected[item.key], abs=0.00005), item.key


def test_quarter_uses_ltm_for_turnover_and_propagates_derived_q4():
    rows = []
    end = "2024-12-31"
    for start, finish in zip(
        ["2024-01-01", "2024-04-01", "2024-07-01", "2024-10-01"],
        ["2024-03-31", "2024-06-30", "2024-09-30", end],
        strict=True,
    ):
        rows += facts(
            finish, "quarter", dict(revenue=25, gross_profit=10), start, derived=finish == end
        )
    rows += facts(end, "instant", dict(assets=50))
    periods = RatioPeriods(rows)
    for mode in ("quarter", "ltm"):
        values = periods.inputs(mode, end)
        turnover = calculate(next(i for i in CATALOG if i.key == "asset_turnover"), values)
        assert turnover["value"] == 2
        assert turnover["derived"]
    margin = next(i for i in CATALOG if i.key == "gross_margin")
    assert calculate(margin, periods.inputs("quarter", end))["value"] == 40
    assert calculate(margin, {}, bank=True)["reason"] == "Not applicable to banks"
    assert calculate(margin, {})["value"] is None


def test_missing_cost_input_has_english_label():
    from fundterm.services.ratios import input_name

    assert input_name("cost_of_revenue_run") == "Cost of Revenues"
    assert calculate(next(r for r in CATALOG if r.key == "gross_margin"), {})["reason"] == (
        "Missing input: Gross Profit"
    )


def test_total_intangibles_uses_single_reported_component():
    rows = facts(
        "2025-12-31", "instant", dict(assets=200, equity=100, goodwill=25, shares_outstanding=10)
    )
    periods = RatioPeriods(rows)
    inputs = periods.inputs("annual", "2025-12-31")
    tbv = calculate(next(r for r in CATALOG if r.key == "tangible_book_value_per_share"), inputs)
    assert tbv["value"] == pytest.approx(7.5)
