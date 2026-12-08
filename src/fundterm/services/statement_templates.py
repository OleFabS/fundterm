"""Presentation order and hierarchy of financial statements."""

from dataclasses import dataclass


@dataclass(frozen=True)
class StatementRow:
    metric: str
    name: str
    parent: str | None = None
    total: bool = False
    sign: int = 1


INCOME = (
    StatementRow("revenue", "Umsatz", total=True),
    StatementRow("cost_of_revenue", "Umsatzkosten", sign=-1),
    StatementRow("gross_profit", "Bruttoergebnis", total=True),
    StatementRow("research_and_development", "Forschung und Entwicklung", "operating_expenses"),
    StatementRow(
        "sales_and_marketing", "Vertrieb und Marketing", "selling_general_and_administrative"
    ),
    StatementRow("general_and_administrative", "Verwaltung", "selling_general_and_administrative"),
    StatementRow(
        "selling_general_and_administrative", "Vertrieb und Verwaltung", "operating_expenses"
    ),
    StatementRow(
        "other_operating_expenses", "Sonstige betriebliche Aufwendungen", "operating_expenses"
    ),
    StatementRow("unallocated_operating_expenses", "Sonstige (Überleitung)", "operating_expenses"),
    StatementRow("operating_expenses", "Betriebliche Aufwendungen gesamt", total=True, sign=-1),
    StatementRow("operating_income", "Betriebsergebnis", total=True),
    StatementRow("interest_income", "Zinsertrag"),
    StatementRow("interest_expense", "Zinsaufwand", sign=-1),
    StatementRow("other_income", "Sonstiges Ergebnis"),
    StatementRow("pretax_income", "Ergebnis vor Steuern", total=True),
    StatementRow("income_tax", "Steuern", sign=-1),
    StatementRow("net_income", "Nettoergebnis", total=True),
    StatementRow("shareholder_net_income", "Nettoergebnis der Aktionäre", "net_income"),
    StatementRow("eps_basic", "EPS unverwässert"),
    StatementRow("eps_diluted", "EPS verwässert"),
    StatementRow("basic_shares", "Aktienzahl unverwässert"),
    StatementRow("diluted_shares", "Aktienzahl verwässert"),
    StatementRow("dividend_per_share", "Dividende je Aktie"),
    StatementRow("ebitda", "EBITDA", total=True),
)

BALANCE = (
    StatementRow("cash", "Zahlungsmittel", "current_assets"),
    StatementRow("short_investments", "Kurzfristige Wertpapiere", "current_assets"),
    StatementRow("receivables", "Forderungen", "current_assets"),
    StatementRow("inventory", "Vorräte", "current_assets"),
    StatementRow("other_current_assets", "Sonstiges kurzfristiges Vermögen", "current_assets"),
    StatementRow("unallocated_current_assets", "Sonstige (Überleitung)", "current_assets"),
    StatementRow("current_assets", "Kurzfristiges Vermögen", "assets", True),
    StatementRow("property_plant_equipment", "Sachanlagen", "assets"),
    StatementRow("lease_assets", "Nutzungsrechte aus Leasing", "assets"),
    StatementRow("goodwill", "Geschäfts- oder Firmenwert", "assets"),
    StatementRow("intangible_assets", "Immaterielle Vermögenswerte", "assets"),
    StatementRow("long_term_investments", "Langfristige Wertpapiere", "assets"),
    StatementRow("other_noncurrent_assets", "Sonstiges langfristiges Vermögen", "assets"),
    StatementRow("unallocated_noncurrent_assets", "Sonstige (Überleitung)", "assets"),
    StatementRow("assets", "Vermögen gesamt", total=True),
    StatementRow("payables", "Verbindlichkeiten aus Lieferungen", "current_liabilities"),
    StatementRow("current_debt", "Kurzfristige Finanzschulden", "current_liabilities"),
    StatementRow("deferred_revenue", "Abgegrenzte Erlöse", "current_liabilities"),
    StatementRow(
        "other_current_liabilities",
        "Sonstige kurzfristige Verbindlichkeiten",
        "current_liabilities",
    ),
    StatementRow(
        "unallocated_current_liabilities", "Sonstige (Überleitung)", "current_liabilities"
    ),
    StatementRow("current_liabilities", "Kurzfristige Verbindlichkeiten", "liabilities", True),
    StatementRow("noncurrent_debt", "Langfristige Finanzschulden", "liabilities"),
    StatementRow("lease_liabilities", "Leasingverbindlichkeiten", "liabilities"),
    StatementRow(
        "other_noncurrent_liabilities", "Sonstige langfristige Verbindlichkeiten", "liabilities"
    ),
    StatementRow("unallocated_noncurrent_liabilities", "Sonstige (Überleitung)", "liabilities"),
    StatementRow("liabilities", "Verbindlichkeiten gesamt", "liabilities_and_equity", True),
    StatementRow("equity", "Eigenkapital", "liabilities_and_equity", True),
    StatementRow("noncontrolling_interest", "Minderheiten", "liabilities_and_equity"),
    StatementRow("liabilities_and_equity", "Passiva gesamt", total=True),
    StatementRow("net_debt", "Nettofinanzschulden", total=True),
)

