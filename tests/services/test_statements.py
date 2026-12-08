from fundterm.services.charts import build_catalog
from fundterm.services.financials import financials


def statements(tags, namespace="us-gaap", currency="USD"):
    facts = {}
    for tag, value in tags.items():
        instant = tag in {"Assets", "AssetsCurrent", "CashAndCashEquivalentsAtCarryingValue"}
        fact = {"end": "2025-12-31", "val": value, "filed": "2026-02-01", "accn": "annual"}
        if not instant:
            fact["start"] = "2025-01-01"
        facts[tag] = {"units": {currency: [fact]}}
    return financials({"facts": {namespace: facts}}, False, "1231")


def test_statement_formulas_and_chart_order():
    pretax = "IncomeLossFromContinuingOperationsBeforeIncomeTaxes" + (
        "ExtraordinaryItemsNoncontrollingInterest"
    )
    result = statements(
        {
            "Revenues": 100,
            "CostOfRevenue": 40,
            "ResearchAndDevelopmentExpense": 12,
            "SellingAndMarketingExpense": 6,
            "GeneralAndAdministrativeExpense": 8,
            "OperatingIncomeLoss": 34,
            "DepreciationDepletionAndAmortization": 3,
            pretax: 30,
            "IncomeTaxExpenseBenefit": 5,
            "NetIncomeLoss": 25,
            "EarningsPerShareBasic": 2,
            "NetCashProvidedByUsedInOperatingActivities": 27,
            "PaymentsToAcquirePropertyPlantAndEquipment": 7,
        }
    )
    by_metric = {row["metric"]: row for row in result["values"]}
    for metric, expected in {"gross_profit": 60, "ebitda": 37, "fcf": 20}.items():
        assert by_metric[metric]["value"] == expected
        assert by_metric[metric]["derived"]
        assert by_metric[metric]["derivation"]["formula"]
        assert by_metric[metric]["accessions"] == ["annual"]

    catalog = build_catalog({"ticker": "TEST"}, result, {}, [], {})
    income = [item for item in catalog["series"] if item.get("statement") == "income"]
    expected_order = [
        "revenue",
        "cost_of_revenue",
        "gross_profit",
        "research_and_development",
        "sales_and_marketing",
        "general_and_administrative",
        "operating_income",
        "pretax_income",
        "income_tax",
        "net_income",
        "eps_basic",
    ]
    assert [item["metric"] for item in income if item["metric"] in expected_order] == expected_order
    assert next(row for row in income if row["metric"] == "gross_profit")["total"]


def test_current_assets_remainder_and_reported_gross_profit():
    result = statements(
        {
            "Revenues": 100,
            "CostOfRevenue": 40,
            "GrossProfit": 59,
            "Assets": 200,
            "AssetsCurrent": 100,
            "CashAndCashEquivalentsAtCarryingValue": 25,
        }
    )
    rows = {row["metric"]: row for row in result["values"]}
    assert rows["gross_profit"]["value"] == 59
    assert not rows["gross_profit"]["derived"]
    assert rows["other_current_assets"]["value"] == 75
    assert rows["other_current_assets"]["derived"]
