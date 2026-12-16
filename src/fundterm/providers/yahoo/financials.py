from typing import Any

from fundterm.providers.sec.concepts import BANK_CONCEPTS, CONCEPTS, SUPPORT_CONCEPTS
from fundterm.providers.yahoo.analysts import yahoo_number
from fundterm.providers.yahoo.prices import number

LABELS = {
    "revenue": "Total Revenue",
    "cost_of_revenue": "Cost Of Revenue",
    "gross_profit": "Gross Profit",
    "operating_income": "Operating Income",
    "net_income": "Net Income",
    "eps_basic": "Basic EPS",
    "eps_diluted": "Diluted EPS",
    "assets": "Total Assets",
    "current_assets": "Current Assets",
    "liabilities": "Total Liabilities Net Minority Interest",
    "current_liabilities": "Current Liabilities",
    "equity": "Stockholders Equity",
    "cash": "Cash And Cash Equivalents",
    "operating_cash_flow": "Operating Cash Flow",
    "investing_cash_flow": "Investing Cash Flow",
    "financing_cash_flow": "Financing Cash Flow",
    "capital_expenditure": "Capital Expenditure",
}


STATEMENT_LABELS = {
    "revenue": ("Operating Revenue",),
    "cost_of_revenue": ("Cost Of Revenue", "Cost Revenue"),
    "research_and_development": ("Research And Development",),
    "sales_and_marketing": ("Selling Marketing Expense",),
    "general_and_administrative": ("General And Administrative Expense",),
    "selling_general_and_administrative": ("Selling General Administration",),
    "other_operating_expenses": ("Other Operating Expenses",),
    "operating_expenses": ("Operating Expense",),
    "interest_income": ("Interest Income Non Operating",),
    "interest_expense": ("Interest Expense Non Operating", "Interest Expense"),
    "other_income": ("Other Non Operating Income Expenses",),
    "pretax_income": ("Pretax Income",),
    "income_tax": ("Tax Provision",),
    "shareholder_net_income": ("Net Income Common Stockholders",),
    "basic_shares": ("Basic Average Shares",),
    "diluted_shares": ("Diluted Average Shares",),
    "short_investments": ("Other Short Term Investments",),
    "receivables": ("Receivables", "Accounts Receivable"),
    "inventory": ("Inventory",),
    "other_current_assets": ("Other Current Assets",),
    "property_plant_equipment": ("Net PPE",),
    "goodwill": ("Goodwill",),
    "intangible_assets": ("Other Intangible Assets",),
    "long_term_investments": ("Investments And Advances",),
    "other_noncurrent_assets": ("Other Non Current Assets",),
    "payables": ("Accounts Payable",),
    "current_debt": ("Current Debt",),
    "deferred_revenue": ("Current Deferred Revenue",),
    "other_current_liabilities": ("Other Current Liabilities",),
    "noncurrent_debt": ("Long Term Debt",),
    "other_noncurrent_liabilities": ("Other Non Current Liabilities",),
    "noncontrolling_interest": ("Minority Interest",),
    "liabilities_and_equity": ("Total Assets",),
    "cashflow_net_income": ("Net Income From Continuing Operations",),
    "depreciation": ("Depreciation Amortization Depletion", "Depreciation And Amortization"),
    "stock_based_compensation": ("Stock Based Compensation",),
    "deferred_taxes": ("Deferred Tax",),
    "working_capital": ("Change In Working Capital",),
    "acquisitions": ("Purchase Of Business",),
    "securities_purchases": ("Purchase Of Investment",),
    "securities_sales": ("Sale Of Investment",),
    "debt_issuance": ("Issuance Debt",),
    "debt_repayment": ("Repayment Debt",),
    "repurchases": ("Common Stock Payments",),
    "dividends_paid": ("Cash Dividends Paid",),
    "foreign_exchange_effect": ("Effect Exchange Rate Changes",),
    "cash_change": ("Changes In Cash",),
}


