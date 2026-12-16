"""Financial ratios and their auditable inputs."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from math import isfinite
from typing import Any

from fundterm import text
from fundterm.providers.sec.concepts import BANK_CONCEPTS, CONCEPTS, SUPPORT_CONCEPTS
from fundterm.services.statement_templates import statement_templates
from fundterm.services.statement_values import Fact as Fact
from fundterm.services.statement_values import Inputs as Inputs
from fundterm.services.statement_values import NotApplicable as NotApplicable
from fundterm.services.statement_values import combine as combine
from fundterm.services.statement_values import derive_statement_values
from fundterm.services.statement_values import derived as derived

BANK_REASON = text.NOT_APPLICABLE_TO_BANKS

MARGINS = "Margins"
CAPITAL_EFFICIENCY = "Capital Efficiency"
FINANCIAL_HEALTH = "Financial Health"
PER_SHARE = "Per Share"
DIVIDENDS = "Dividends"
COMMON_SIZE = "Common Size"

METRIC_NAMES = {
    row.metric: row.name
    for templates in (statement_templates(None), statement_templates("6021"))
    for template in templates.values()
    for row in template
}
METRIC_NAMES.update(
    {
        "revenue": text.TOTAL_REVENUES,
        "cost_of_revenue": text.COST_OF_REVENUES,
        "gross_profit": text.GROSS_PROFIT,
        "operating_income": text.OPERATING_PROFIT,
        "net_income": text.NET_INCOME,
        "eps_diluted": text.DILUTED_EPS,
        "depreciation": text.DEPRECIATION_AND_AMORTIZATION,
        "operating_cash_flow": text.OPERATING_CASH_FLOW,
        "capital_expenditure": text.CAPITAL_EXPENDITURES,
        "interest_expense": text.INTEREST_EXPENSE,
        "pretax_income": text.PRETAX_INCOME,
        "income_tax": text.INCOME_TAXES,
        "debt": text.DEBT,
        "cash": text.CASH_AND_CASH_EQUIVALENTS,
        "short_investments": text.SHORT_TERM_INVESTMENTS,
        "cash_and_investments": text.CASH_AND_SHORT_TERM_INVESTMENTS,
        "equity": text.SHAREHOLDERS_EQUITY,
        "assets": text.TOTAL_ASSETS,
        "current_assets": text.CURRENT_ASSETS,
        "current_liabilities": text.TOTAL_CURRENT_LIABILITIES,
        "receivables": text.ACCOUNTS_RECEIVABLE,
        "inventory": text.INVENTORY,
        "payables": text.ACCOUNTS_PAYABLE,
        "diluted_shares": text.DILUTED_SHARES,
        "dividends_paid": text.DIVIDENDS_PAID,
        "repurchases": text.SHARE_REPURCHASES,
        "fcf": text.FREE_CASH_FLOW,
        "ebitda": "EBITDA",
        "net_debt": text.NET_DEBT,
        "term_debt": text.LONG_TERM_DEBT_INCLUDING_CURRENT_PORTION,
        "short_borrowings": text.SHORT_TERM_BORROWINGS,
        "net_interest_income": text.NET_INTEREST_INCOME,
        "noninterest_income": text.NONINTEREST_INCOME,
        "invested_capital": text.INVESTED_CAPITAL,
        "tax_rate": text.EFFECTIVE_TAX_RATE,
        "total_debt": "Total Debt Including Leases",
        "total_intangibles": "Goodwill and Other Intangibles",
        "tangible_assets": "Tangible Assets",
        "tangible_equity": "Tangible Equity",
        "capital_employed": "Capital Employed",
        "debt_capital_base": "Total Debt and Equity",
        "quick_assets": "Cash, Short-Term Investments and Receivables",
        "days_receivable": "Days Sales Outstanding",
        "days_payable": "Days Payables Outstanding",
        "days_inventory": "Days Inventory Outstanding",
        "average_equity": "Average Equity",
        "average_assets": "Average Assets",
        "net_debt_repaid": "Net Debt Repayments",
        "shareholder_distributions": "Dividends, Buybacks and Net Debt Repayments",
    }
)
FLOW_KINDS = {
    item.metric: item.kind
    for item in (*CONCEPTS, *SUPPORT_CONCEPTS, *BANK_CONCEPTS)
    if item.kind != "instant"
}


def multiple(numerator: float, denominator: float) -> float:
    if denominator == 0:
        raise NotApplicable(text.DENOMINATOR_IS_ZERO)
    return numerator / denominator


def quotient(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        raise NotApplicable(text.DENOMINATOR_IS_ZERO_OR_NEGATIVE)
    return numerator / denominator


def percentage(numerator: float, denominator: float) -> float:
    return quotient(numerator, denominator) * 100


def growth(current: float, prior: float) -> float:
    return percentage(current - prior, prior)


def cagr(current: float, prior: float) -> float:
    if current < 0:
        raise NotApplicable(text.ENDING_VALUE_IS_NEGATIVE)
    return (quotient(current, prior) ** (1 / 3) - 1) * 100


@dataclass(frozen=True)
class Ratio:
    key: str
    group: str
    name: str
    formula: str
    unit: str
    inputs: tuple[str, ...]
    compute: Callable[..., float]
    bank: bool = True


def divided(
    group: str,
    key: str,
    name: str,
    numerator: str,
    denominator: str,
    unit: str = "×",
    *,
    bank: bool = True,
    allow_negative_denominator: bool = False,
) -> Ratio:
    multiplier = " × 100" if unit == "%" else ""
    compute = percentage if unit == "%" else (multiple if allow_negative_denominator else quotient)
    return Ratio(
        key,
        group,
        name,
        f"{input_name(numerator)} divided by {input_name(denominator)}{multiplier}",
        unit,
        (numerator, denominator),
        compute,
        bank,
    )


def shown(
    group: str,
    key: str,
    name: str,
    unit: str,
    *,
    bank: bool = True,
) -> Ratio:
    return Ratio(key, group, name, input_name(key), unit, (key,), float, bank)


def input_name(key: str) -> str:
    metric, _, suffix = key.rpartition("_")
    if suffix in {"run", "1y", "3y"}:
        suffix = {"run": "", "1y": text.PRIOR_YEAR, "3y": text.THREE_YEARS_AGO}[suffix]
        return METRIC_NAMES.get(metric, metric) + suffix
    return METRIC_NAMES.get(key, key)


CATALOG = (
    Ratio(
        "gross_margin",
        MARGINS,
        text.GROSS_MARGIN,
        text.GROSS_PROFIT_DIVIDED_BY_REVENUE,
        "%",
        ("gross_profit", "revenue"),
        percentage,
        False,
    ),
    Ratio(
        "operating_margin",
        MARGINS,
        text.OPERATING_MARGIN,
        text.OPERATING_PROFIT_DIVIDED_BY_REVENUE,
        "%",
        ("operating_income", "revenue"),
        percentage,
        False,
    ),
    Ratio(
        "ebitda_margin",
        MARGINS,
        text.EBITDA_MARGIN,
        text.EBITDA_DIVIDED_BY_REVENUE,
        "%",
        ("ebitda", "revenue"),
        percentage,
        False,
    ),
    Ratio(
        "net_margin",
        MARGINS,
        text.NET_MARGIN,
        text.NET_INCOME_DIVIDED_BY_REVENUE,
        "%",
        ("net_income", "revenue"),
        percentage,
    ),
    Ratio(
        "fcf_margin",
        MARGINS,
        text.FCF_MARGIN,
        text.FREE_CASH_FLOW_DIVIDED_BY_REVENUE,
        "%",
        ("fcf", "revenue"),
        percentage,
        False,
    ),
    *(
        Ratio(
            f"{key}_{term}",
            text.GROWTH,
            f"{name} · {label}",
            formula,
            "%",
            (metric, f"{metric}_{years}y"),
            compute,
            bank,
        )
        for key, name, metric, bank in (
            ("revenue", text.TOTAL_REVENUES, "revenue", True),
            ("operating", text.OPERATING_PROFIT, "operating_income", False),
            ("eps", "EPS", "eps_diluted", True),
            ("fcf", text.FREE_CASH_FLOW, "fcf", False),
        )
        for term, years, label, formula, compute in (
            (
                "growth",
                1,
                text.YEAR_OVER_YEAR,
                text.CURRENT_VALUE_MINUS_PRIOR_YEAR_VALUE_DIVIDED_BY_PRIOR_YEAR,
                growth,
            ),
            (
                "cagr",
                3,
                text.THREE_YEAR_CAGR,
                text.CUBE_ROOT_OF_CURRENT_VALUE_DIVIDED_BY_THE_VALUE_THREE_YEARS,
                cagr,
            ),
        )
    ),
    Ratio(
        "roe",
        CAPITAL_EFFICIENCY,
        "ROE",
        "Trailing net income divided by average beginning and ending equity × 100",
        "%",
        ("net_income_run", "average_equity"),
        percentage,
    ),
    Ratio(
        "roa",
        CAPITAL_EFFICIENCY,
        "ROA",
        "Trailing net income divided by average beginning and ending assets × 100",
        "%",
        ("net_income_run", "average_assets"),
        percentage,
    ),
    Ratio(
        "roic",
        CAPITAL_EFFICIENCY,
        "ROIC",
        text.OPERATING_PROFIT_AFTER_EFFECTIVE_TAXES_DIVIDED_BY_INVESTED,
        "%",
        ("operating_income_run", "tax_rate_run", "invested_capital"),
        lambda operating, tax, capital: percentage(operating * (1 - tax), capital),
        False,
    ),
    Ratio(
        "net_debt_ebitda",
        FINANCIAL_HEALTH,
        text.NET_DEBT_EBITDA,
        text.NET_DEBT_DIVIDED_BY_EBITDA,
        "×",
        ("net_debt", "ebitda_run"),
        quotient,
        False,
    ),
    Ratio(
        "debt_equity",
        FINANCIAL_HEALTH,
        text.DEBT_EQUITY,
        text.DEBT_DIVIDED_BY_EQUITY,
        "×",
        ("total_debt", "equity"),
        quotient,
        False,
    ),
    Ratio(
        "interest_coverage",
        FINANCIAL_HEALTH,
        text.INTEREST_COVERAGE,
        text.OPERATING_PROFIT_DIVIDED_BY_INTEREST_EXPENSE,
        "×",
        ("operating_income", "interest_expense"),
        quotient,
        False,
    ),
    Ratio(
        "current_ratio",
        FINANCIAL_HEALTH,
        "Current Ratio",
        text.CURRENT_ASSETS_DIVIDED_BY_CURRENT_LIABILITIES,
        "×",
        ("current_assets", "current_liabilities"),
        quotient,
        False,
    ),
    Ratio(
        "asset_turnover",
        CAPITAL_EFFICIENCY,
        text.ASSET_TURNOVER,
        text.REVENUE_DIVIDED_BY_TOTAL_ASSETS_AT_PERIOD_END,
        "×",
        ("revenue_run", "assets"),
        quotient,
        False,
    ),
    Ratio(
        "dso",
        CAPITAL_EFFICIENCY,
        "DSO",
        text.ACCOUNTS_RECEIVABLE_MULTIPLIED_BY_365_DIVIDED_BY_REVENUE,
        text.DAYS,
        ("days_receivable",),
        float,
        False,
    ),
    Ratio(
        "dio",
        CAPITAL_EFFICIENCY,
        "DIO",
        text.INVENTORY_MULTIPLIED_BY_365_DIVIDED_BY_COST_OF_REVENUES,
        text.DAYS,
        ("days_inventory",),
        float,
        False,
    ),
    Ratio(
        "dpo",
        CAPITAL_EFFICIENCY,
        "DPO",
        text.ACCOUNTS_PAYABLE_MULTIPLIED_BY_365_DIVIDED_BY_COST_OF_REVENUES,
        text.DAYS,
        ("days_payable",),
        float,
        False,
    ),
    Ratio(
        "diluted_shares",
        PER_SHARE,
        text.DILUTED_SHARES_OUTSTANDING,
        text.WEIGHTED_AVERAGE_DILUTED_SHARE_COUNT,
        text.SHARES,
        ("diluted_shares",),
        float,
    ),
    Ratio(
        "share_growth",
        PER_SHARE,
        text.DILUTED_SHARES_YEAR_OVER_YEAR,
        text.CURRENT_SHARE_COUNT_MINUS_PRIOR_YEAR_COUNT_DIVIDED_BY_PRIOR,
        "%",
        ("diluted_shares", "diluted_shares_1y"),
        growth,
    ),
    Ratio(
        "payout_ratio",
        DIVIDENDS,
        text.PAYOUT_RATIO,
        text.DIVIDENDS_PAID_DIVIDED_BY_NET_INCOME,
        "%",
        ("dividends_paid", "net_income"),
        percentage,
    ),
    Ratio(
        "repurchases",
        PER_SHARE,
        text.SHARE_REPURCHASES,
        text.PAYMENTS_FOR_SHARE_REPURCHASES_IN_REPORTING_CURRENCY,
        text.CURRENCY,
        ("repurchases",),
        float,
    ),
    shown(DIVIDENDS, "dividend_per_share", "Dividend per Share", "currency/shares"),
    *(
        divided(MARGINS, *item, "%", bank=False)
        for item in (
            ("pretax_margin", "Pretax Margin", "pretax_income", "revenue"),
            ("ocf_revenue", "Operating Cash Flow / Revenue", "operating_cash_flow", "revenue"),
            (
                "ocf_net_income",
                "Operating Cash Flow / Net Income",
                "operating_cash_flow",
                "net_income",
            ),
            ("fcf_ocf", "Free Cash Flow / Operating Cash Flow", "fcf", "operating_cash_flow"),
            ("fcf_net_income", "Free Cash Flow / Net Income", "fcf", "net_income"),
            ("fcf_ebitda", "Free Cash Flow / EBITDA", "fcf", "ebitda"),
        )
    ),
    divided(
        MARGINS, "effective_tax_rate", "Effective Tax Rate", "income_tax", "pretax_income", "%"
    ),
    *(
        divided(CAPITAL_EFFICIENCY, *item, "%", bank=False)
        for item in (
            ("roce", "ROCE", "operating_income_run", "capital_employed"),
            (
                "return_tangible_assets",
                "Return on Tangible Assets",
                "net_income_run",
                "tangible_assets",
            ),
            (
                "capex_ocf",
                "Capex / Operating Cash Flow",
                "capital_expenditure",
                "operating_cash_flow",
            ),
            ("capex_revenue", "Capex / Revenue", "capital_expenditure", "revenue"),
            ("capex_depreciation", "Capex / Depreciation", "capital_expenditure", "depreciation"),
        )
    ),
    *(
        divided(CAPITAL_EFFICIENCY, *item, bank=False)
        for item in (
            ("receivables_turnover", "Receivables Turnover", "revenue_run", "receivables"),
            ("payables_turnover", "Payables Turnover", "cost_of_revenue_run", "payables"),
            (
                "fixed_asset_turnover",
                "Fixed Asset Turnover",
                "revenue_run",
                "property_plant_equipment",
            ),
        )
    ),
    Ratio(
        "cash_conversion_cycle",
        CAPITAL_EFFICIENCY,
        "Cash Conversion Cycle",
        "DSO plus DIO minus DPO",
        text.DAYS,
        ("days_receivable", "days_inventory", "days_payable"),
        lambda dso, dio, dpo: dso + dio - dpo,
        False,
    ),
    shown(FINANCIAL_HEALTH, "total_debt", "Total Debt", text.CURRENCY),
    shown(FINANCIAL_HEALTH, "net_debt", "Net Debt", text.CURRENCY, bank=False),
    *(
        divided(FINANCIAL_HEALTH, *item, bank=False)
        for item in (
            ("quick_ratio", "Quick Ratio", "quick_assets", "current_liabilities"),
            ("cash_ratio", "Cash Ratio", "cash_and_investments", "current_liabilities"),
        )
    ),
    divided(FINANCIAL_HEALTH, "equity_multiplier", "Assets / Equity", "assets", "equity"),
    *(
        divided(FINANCIAL_HEALTH, *item, "%", bank=bank)
        for item, bank in (
            (("debt_ratio", "Debt / Assets", "total_debt", "assets"), True),
            (
                ("cash_flow_debt", "Cash Flow / Debt", "operating_cash_flow_run", "total_debt"),
                False,
            ),
            (
                ("long_term_debt_assets", "Long-Term Debt / Assets", "noncurrent_debt", "assets"),
                True,
            ),
            (("intangibles_assets", "Intangibles / Assets", "total_intangibles", "assets"), True),
            (("goodwill_assets", "Goodwill / Assets", "goodwill", "assets"), True),
            (("debt_capital", "Debt / Capital", "total_debt", "debt_capital_base"), True),
        )
    ),
    *(
        divided(PER_SHARE, *item, "currency/shares", bank=bank)
        for item, bank in (
            (("revenue_per_share", "Revenue per Share", "revenue", "diluted_shares"), True),
            (
                ("book_value_per_share", "Book Value per Share", "equity", "shares_outstanding"),
                True,
            ),
            (
                (
                    "tangible_book_value_per_share",
                    "Tangible Book Value per Share",
                    "tangible_equity",
                    "shares_outstanding",
                ),
                True,
            ),
            (("cash_per_share", "Cash per Share", "cash", "shares_outstanding"), True),
            (
                (
                    "ocf_per_share",
                    "Operating Cash Flow per Share",
                    "operating_cash_flow",
                    "diluted_shares",
                ),
                False,
            ),
            (("fcf_per_share", "Free Cash Flow per Share", "fcf", "diluted_shares"), False),
            (
                ("capex_per_share", "Capex per Share", "capital_expenditure", "diluted_shares"),
                False,
            ),
        )
    ),
    shown(PER_SHARE, "eps_basic", "Basic EPS", "currency/shares"),
    shown(PER_SHARE, "eps_diluted", "Diluted EPS", "currency/shares"),
    *(
        divided(COMMON_SIZE, *item, "%", bank=False)
        for item in (
            ("research_revenue", "R&D / Revenue", "research_and_development", "revenue"),
            ("sga_revenue", "SG&A / Revenue", "selling_general_and_administrative", "revenue"),
            (
                "sbc_revenue",
                "Stock-Based Compensation / Revenue",
                "stock_based_compensation",
                "revenue",
            ),
        )
    ),
)


def calculate(ratio: Ratio, inputs: Inputs, bank: bool = False) -> dict[str, Any]:
    used = [
        {"key": key, "name": input_name(key), **inputs[key]}
        for key in ratio.inputs
        if key in inputs
    ]
    reason = None
    value = None
    if bank and not ratio.bank:
        reason = BANK_REASON
    elif missing := next((key for key in ratio.inputs if key not in inputs), None):
        reason = f"Missing input: {input_name(missing)}"
    else:
        try:
            value = ratio.compute(*(fact["value"] for fact in used))
            if not isfinite(value):
                raise NotApplicable(text.RESULT_IS_NOT_FINITE)
        except NotApplicable as error:
            reason, value = str(error), None
    return {
        "value": value,
        "reason": reason,
        "inputs": used,
        "derived": any(fact.get("derived", False) for fact in used),
    }


def enrich(values: Inputs) -> Inputs:
    derive_statement_values(values)
    combine(
        values,
        "total_intangibles",
        ("goodwill", "intangible_assets"),
        lambda a, b: a + b,
        "Goodwill plus other intangible assets",
    )
    if "total_intangibles" not in values:
        single_intangible = values.get("goodwill") or values.get("intangible_assets")
        if single_intangible is not None:
            values["total_intangibles"] = single_intangible
    combine(
        values,
        "tangible_assets",
        ("assets", "total_intangibles"),
        lambda a, b: a - b,
        "Assets minus goodwill and other intangible assets",
    )
    combine(
        values,
        "tangible_equity",
        ("equity", "total_intangibles"),
        lambda a, b: a - b,
        "Equity minus goodwill and other intangible assets",
    )
    combine(
        values,
        "capital_employed",
        ("assets", "current_liabilities"),
        lambda a, b: a - b,
        "Assets minus current liabilities",
    )
    combine(
        values,
        "debt_capital_base",
        ("total_debt", "equity"),
        lambda a, b: a + b,
        "Total debt plus equity",
    )
    combine(
        values,
        "quick_assets",
        ("cash_and_investments", "receivables"),
        lambda a, b: a + b,
        "Cash, short-term investments and receivables",
    )
    combine(
        values,
        "net_debt_repaid",
        ("debt_repayment", "debt_issuance"),
        lambda repaid, issued: repaid - issued,
        "Debt repayments minus debt issuance",
    )
    combine(
        values,
        "shareholder_distributions",
        ("dividends_paid", "repurchases", "net_debt_repaid"),
        lambda dividends, buybacks, debt: dividends + buybacks + debt,
        "Cash dividends plus share repurchases plus net debt repayments",
    )
    if "capital_expenditure" in values and values["capital_expenditure"]["value"] < 0:
        capex = values["capital_expenditure"]
        values["capital_expenditure"] = derived(
            abs(capex["value"]), [capex], "Absolute value of reported capital expenditure"
        )
    combine(
        values,
        "invested_capital",
        ("equity", "net_debt"),
        lambda a, b: a + b,
        text.EQUITY_PLUS_NET_DEBT,
    )
    combine(
        values,
        "tax_rate",
        ("income_tax", "pretax_income"),
        quotient,
        text.INCOME_TAXES_DIVIDED_BY_PRETAX_INCOME,
        text.SHARE,
    )
    return values


def report_currency(rows: list[Fact]) -> str:
    annual = [
        row
        for row in rows
        if row["metric"] in {"revenue", "net_interest_income"} and row["period"] == "annual"
    ]
    return (
        str(max(annual, key=lambda row: (row["end"], row.get("filed") or ""))["unit"])
        if annual
        else ""
    )


class RatioPeriods:
    def __init__(self, rows: list[Fact], currency: str | None = None) -> None:
        self.currency = currency or report_currency(rows)
        self.index: dict[tuple[str, str], Inputs] = {}
        for row in rows:
            unit = row["unit"]
            if self.currency and unit not in {
                self.currency,
                f"{self.currency}/shares",
                "shares",
                "pure",
            }:
                continue
            period = self.index.setdefault((row["period"], row["end"]), {})
            old = period.get(row["metric"])
            if (
                old is None
                or (row.get("source") == "SEC" and old.get("source") != "SEC")
                or (
                    old.get("source") == row.get("source")
                    and (row.get("filed") or "") > (old.get("filed") or "")
                )
            ):
                period[row["metric"]] = row

    def ends(self, mode: str) -> list[str]:
        periods = {"annual"} if mode == "annual" else {"quarter"}
        if mode == "ltm":
            periods |= {"annual", "half", "nine_months"}
        return sorted({end for (period, end) in self.index if period in periods})

    def at(self, period: str, end: str) -> Inputs:
        return self.index.get((period, end), {})

    def prior_end(self, mode: str, end: str, years: int) -> str:
        ref = date.fromisoformat(end)
        target = ref.toordinal() - round(365.25 * years)
        choices = [
            (abs(date.fromisoformat(item).toordinal() - target), item) for item in self.ends(mode)
        ]
        distance, match = min(choices, default=(999, ""))
        return match if distance <= 14 else ""

    def ltm(self, end: str) -> Inputs:
        if annual := self.at("annual", end):
            return dict(annual)
        trailing = [item for item in self.ends("quarter") if item <= end][-4:]
        flows = {}
        if (
            len(trailing) == 4
            and trailing[-1] == end
            and all(
                70 <= (date.fromisoformat(b) - date.fromisoformat(a)).days <= 110
                for a, b in zip(trailing, trailing[1:], strict=False)
            )
        ):
            quarters = [self.at("quarter", item) for item in trailing]
            for metric, kind in FLOW_KINDS.items():
                if all(metric in quarter for quarter in quarters):
                    facts = [quarter[metric] for quarter in quarters]
                    if kind == "average":
                        days = [
                            (
                                date.fromisoformat(fact["end"]) - date.fromisoformat(fact["start"])
                            ).days
                            + 1
                            if fact.get("start")
                            else 91
                            for fact in facts
                        ]
                        value = sum(
                            fact["value"] * count for fact, count in zip(facts, days, strict=True)
                        )
                        flows[metric] = derived(
                            value / sum(days), facts, text.AVERAGE_WEIGHTED_BY_DAYS_IN_EACH_QUARTER
                        )
                    else:
                        flows[metric] = derived(
                            sum(fact["value"] for fact in facts), facts, text.SUM_OF_FOUR_QUARTERS
                        )
        # A reported year bridged with current and comparative year-to-date flows.
        latest = max((item for item in self.ends("annual") if item < end), default="")
        if not latest or (date.fromisoformat(end) - date.fromisoformat(latest)).days > 300:
            return flows
        annual = self.at("annual", latest)
        prior_year = self.prior_end("ltm", end, 1)
        bridged: set[str] = set()
        for period in ("nine_months", "half", "quarter"):
            current = self.at(period, end)
            previous = self.at(period, prior_year)
            for metric, kind in FLOW_KINDS.items():
                if (
                    metric not in bridged
                    and metric in annual
                    and metric in current
                    and metric in previous
                ):
                    base, new, old = annual[metric], current[metric], previous[metric]
                    if (
                        new.get("start")
                        and (date.fromisoformat(new["start"]) - date.fromisoformat(latest)).days
                        == 1
                    ):
                        if kind == "average":
                            if metric in flows or not base.get("start") or not old.get("start"):
                                continue
                            days = [
                                (
                                    date.fromisoformat(fact["end"])
                                    - date.fromisoformat(fact["start"])
                                ).days
                                + 1
                                for fact in (base, new, old)
                            ]
                            length = days[0] + days[1] - days[2]
                            if length <= 0:
                                continue
                            flows[metric] = derived(
                                (
                                    base["value"] * days[0]
                                    + new["value"] * days[1]
                                    - old["value"] * days[2]
                                )
                                / length,
                                [base, new, old],
                                "Time-weighted fiscal year plus current year to date "
                                "minus comparable prior year to date",
                            )
                        else:
                            flows[metric] = derived(
                                base["value"] + new["value"] - old["value"],
                                [base, new, old],
                                text.FISCAL_YEAR_PLUS_CURRENT_YEAR_TO_DATE_MINUS_COMPARABLE_PRIOR,
                            )
                        bridged.add(metric)
        return flows

    def inputs(self, mode: str, end: str) -> Inputs:
        if mode == "ltm":
            current = self.ltm(end)
        else:
            current = dict(self.at(mode, end))
        values = enrich({**current, **self.at("instant", end)})
        run = enrich(self.ltm(end)) if mode == "quarter" else values
        values = {**values, **{f"{key}_run": fact for key, fact in run.items()}}
        for years in (1, 3):
            previous_end = self.prior_end(mode, end, years)
            previous = (
                self.ltm(previous_end) if mode == "ltm" else dict(self.at(mode, previous_end))
            )
            values.update({f"{key}_{years}y": fact for key, fact in enrich(previous).items()})
        prior = self.prior_end("ltm" if mode != "annual" else mode, end, 1)
        previous = self.at("instant", prior)
        for key in ("equity", "assets", "receivables", "payables", "inventory"):
            if key not in values:
                continue
            current_fact = values[key]
            if key in previous:
                earlier = previous[key]
                values[f"average_{key}"] = derived(
                    (current_fact["value"] + earlier["value"]) / 2,
                    [earlier, current_fact],
                    "Average of beginning and ending balances",
                )
            else:
                values[f"average_{key}"] = derived(
                    current_fact["value"],
                    [current_fact],
                    "Ending balance used when beginning balance is unavailable",
                )
        for key, stock, flow in (
            ("days_receivable", "receivables", "revenue"),
            ("days_inventory", "inventory", "cost_of_revenue"),
            ("days_payable", "payables", "cost_of_revenue"),
        ):
            combine(
                values,
                key,
                (f"average_{stock}", f"{flow}_run"),
                lambda balance, annual: quotient(balance * 365, annual),
                f"Average {input_name(stock).lower()} × 365 "
                f"divided by trailing {input_name(flow).lower()}",
                text.DAYS,
            )
        return values