CASHFLOW = (
    StatementRow("cashflow_net_income", "Nettoergebnis", "operating_cash_flow"),
    StatementRow("depreciation", "Abschreibungen", "operating_cash_flow"),
    StatementRow("stock_based_compensation", "Aktienbasierte Vergütung", "operating_cash_flow"),
    StatementRow("deferred_taxes", "Latente Steuern", "operating_cash_flow"),
    StatementRow("working_capital", "Veränderung des Working Capital", "operating_cash_flow"),
    StatementRow(
        "other_operating_cash_flow", "Sonstiger operativer Cashflow", "operating_cash_flow"
    ),
    StatementRow("operating_cash_flow", "Operativer Cashflow", total=True),
    StatementRow("capital_expenditure", "Investitionsausgaben", "investing_cash_flow", sign=-1),
    StatementRow("acquisitions", "Akquisitionen", "investing_cash_flow", sign=-1),
    StatementRow("securities_purchases", "Kauf von Wertpapieren", "investing_cash_flow", sign=-1),
    StatementRow("securities_sales", "Verkauf von Wertpapieren", "investing_cash_flow"),
    StatementRow(
        "other_investing_cash_flow", "Sonstiger Cashflow aus Investitionen", "investing_cash_flow"
    ),
    StatementRow("investing_cash_flow", "Cashflow aus Investitionen", total=True),
    StatementRow("debt_issuance", "Aufnahme von Schulden", "financing_cash_flow"),
    StatementRow("debt_repayment", "Tilgung von Schulden", "financing_cash_flow", sign=-1),
    StatementRow("repurchases", "Aktienrückkäufe", "financing_cash_flow", sign=-1),
    StatementRow("dividends_paid", "Gezahlte Dividenden", "financing_cash_flow", sign=-1),
    StatementRow(
        "other_financing_cash_flow", "Sonstiger Cashflow aus Finanzierung", "financing_cash_flow"
    ),
    StatementRow("financing_cash_flow", "Cashflow aus Finanzierung", total=True),
    StatementRow("foreign_exchange_effect", "Wechselkurseffekt"),
    StatementRow("cash_change", "Veränderung der Zahlungsmittel", total=True),
    StatementRow("fcf", "Free Cashflow", total=True),
)

BANK_INCOME = (
    INCOME[0],
    StatementRow("net_interest_income", "Zinsüberschuss", total=True),
    StatementRow("interest_income", "Zinsertrag", "net_interest_income"),
    StatementRow("interest_expense", "Zinsaufwand", "net_interest_income", sign=-1),
    StatementRow("noninterest_income", "Zinsunabhängiger Ertrag", total=True),
    StatementRow("net_fee_income", "Provisionsergebnis", "noninterest_income", True),
    StatementRow("fee_income", "Provisionserträge", "net_fee_income"),
    StatementRow("fee_expense", "Provisionsaufwand", "net_fee_income", sign=-1),
    StatementRow("credit_loss_provision", "Risikovorsorge", sign=-1),
    StatementRow("noninterest_expenses", "Zinsunabhängiger Aufwand", total=True, sign=-1),
    *INCOME[3:11],
    *INCOME[13:23],
)

BANK_BALANCE = (
    StatementRow("cash", "Zahlungsmittel", "assets"),
    StatementRow("loans", "Kredite", "assets"),
    *BALANCE[1:14],
    StatementRow("deposits", "Einlagen", "liabilities"),
    *BALANCE[14:-1],
)

STATEMENTS = {"income": INCOME, "balance": BALANCE, "cashflow": CASHFLOW}
BANK_STATEMENTS = {"income": BANK_INCOME, "balance": BANK_BALANCE, "cashflow": CASHFLOW}


def bank_issuer(sic: str | None) -> bool:
    return bool(sic and (sic.startswith("60") or sic == "6712"))


def statement_templates(sic: str | None) -> dict[str, tuple[StatementRow, ...]]:
    return BANK_STATEMENTS if bank_issuer(sic) else STATEMENTS


# A reported "other" stays visible. A separate adjustment reconciles it when
# the published breakdown still leaves a difference.
REMAINDERS = {
    "operating_expenses": ("other_operating_expenses", "unallocated_operating_expenses"),
    "current_assets": ("other_current_assets", "unallocated_current_assets"),
    "assets": ("other_noncurrent_assets", "unallocated_noncurrent_assets"),
    "current_liabilities": ("other_current_liabilities", "unallocated_current_liabilities"),
    "liabilities": ("other_noncurrent_liabilities", "unallocated_noncurrent_liabilities"),
    "operating_cash_flow": ("other_operating_cash_flow", None),
    "investing_cash_flow": ("other_investing_cash_flow", None),
    "financing_cash_flow": ("other_financing_cash_flow", None),
}
