from typing import Any

from fundterm.providers.sec.concepts import CONCEPTS
from fundterm.providers.yahoo.prices import number
from fundterm.services.ratios import RATIO_CONCEPTS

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


RATIO_LABELS = {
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
    concepts = (*CONCEPTS, *RATIO_CONCEPTS) if for_ratios else CONCEPTS
    for concept in concepts:
        frame = frames.get(concept.statement)
        label = LABELS.get(concept.metric)
        if for_ratios and frame is not None and label not in frame.index:
            label = RATIO_LABELS.get(concept.metric)
        if frame is None or label not in frame.index:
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
                unit = "shares" if concept.kind == "average" else currency
                if concept.kind == "eps":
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
    return sorted(values, key=lambda row: (row["end"], row["metric"]))
