"""Presentation order and hierarchy of financial statements."""

from dataclasses import dataclass

from fundterm import text


@dataclass(frozen=True)
class StatementRow:
    metric: str
    name: str
    parent: str | None = None
    total: bool = False
    sign: int = 1


INCOME = (
    StatementRow("revenue", text.TOTAL_REVENUES, total=True),
    StatementRow("cost_of_revenue", text.COST_OF_REVENUES, sign=-1),
    StatementRow("gross_profit", text.GROSS_PROFIT, total=True),
    StatementRow("research_and_development", text.RESEARCH_AND_DEVELOPMENT, "operating_expenses"),
    StatementRow(
        "sales_and_marketing", text.SALES_AND_MARKETING, "selling_general_and_administrative"
    ),
    StatementRow(
        "general_and_administrative",
        text.GENERAL_AND_ADMINISTRATIVE,
        "selling_general_and_administrative",
    ),
    StatementRow(
        "selling_general_and_administrative",
        text.SELLING_GENERAL_AND_ADMINISTRATIVE,
        "operating_expenses",
    ),
    StatementRow("other_operating_expenses", text.OTHER_OPERATING_EXPENSES, "operating_expenses"),
    StatementRow("unallocated_operating_expenses", text.OTHER_RECONCILIATION, "operating_expenses"),
    StatementRow("operating_expenses", text.TOTAL_OPERATING_EXPENSES, total=True, sign=-1),
    StatementRow("operating_income", text.OPERATING_PROFIT, total=True),
    StatementRow("interest_income", text.INTEREST_INCOME),
    StatementRow("interest_expense", text.INTEREST_EXPENSE, sign=-1),
    StatementRow("other_income", text.OTHER_INCOME),
    StatementRow("pretax_income", text.INCOME_BEFORE_TAXES, total=True),
    StatementRow("income_tax", text.INCOME_TAXES, sign=-1),
    StatementRow("net_income", text.NET_INCOME, total=True),
    StatementRow(
        "shareholder_net_income", text.NET_INCOME_ATTRIBUTABLE_TO_SHAREHOLDERS, "net_income"
    ),
    StatementRow("eps_basic", text.BASIC_EPS),
    StatementRow("eps_diluted", text.DILUTED_EPS),
    StatementRow("basic_shares", text.BASIC_WEIGHTED_AVERAGE_SHARES),
    StatementRow("diluted_shares", text.DILUTED_WEIGHTED_AVERAGE_SHARES),
    StatementRow("dividend_per_share", text.DIVIDEND_PER_SHARE),
    StatementRow("ebitda", "EBITDA", total=True),
)

BALANCE = (
    StatementRow("cash", text.CASH_AND_CASH_EQUIVALENTS, "current_assets"),
    StatementRow("short_investments", text.SHORT_TERM_INVESTMENTS, "current_assets"),
    StatementRow("receivables", text.ACCOUNTS_RECEIVABLE, "current_assets"),
    StatementRow("inventory", text.INVENTORY, "current_assets"),
    StatementRow("other_current_assets", text.OTHER_CURRENT_ASSETS, "current_assets"),
    StatementRow("unallocated_current_assets", text.OTHER_RECONCILIATION, "current_assets"),
    StatementRow("current_assets", text.TOTAL_CURRENT_ASSETS, "assets", True),
    StatementRow("property_plant_equipment", text.PROPERTY_PLANT_AND_EQUIPMENT, "assets"),
    StatementRow("lease_assets", text.OPERATING_LEASE_RIGHT_OF_USE_ASSETS, "assets"),
    StatementRow("goodwill", text.GOODWILL, "assets"),
    StatementRow("intangible_assets", text.INTANGIBLE_ASSETS, "assets"),
    StatementRow("long_term_investments", text.LONG_TERM_INVESTMENTS, "assets"),
    StatementRow("other_noncurrent_assets", text.OTHER_NONCURRENT_ASSETS, "assets"),
    StatementRow("unallocated_noncurrent_assets", text.OTHER_RECONCILIATION, "assets"),
    StatementRow("assets", text.TOTAL_ASSETS, total=True),
    StatementRow("payables", text.ACCOUNTS_PAYABLE, "current_liabilities"),
    StatementRow("current_debt", text.SHORT_TERM_DEBT, "current_liabilities"),
    StatementRow("deferred_revenue", text.DEFERRED_REVENUE, "current_liabilities"),
    StatementRow(
        "other_current_liabilities",
        text.OTHER_CURRENT_LIABILITIES,
        "current_liabilities",
    ),
    StatementRow(
        "unallocated_current_liabilities", text.OTHER_RECONCILIATION, "current_liabilities"
    ),
    StatementRow("current_liabilities", text.TOTAL_CURRENT_LIABILITIES, "liabilities", True),
    StatementRow("noncurrent_debt", text.LONG_TERM_DEBT, "liabilities"),
    StatementRow("lease_liabilities", text.LEASE_LIABILITIES, "liabilities"),
    StatementRow("other_noncurrent_liabilities", text.OTHER_NONCURRENT_LIABILITIES, "liabilities"),
    StatementRow("unallocated_noncurrent_liabilities", text.OTHER_RECONCILIATION, "liabilities"),
    StatementRow("liabilities", text.TOTAL_LIABILITIES, "liabilities_and_equity", True),
    StatementRow("equity", text.SHAREHOLDERS_EQUITY, "liabilities_and_equity", True),
    StatementRow(
        "noncontrolling_interest", text.NONCONTROLLING_INTERESTS, "liabilities_and_equity"
    ),
    StatementRow("liabilities_and_equity", text.TOTAL_LIABILITIES_AND_EQUITY, total=True),
    StatementRow("net_debt", text.NET_DEBT, total=True),
)

