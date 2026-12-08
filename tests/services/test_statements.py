from fundterm.services.charts import build_catalog
from fundterm.services.financials import financials


def statements(tags, namespace="us-gaap", currency="USD", sic=None):
    facts = {}
    for tag, value in tags.items():
        instant = tag in {
            "Assets",
            "AssetsCurrent",
            "CashAndCashEquivalentsAtCarryingValue",
            "FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss",
            "Deposits",
        }
        fact = {"end": "2025-12-31", "val": value, "filed": "2026-02-01", "accn": "annual"}
        if not instant:
            fact["start"] = "2025-01-01"
        facts[tag] = {"units": {currency: [fact]}}
    return financials({"facts": {namespace: facts}}, False, "1231", sic=sic)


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


def test_bank_template_shows_bank_rows_and_omits_gross_profit():
    result = statements(
        {
            "Revenues": 150,
            "GrossProfit": 120,
            "InterestIncomeExpenseNet": 90,
            "FeesAndCommissionsIncome": 30,
            "FeesAndCommissionsExpense": 4,
            "ProvisionForLoanLeaseAndOtherLosses": 12,
            "FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss": 270,
            "Deposits": 400,
        },
        sic="6021",
    )
    catalog = build_catalog({"ticker": "TEST", "sic": "6021"}, result, {}, [], {})
    rows = {item["metric"]: item["points"] for item in catalog["series"]}
    assert "gross_profit" not in rows
    for metric, value in {
        "net_interest_income": 90,
        "net_fee_income": 26,
        "credit_loss_provision": 12,
        "loans": 270,
        "deposits": 400,
    }.items():
        assert rows[metric]["annual"][-1]["value"] == value


def test_foreign_annual_with_only_cover_page_facts_needs_statement_recovery():
    from fundterm.providers.sec.instances import missing_filings

    filing = {"form": "20-F", "isXBRL": 1, "accessionNumber": "annual", "reportDate": "2025-12-31"}
    facts = {
        "facts": {
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "units": {"shares": [{"accn": "annual", "end": "2026-03-31"}]}
                }
            }
        }
    }
    assert missing_filings(facts, [filing]) == [filing]


def test_foreign_statement_formulas_keep_the_ifrs_reporting_currency():
    result = statements(
        {
            "Revenue": 100,
            "CostOfSales": 40,
            "ProfitLossFromOperatingActivities": 35,
            "CashFlowsFromUsedInOperatingActivities": 27,
            "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities": 7,
        },
        namespace="ifrs-full",
        currency="EUR",
    )
    rows = {row["metric"]: row for row in result["values"]}
    assert rows["revenue"]["namespace"] == "ifrs-full"
    assert rows["gross_profit"]["value"] == 60
    assert rows["fcf"]["value"] == 20
    assert {row["unit"] for row in rows.values()} == {"EUR"}


def test_combined_selling_and_administration_counts_once_in_expense_total():
    result = statements(
        {
            "Revenues": 100,
            "CostOfRevenue": 40,
            "OperatingIncomeLoss": 30,
            "OperatingExpenses": 30,
            "SellingGeneralAndAdministrativeExpense": 20,
            "SellingAndMarketingExpense": 12,
            "GeneralAndAdministrativeExpense": 8,
            "ResearchAndDevelopmentExpense": 10,
        }
    )
    keys = {row["metric"] for row in result["values"]}
    assert "other_operating_expenses" not in keys
    assert "unallocated_operating_expenses" not in keys