RATIO_LABELS = {
    "revenue": "Operating Revenue",
    "cost_of_revenue": "Cost Revenue",
    "depreciation": "Depreciation And Amortization",
    "interest_expense": "Interest Expense",
    "pretax_income": "Pretax Income",
    "income_tax": "Tax Provision",
    "debt": "Total Debt",
    "cash_and_investments": "Cash Cash Equivalents And Short Term Investments",
    "receivables": "Accounts Receivable",
    "inventory": "Inventory",
    "payables": "Accounts Payable",
    "diluted_shares": "Diluted Average Shares",
    "dividends_paid": "Cash Dividends Paid",
    "repurchases": "Repurchase Of Capital Stock",
}


def quarterly(stock: Any, *, for_ratios: bool = False) -> list[dict]:
    currency = stock.get_info().get("financialCurrency")
    if not currency:
        return []
    frames = {
        "income": stock.quarterly_income_stmt,
        "balance": stock.quarterly_balance_sheet,
        "cashflow": stock.quarterly_cashflow,
    }
    values = []
    concepts = (*CONCEPTS, *SUPPORT_CONCEPTS, *BANK_CONCEPTS) if for_ratios else CONCEPTS
    for concept in concepts:
        frame = frames.get(concept.statement)
        if frame is None:
            continue
        label = LABELS.get(concept.metric)
        alternatives = (
            (RATIO_LABELS.get(concept.metric),)
            if for_ratios
            else STATEMENT_LABELS.get(concept.metric, ())
        )
        label = next(
            (name for name in (label, *alternatives) if name and name in frame.index), None
        )
        if label is None:
            continue
        for end, raw in frame.loc[label].items():
            value = number(raw)
            if value is not None:
                if for_ratios and concept.metric in {
                    "capital_expenditure",
                    "repurchases",
                    "dividends_paid",
                }:
                    value = abs(value)
                unit = "shares" if concept.kind in {"average", "shares"} else currency
                if concept.kind in {"eps", "per_share"}:
                    unit = f"{currency}/shares"
                values.append(
                    {
                        "metric": concept.metric,
                        "statement": concept.statement,
                        "namespace": "yahoo",
                        "tag": label,
                        "unit": unit,
                        "start": None,
                        "end": end.date().isoformat(),
                        "value": value,
                        "period": "quarter",
                        "source": "Yahoo",
                        "derived": False,
                        "derivation": None,
                        "filed": None,
                        "accessions": [],
                    }
                )
    if for_ratios:
        balance = frames["balance"]
        if balance is not None and "Ordinary Shares Number" in balance.index:
            values.extend(
                {
                    "metric": "shares_outstanding",
                    "statement": "balance",
                    "period": "quarter",
                    "end": end.date().isoformat(),
                    "value": amount,
                    "unit": "shares",
                    "source": "Yahoo",
                    "namespace": "yahoo",
                    "tag": "Ordinary Shares Number",
                }
                for end, raw in balance.loc["Ordinary Shares Number"].items()
                if (amount := number(raw)) is not None and amount > 0
            )
        eps_dates = {row["end"] for row in values if row["metric"] == "eps_diluted"}
        income_dates = {row["end"] for row in values if row["metric"] == "revenue"}
        if income_dates - eps_dates:
            values.extend(listed_earnings(stock, income_dates - eps_dates))
    return sorted(values, key=lambda row: (row["end"], row["metric"]))


def listed_earnings(stock: Any, ends: set[str]) -> list[dict]:
    fetch = getattr(getattr(stock, "_analysis", None), "_fetch", None)
    if fetch is None:
        return []
    module = "earningsHistoryGaap"
    try:
        history = fetch([module])["quoteSummary"]["result"][0][module]["history"]
    except (KeyError, TypeError, IndexError):
        return []
    rows = []
    for item in history:
        end = item.get("quarter", {}).get("fmt")
        currency = item.get("currency")
        value = yahoo_number(item, "epsActual")
        if end in ends and currency and value is not None:
            rows.append(
                {
                    "metric": "eps_diluted",
                    "statement": "income",
                    "period": "quarter",
                    "end": end,
                    "value": value,
                    "unit": f"{currency}/shares",
                    "share_basis": "listed",
                    "source": "Yahoo",
                    "namespace": "yahoo",
                    "tag": "earningsHistoryGaap · epsActual je gehandelter Einheit",
                }
            )
    return rows