CASHFLOW = (
    StatementRow("cashflow_net_income", text.NET_INCOME, "operating_cash_flow"),
    StatementRow("depreciation", text.DEPRECIATION_AND_AMORTIZATION, "operating_cash_flow"),
    StatementRow("stock_based_compensation", text.STOCK_BASED_COMPENSATION, "operating_cash_flow"),
    StatementRow("deferred_taxes", text.DEFERRED_TAXES, "operating_cash_flow"),
    StatementRow("working_capital", text.CHANGE_IN_WORKING_CAPITAL, "operating_cash_flow"),
    StatementRow(
        "other_operating_cash_flow", text.OTHER_OPERATING_CASH_FLOW, "operating_cash_flow"
    ),
    StatementRow("operating_cash_flow", text.OPERATING_CASH_FLOW, total=True),
    StatementRow("capital_expenditure", text.CAPITAL_EXPENDITURES, "investing_cash_flow", sign=-1),
    StatementRow("acquisitions", text.ACQUISITIONS, "investing_cash_flow", sign=-1),
    StatementRow(
        "securities_purchases", text.PURCHASES_OF_INVESTMENTS, "investing_cash_flow", sign=-1
    ),
    StatementRow("securities_sales", text.SALES_OF_INVESTMENTS, "investing_cash_flow"),
    StatementRow(
        "other_investing_cash_flow", text.OTHER_INVESTING_CASH_FLOW, "investing_cash_flow"
    ),
    StatementRow("investing_cash_flow", text.INVESTING_CASH_FLOW, total=True),
    StatementRow("debt_issuance", text.DEBT_ISSUANCE, "financing_cash_flow"),
    StatementRow("debt_repayment", text.DEBT_REPAYMENT, "financing_cash_flow", sign=-1),
    StatementRow("repurchases", text.SHARE_REPURCHASES, "financing_cash_flow", sign=-1),
    StatementRow("dividends_paid", text.DIVIDENDS_PAID, "financing_cash_flow", sign=-1),
    StatementRow(
        "other_financing_cash_flow", text.OTHER_FINANCING_CASH_FLOW, "financing_cash_flow"
    ),
    StatementRow("financing_cash_flow", text.FINANCING_CASH_FLOW, total=True),
    StatementRow("foreign_exchange_effect", text.EFFECT_OF_EXCHANGE_RATES),
    StatementRow("cash_change", text.CHANGE_IN_CASH, total=True),
    StatementRow("fcf", text.FREE_CASH_FLOW, total=True),
)

BANK_INCOME = (
    INCOME[0],
    StatementRow("net_interest_income", text.NET_INTEREST_INCOME, total=True),
    StatementRow("interest_income", text.INTEREST_INCOME, "net_interest_income"),
    StatementRow("interest_expense", text.INTEREST_EXPENSE, "net_interest_income", sign=-1),
    StatementRow("noninterest_income", text.NONINTEREST_INCOME, total=True),
    StatementRow("net_fee_income", text.NET_FEE_INCOME, "noninterest_income", True),
    StatementRow("fee_income", text.FEE_INCOME, "net_fee_income"),
    StatementRow("fee_expense", text.FEE_EXPENSE, "net_fee_income", sign=-1),
    StatementRow("credit_loss_provision", text.PROVISION_FOR_CREDIT_LOSSES, sign=-1),
    StatementRow("noninterest_expenses", text.NONINTEREST_EXPENSE, total=True, sign=-1),
    *INCOME[3:11],
    *INCOME[13:23],
)

BANK_BALANCE = (
    StatementRow("cash", text.CASH_AND_CASH_EQUIVALENTS, "assets"),
    StatementRow("loans", text.LOANS, "assets"),
    *BALANCE[1:14],
    StatementRow("deposits", text.DEPOSITS, "liabilities"),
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
