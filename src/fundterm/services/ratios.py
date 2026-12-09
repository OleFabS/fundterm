"""Financial ratios and their auditable inputs."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from math import isfinite
from typing import Any

from fundterm import text
from fundterm.providers.sec.concepts import BANK_CONCEPTS, CONCEPTS, SUPPORT_CONCEPTS
from fundterm.services.statement_values import Fact as Fact
from fundterm.services.statement_values import Inputs as Inputs
from fundterm.services.statement_values import NotApplicable as NotApplicable
from fundterm.services.statement_values import combine as combine
from fundterm.services.statement_values import derive_statement_values
from fundterm.services.statement_values import derived as derived

BANK_REASON = text.NOT_APPLICABLE_TO_BANKS

METRIC_NAMES = {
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
}
FLOW_KINDS = {
    item.metric: item.kind
    for item in (*CONCEPTS, *SUPPORT_CONCEPTS, *BANK_CONCEPTS)
    if item.kind != "instant"
}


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


CATALOG = (
    Ratio(
        "gross_margin",
        text.PROFITABILITY,
        text.GROSS_MARGIN,
        text.GROSS_PROFIT_DIVIDED_BY_REVENUE,
        "%",
        ("gross_profit", "revenue"),
        percentage,
        False,
    ),
    Ratio(
        "operating_margin",
        text.PROFITABILITY,
        text.OPERATING_MARGIN,
        text.OPERATING_PROFIT_DIVIDED_BY_REVENUE,
        "%",
        ("operating_income", "revenue"),
        percentage,
        False,
    ),
    Ratio(
        "ebitda_margin",
        text.PROFITABILITY,
        text.EBITDA_MARGIN,
        text.EBITDA_DIVIDED_BY_REVENUE,
        "%",
        ("ebitda", "revenue"),
        percentage,
        False,
    ),
    Ratio(
        "net_margin",
        text.PROFITABILITY,
        text.NET_MARGIN,
        text.NET_INCOME_DIVIDED_BY_REVENUE,
        "%",
        ("net_income", "revenue"),
        percentage,
    ),
    Ratio(
        "fcf_margin",
        text.PROFITABILITY,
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
        text.RETURNS,
        "ROE",
        text.NET_INCOME_DIVIDED_BY_EQUITY_AT_PERIOD_END,
        "%",
        ("net_income_run", "equity"),
        percentage,
    ),
    Ratio(
        "roa",
        text.RETURNS,
        "ROA",
        text.NET_INCOME_DIVIDED_BY_TOTAL_ASSETS_AT_PERIOD_END,
        "%",
        ("net_income_run", "assets"),
        percentage,
    ),
    Ratio(
        "roic",
        text.RETURNS,
        "ROIC",
        text.OPERATING_PROFIT_AFTER_EFFECTIVE_TAXES_DIVIDED_BY_INVESTED,
        "%",
        ("operating_income_run", "tax_rate_run", "invested_capital"),
        lambda operating, tax, capital: percentage(operating * (1 - tax), capital),
        False,
    ),
    Ratio(
        "net_debt_ebitda",
        text.LEVERAGE_AND_LIQUIDITY,
        text.NET_DEBT_EBITDA,
        text.NET_DEBT_DIVIDED_BY_EBITDA,
        "×",
        ("net_debt", "ebitda_run"),
        quotient,
        False,
    ),
    Ratio(
        "debt_equity",
        text.LEVERAGE_AND_LIQUIDITY,
        text.DEBT_EQUITY,
        text.DEBT_DIVIDED_BY_EQUITY,
        "×",
        ("debt", "equity"),
        quotient,
        False,
    ),
    Ratio(
        "interest_coverage",
        text.LEVERAGE_AND_LIQUIDITY,
        text.INTEREST_COVERAGE,
        text.OPERATING_PROFIT_DIVIDED_BY_INTEREST_EXPENSE,
        "×",
        ("operating_income", "interest_expense"),
        quotient,
        False,
    ),
    Ratio(
        "current_ratio",
        text.LEVERAGE_AND_LIQUIDITY,
        "Current Ratio",
        text.CURRENT_ASSETS_DIVIDED_BY_CURRENT_LIABILITIES,
        "×",
        ("current_assets", "current_liabilities"),
        quotient,
        False,
    ),
    Ratio(
        "asset_turnover",
        text.EFFICIENCY,
        text.ASSET_TURNOVER,
        text.REVENUE_DIVIDED_BY_TOTAL_ASSETS_AT_PERIOD_END,
        "×",
        ("revenue_run", "assets"),
        quotient,
        False,
    ),
    Ratio(
        "dso",
        text.EFFICIENCY,
        "DSO",
        text.ACCOUNTS_RECEIVABLE_MULTIPLIED_BY_365_DIVIDED_BY_REVENUE,
        text.DAYS,
        ("receivables", "revenue_run"),
        lambda stock, flow: quotient(stock * 365, flow),
        False,
    ),
    Ratio(
        "dio",
        text.EFFICIENCY,
        "DIO",
        text.INVENTORY_MULTIPLIED_BY_365_DIVIDED_BY_COST_OF_REVENUES,
        text.DAYS,
        ("inventory", "cost_of_revenue_run"),
        lambda stock, flow: quotient(stock * 365, flow),
        False,
    ),
    Ratio(
        "dpo",
        text.EFFICIENCY,
        "DPO",
        text.ACCOUNTS_PAYABLE_MULTIPLIED_BY_365_DIVIDED_BY_COST_OF_REVENUES,
        text.DAYS,
        ("payables", "cost_of_revenue_run"),
        lambda stock, flow: quotient(stock * 365, flow),
        False,
    ),
    Ratio(
        "diluted_shares",
        text.SHAREHOLDERS,
        text.DILUTED_SHARES_OUTSTANDING,
        text.WEIGHTED_AVERAGE_DILUTED_SHARE_COUNT,
        text.SHARES,
        ("diluted_shares",),
        float,
    ),
    Ratio(
        "share_growth",
        text.SHAREHOLDERS,
        text.DILUTED_SHARES_YEAR_OVER_YEAR,
        text.CURRENT_SHARE_COUNT_MINUS_PRIOR_YEAR_COUNT_DIVIDED_BY_PRIOR,
        "%",
        ("diluted_shares", "diluted_shares_1y"),
        growth,
    ),
    Ratio(
        "payout_ratio",
        text.SHAREHOLDERS,
        text.PAYOUT_RATIO,
        text.DIVIDENDS_PAID_DIVIDED_BY_NET_INCOME,
        "%",
        ("dividends_paid", "net_income"),
        percentage,
    ),
    Ratio(
        "repurchases",
        text.SHAREHOLDERS,
        text.SHARE_REPURCHASES,
        text.PAYMENTS_FOR_SHARE_REPURCHASES_IN_REPORTING_CURRENCY,
        text.CURRENCY,
        ("repurchases",),
        float,
    ),
)


def input_name(key: str) -> str:
    metric, _, suffix = key.rpartition("_")
    if suffix in {"run", "1y", "3y"}:
        suffix = {"run": "", "1y": text.PRIOR_YEAR, "3y": text.THREE_YEARS_AGO}[suffix]
        return METRIC_NAMES.get(metric, metric) + suffix
    return METRIC_NAMES.get(key, key)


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
        reason = f"Fehlender Eingangswert: {input_name(missing)}"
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
        for period in ("quarter", "half", "nine_months"):
            current = self.at(period, end)
            previous = self.at(period, prior_year)
            for metric, kind in FLOW_KINDS.items():
                if (
                    kind != "average"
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
                        flows[metric] = derived(
                            base["value"] + new["value"] - old["value"],
                            [base, new, old],
                            text.FISCAL_YEAR_PLUS_CURRENT_YEAR_TO_DATE_MINUS_COMPARABLE_PRIOR,
                        )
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
        return values
