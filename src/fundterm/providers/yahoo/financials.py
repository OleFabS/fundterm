from typing import Any

from fundterm.providers.sec.concepts import CONCEPTS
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


def quarterly(stock: Any) -> list[dict]:
    currency = stock.get_info().get("financialCurrency")
    if not currency:
        return []
    frames = {
        "income": stock.quarterly_income_stmt,
        "balance": stock.quarterly_balance_sheet,
        "cashflow": stock.quarterly_cashflow,
    }
    values = []
    for concept in CONCEPTS:
        label = LABELS.get(concept.metric)
        frame = frames.get(concept.statement)
        if frame is None or label not in frame.index:
            continue
        for end, raw in frame.loc[label].items():
            value = number(raw)
            if value is not None:
                values.append(
                    {
                        "metric": concept.metric,
                        "statement": concept.statement,
                        "namespace": "yahoo",
                        "tag": label,
                        "unit": f"{currency}/shares" if concept.kind == "eps" else currency,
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
