from fundterm.services.charts import build_catalog
from fundterm.services.financials import financials
from fundterm.services.statement_values import derive_statement_values


def statements(tags, namespace="us-gaap", currency="USD", sic=None):
    facts = {}
    for tag, value in tags.items():
        instant = tag in {
            "Assets",
            "AssetsCurrent",
            "CashAndCashEquivalentsAtCarryingValue",
            "CashAndDueFromBanks",
            "LongTermDebtAndCapitalLeaseObligations",
            "AccountsReceivableNetCurrent",
            "InventoryNet",
            "PrepaidExpenseAndOtherAssetsCurrent",
            "OtherAssetsCurrent",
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


def fact(value, unit="USD", end="2026-09-30", derived=False):
    return {
        "value": value,
        "unit": unit,
        "end": end,
        "filed": "2026-11-12",
        "derived": derived,
        "source": "SEC",
    }


def reconciled_balance(**overrides):
    values = {
        "cash": fact(100),
        "receivables": fact(200),
        "inventory": fact(300),
        "other_current_assets": fact(400),
        "current_assets": fact(1000),
    }
    values.update(overrides)
    return values


def test_cash_only_when_reported_current_assets_reconcile():
    values = derive_statement_values(reconciled_balance())
    cash_and = values["cash_and_investments"]
    assert cash_and["value"] == 100
    assert cash_and["derived"]
    assert "reconcile" in cash_and["formula"]
    assert cash_and["components"][0] is values["cash"]
    assert values["current_assets"] in cash_and["components"]


def test_cash_only_requires_a_reconciling_balance_sheet():
    sparse = derive_statement_values({"cash": fact(100), "current_assets": fact(1000)})
    assert "cash_and_investments" not in sparse
    short = derive_statement_values(reconciled_balance(inventory=fact(200)))
    assert "cash_and_investments" not in short
    mismatched_date = derive_statement_values(
        reconciled_balance(inventory=fact(300, end="2026-06-30"))
    )
    assert "cash_and_investments" not in mismatched_date
    mismatched_unit = derive_statement_values(reconciled_balance(inventory=fact(300, unit="EUR")))
    assert "cash_and_investments" not in mismatched_unit
    remainder = derive_statement_values(
        reconciled_balance(other_current_assets=fact(400, derived=True))
    )
    assert "cash_and_investments" not in remainder


def test_known_investments_take_precedence_over_cash_only():
    values = derive_statement_values(
        reconciled_balance(short_investments=fact(50), current_assets=fact(1050))
    )
    assert values["cash_and_investments"]["value"] == 150
    reported = derive_statement_values(
        reconciled_balance(
            short_investments=fact(50),
            cash_and_investments=fact(140),
            current_assets=fact(1050),
        )
    )
    assert reported["cash_and_investments"]["value"] == 140
    assert not reported["cash_and_investments"]["derived"]


def test_prepaid_aggregate_replaces_its_other_current_assets_detail():
    result = statements(
        {
            "AssetsCurrent": 100,
            "CashAndCashEquivalentsAtCarryingValue": 25,
            "AccountsReceivableNetCurrent": 20,
            "InventoryNet": 10,
            "PrepaidExpenseAndOtherAssetsCurrent": 45,
            "OtherAssetsCurrent": 5,
        }
    )
    rows = {row["metric"]: row for row in result["values"]}
    assert rows["other_current_assets"]["value"] == 45
    assert rows["other_current_assets"]["tag"] == "PrepaidExpenseAndOtherAssetsCurrent"
    assert not rows["other_current_assets"]["derived"]


def test_liabilities_derived_from_accounting_identity():
    values = derive_statement_values(
        {
            "liabilities_and_equity": fact(500),
            "equity": {**fact(200), "tag": "StockholdersEquity"},
        }
    )
    assert values["liabilities"]["value"] == 300
    assert values["liabilities"]["derived"]

    with_nci = derive_statement_values(
        {
            "liabilities_and_equity": fact(500),
            "equity": {**fact(200), "tag": "StockholdersEquity"},
            "noncontrolling_interest": fact(20),
        }
    )
    assert with_nci["liabilities"]["value"] == 280

    with_combined_equity = derive_statement_values(
        {
            "liabilities_and_equity": fact(500),
            "equity": {
                **fact(220),
                "tag": "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
            },
            "noncontrolling_interest": fact(20),
        }
    )
    assert with_combined_equity["liabilities"]["value"] == 280


def test_bank_cash_due_from_banks_and_capital_lease_debt_tags():
    bank = statements({"CashAndDueFromBanks": 21_259}, sic="6021")
    bank_rows = {row["metric"]: row for row in bank["values"]}
    assert bank_rows["cash"]["value"] == 21_259

    corp = statements({"LongTermDebtAndCapitalLeaseObligations": 450})
    corp_rows = {row["metric"]: row for row in corp["values"]}
    assert corp_rows["noncurrent_debt"]["value"] == 450
