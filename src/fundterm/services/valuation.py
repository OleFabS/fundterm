"""Point-in-time valuation based on SEC filing dates and Yahoo closes."""

import asyncio
import re
from bisect import bisect_left, bisect_right
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, timedelta
from html.parser import HTMLParser
from math import prod
from typing import TYPE_CHECKING

from fundterm import text
from fundterm.providers.base import ProviderError
from fundterm.providers.sec.client import SecError
from fundterm.providers.sec.concepts import BANK_CONCEPTS, CONCEPTS, SUPPORT_CONCEPTS, Concept
from fundterm.providers.sec.filings import archive_dir
from fundterm.providers.sec.instances import COVER_SHARES, merge_instance
from fundterm.providers.sec.normalize import normalize
from fundterm.services.foreign_quarters import date_quarter_rows, yahoo_quarter_rows
from fundterm.services.market import PRICE_TTL
from fundterm.services.ratios import (
    BANK_REASON,
    METRIC_NAMES,
    Fact,
    Inputs,
    Ratio,
    RatioPeriods,
    calculate,
    combine,
    derived,
    divided,
    enrich,
    multiple,
    percentage,
    report_currency,
    shown,
)
from fundterm.services.realized_ratios import RealizedPeriods, annual_release_eps, realized_total
from fundterm.services.statement_templates import bank_issuer

if TYPE_CHECKING:
    from fundterm.services.company import CompanyService

SHARES = Concept(
    "shares_outstanding",
    "balance",
    "instant",
    ("CommonStockSharesOutstanding",),
    ("NumberOfSharesOutstanding", "NumberOfOrdinarySharesOutstanding"),
)
FUNDAMENTAL_CONCEPTS = (*CONCEPTS, *SUPPORT_CONCEPTS, *BANK_CONCEPTS, SHARES)
METRIC_NAMES.update(
    {
        "share_price": text.PRICE_PER_ORDINARY_SHARE_IN_REPORTING_CURRENCY,
        "market_cap": text.MARKET_CAP,
        "enterprise_value": "Enterprise Value",
        "shares_outstanding": text.ORDINARY_SHARES_OUTSTANDING,
        "dividends_per_quote": text.DIVIDENDS_PER_TRADED_SHARE_LTM,
        "yahoo_close": text.YAHOO_CLOSING_PRICE,
        "fx": text.EXCHANGE_RATE,
        "security_ratio": text.ORDINARY_SHARES_PER_TRADED_SHARE,
        "trading_close": text.CLOSING_PRICE_IN_TRADING_CURRENCY,
        "split_factor": text.SUBSEQUENT_SPLITS,
        "realized_eps": "Reported Diluted EPS for the Following Four Quarters",
        "realized_sales": "Reported Revenue for the Following Four Quarters",
    }
)


def earnings_multiple(price: float, earnings: float) -> float:
    return multiple(price, earnings)


TRAILING_VALUATION = "Trailing Valuation"

VALUATION_CATALOG = (
    shown(TRAILING_VALUATION, "share_price", "Stock Price", "currency/shares"),
    shown(TRAILING_VALUATION, "shares_outstanding", "Shares Outstanding", "shares"),
    shown(TRAILING_VALUATION, "market_cap", "Market Cap", text.CURRENCY),
    shown(TRAILING_VALUATION, "enterprise_value", "Enterprise Value", text.CURRENCY, bank=False),
    Ratio(
        "pe",
        TRAILING_VALUATION,
        text.P_E,
        "Price per ordinary share divided by diluted EPS on the indicated reporting basis",
        "×",
        ("share_price", "eps_diluted"),
        earnings_multiple,
    ),
    Ratio(
        "ev_ebitda",
        TRAILING_VALUATION,
        "EV/EBITDA",
        "Enterprise value divided by EBITDA on the indicated reporting basis",
        "×",
        ("enterprise_value", "ebitda"),
        multiple,
        False,
    ),
    Ratio(
        "ev_sales",
        TRAILING_VALUATION,
        text.EV_SALES,
        "Enterprise value divided by revenue on the indicated reporting basis",
        "×",
        ("enterprise_value", "revenue"),
        multiple,
        False,
    ),
    Ratio(
        "price_sales",
        TRAILING_VALUATION,
        text.P_S,
        "Market cap divided by revenue on the indicated reporting basis",
        "×",
        ("market_cap", "revenue"),
        multiple,
        False,
    ),
    Ratio(
        "price_book",
        TRAILING_VALUATION,
        text.P_B,
        text.MARKET_CAP_DIVIDED_BY_LATEST_REPORTED_EQUITY,
        "×",
        ("market_cap", "equity"),
        multiple,
    ),
    Ratio(
        "fcf_yield",
        TRAILING_VALUATION,
        text.FCF_YIELD,
        "Free cash flow on the indicated reporting basis divided by market cap × 100",
        "%",
        ("fcf", "market_cap"),
        percentage,
        False,
    ),
    Ratio(
        "dividend_yield",
        TRAILING_VALUATION,
        text.DIVIDEND_YIELD,
        text.YAHOO_DIVIDENDS_PER_TRADED_SHARE_OVER_THE_LAST_TWELVE_MONTHS,
        "%",
        ("dividends_per_quote", "yahoo_close"),
        percentage,
    ),
    *(
        divided(TRAILING_VALUATION, *item, bank=False, allow_negative_denominator=True)
        for item in (
            ("price_gross_profit", "P/Gross Profit", "market_cap", "gross_profit"),
            ("price_ocf", "P/OCF", "market_cap", "operating_cash_flow"),
            ("price_fcf", "P/FCF", "market_cap", "fcf"),
            ("ev_gross_profit", "EV/Gross Profit", "enterprise_value", "gross_profit"),
            ("ev_ebit", "EV/EBIT", "enterprise_value", "operating_income"),
            ("ev_ocf", "EV/OCF", "enterprise_value", "operating_cash_flow"),
            ("ev_fcf", "EV/FCF", "enterprise_value", "fcf"),
        )
    ),
    divided(
        TRAILING_VALUATION, "earnings_yield", "Earnings Yield", "eps_diluted", "share_price", "%"
    ),
    *(
        divided(TRAILING_VALUATION, *item, "%", bank=bank)
        for item, bank in (
            (("buyback_yield", "Buyback Yield", "repurchases", "market_cap"), True),
            (("debt_paydown_yield", "Debt Paydown Yield", "net_debt_repaid", "market_cap"), False),
            (
                (
                    "shareholder_yield",
                    "Shareholder Yield",
                    "shareholder_distributions",
                    "market_cap",
                ),
                False,
            ),
        )
    ),
)
REALIZED_CATALOG = (
    Ratio(
        "forward_pe_realized",
        "Realized Forward Valuation",
        "Forward P/E (realized)",
        "Historical price divided by diluted EPS actually reported for the following four quarters",
        "×",
        ("share_price", "realized_eps"),
        earnings_multiple,
    ),
    divided(
        "Realized Forward Valuation",
        "forward_ev_sales_realized",
        "Forward EV/Sales (realized)",
        "enterprise_value",
        "realized_sales",
        bank=False,
        allow_negative_denominator=True,
    ),
)
REALIZED_METRICS = {
    "forward_pe_realized": ("realized_eps", "eps_diluted"),
    "forward_ev_sales_realized": ("realized_sales", "revenue"),
}
VALUATIONS = {ratio.key: ratio for ratio in (*VALUATION_CATALOG, *REALIZED_CATALOG)}


class FiledFundamentals:
    """Keep the original versions so later restatements never leak into an earlier close."""

    def __init__(self, payload: dict, fiscal_year_end: str) -> None:
        self.fiscal_year_end = fiscal_year_end
        relevant = {
            "us-gaap": {tag for concept in FUNDAMENTAL_CONCEPTS for tag in concept.gaap},
            "ifrs-full": {tag for concept in FUNDAMENTAL_CONCEPTS for tag in concept.ifrs},
            "dei": {COVER_SHARES},
        }
        self.facts: dict[str, dict] = {}
        self.dates: list[str] = []
        dates: set[str] = set()
        for namespace, tags in relevant.items():
            concepts = payload.get("facts", {}).get(namespace, {})
            self.facts[namespace] = {tag: value for tag, value in concepts.items() if tag in tags}
            dates.update(
                fact["filed"]
                for value in self.facts[namespace].values()
                for facts in value.get("units", {}).values()
                for fact in facts
                if fact.get("filed")
            )
        self.dates = sorted(dates)
        self.rows = self.normalized(self.dates[-1]) if self.dates else []
        self.currency = report_currency(self.rows)
        self._snapshots: dict[str, Inputs] = {}

    def normalized(self, day: str) -> list[Fact]:
        facts = {
            namespace: {
                tag: {
                    "units": {
                        unit: [fact for fact in rows if fact.get("filed") and fact["filed"] <= day]
                        for unit, rows in concept.get("units", {}).items()
                    }
                }
                for tag, concept in concepts.items()
            }
            for namespace, concepts in self.facts.items()
        }
        rows = normalize(
            {"facts": facts}, self.fiscal_year_end, include_ytd=True, concepts=FUNDAMENTAL_CONCEPTS
        )
        covers: dict[tuple[str, str, str | None], dict[str | None, Fact]] = {}
        for fact in facts["dei"].get(COVER_SHARES, {}).get("units", {}).get("shares", []):
            key = (fact["end"], fact["filed"], fact.get("accn"))
            member = fact.get("stock_class")
            covers.setdefault(key, {})[member] = {
                "value": fact["val"],
                "unit": "shares",
                "end": fact["end"],
                "filed": fact["filed"],
                "source": "SEC",
                "tag": COVER_SHARES,
                "accessions": [fact["accn"]] if fact.get("accn") else [],
                **({"stock_class": member} if member else {}),
                "report_end": fact.get("report_end"),
            }
        for cover in covers.values():
            total = cover.get(None)
            if total is None:
                parts = list(cover.values())
                total = {
                    **parts[0],
                    **derived(
                        sum(fact["value"] for fact in parts),
                        parts,
                        "Sum of reported common stock classes",
                        "shares",
                    ),
                    "end": parts[0]["end"],
                    "filed": parts[0]["filed"],
                    "tag": COVER_SHARES,
                }
            rows.append({**total, "metric": "shares_outstanding", "period": "instant"})
        return rows

    def snapshot(self, day: str) -> Inputs:
        index = bisect_right(self.dates, day) - 1
        if index < 0:
            return {}
        filed = self.dates[index]
        if filed not in self._snapshots:
            rows = self.rows if index == len(self.dates) - 1 else self.normalized(filed)
            periods = RatioPeriods(rows, report_currency(rows))
            end = max(periods.ends("ltm"), default="")
            flows = periods.ltm(end) if end else {}
            balances = [
                end
                for kind, end in periods.index
                if kind == "instant" and periods.at(kind, end).keys() - {"shares_outstanding"}
            ]
            balance = periods.at("instant", max(balances, default=""))
            outstanding = self.outstanding(rows, filed)
            values = enrich({**flows, **balance})
            if outstanding is not None:
                values["shares_outstanding"] = outstanding
            self._snapshots[filed] = values
        return self._snapshots[filed]

    @staticmethod
    def outstanding(rows: list[Fact], day: str) -> Fact | None:
        return max(
            (row for row in rows if row["metric"] == "shares_outstanding" and row["end"] <= day),
            key=lambda row: (row["end"], row["filed"]),
            default=None,
        )


@dataclass(frozen=True)
class SecurityRatio:
    filed: str
    shares: float
    source: str


class FilingText(HTMLParser):
    HIDDEN = {"ix:header", "ix:hidden", "script", "style"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.HIDDEN:
            self.hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self.HIDDEN and self.hidden:
            self.hidden -= 1

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


NUMBERS = {
    word: value
    for value, word in enumerate(
        ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
    )
}
QUANTITY = r"(?:\d+(?:\.\d+)?|" + "|".join(NUMBERS) + ")"
ADS_RATIO = re.compile(
    rf"(?:each|one)\s+(?:American\s+depositary\s+share|ADS)\s+"
    rf"(?:represents|representing|is equivalent to)\s+({QUANTITY})"
    r"(?:\s*\(\s*(\d+(?:\.\d+)?)\s*\))?\s+(?:ordinary|common)\s+shares?\b",
    re.IGNORECASE,
)


def security_ratio(html: str, ticker: str) -> float | None:
    parser = FilingText()
    parser.feed(html)
    text = " ".join(" ".join(parser.parts).split())
    # The registration table establishes whether a ticker trades as ordinary shares.
    direct = re.search(
        rf"\b(?:registered\s+)?ordinary shares?\s+(?:\([^)]{{1,100}}\)\s+)?"
        rf"{re.escape(ticker)}\s+(?:the\s+)?(?:Nasdaq|New York Stock Exchange)\b",
        text[:16000],
        re.IGNORECASE,
    )
    if direct:
        return 1.0
    values = set()
    for word, numeric in ADS_RATIO.findall(text):
        value = float(NUMBERS[word.lower()]) if word.lower() in NUMBERS else float(word)
        if value <= 0 or (numeric and float(numeric) != value):
            return None
        values.add(value)
    return values.pop() if len(values) == 1 else None


class Observations:
    def __init__(self, points: list[dict]) -> None:
        self.rows = {point["time"]: point["value"] for point in points}
        self.days = sorted(self.rows)

    def at(self, day: str, max_age: int = 7) -> tuple[str, float] | None:
        index = bisect_right(self.days, day) - 1
        if index < 0:
            return None
        seen = self.days[index]
        return (
            (seen, self.rows[seen])
            if (date.fromisoformat(day) - date.fromisoformat(seen)).days <= max_age
            else None
        )


class Valuation:
    def __init__(
        self,
        fundamentals: FiledFundamentals,
        market: dict,
        fx: dict,
        security: list[SecurityRatio] | None = None,
        *,
        foreign: bool = False,
        bank: bool = False,
        quarter_rows: list[Fact] | None = None,
        realized_rows: list[Fact] | None = None,
        as_of: date | None = None,
    ) -> None:
        self.fundamentals = fundamentals
        self.market = market
        self.prices = Observations(market.get("points", []))
        self.fx = Observations(fx.get("points", []))
        self.fx_symbol = fx.get("symbol")
        self.security = sorted(security or [], key=lambda info: info.filed)
        self.foreign = foreign
        self.bank = bank
        self._listed_eps = {
            row["end"]: row for row in (quarter_rows or []) if row.get("share_basis") == "listed"
        }
        self.quarter_rows = self._convert_quarter_eps(quarter_rows or [])
        self._quarter_snapshots: dict[tuple[str, ...], Inputs] = {}
        today = (as_of or date.today()).isoformat()
        self._release_eps = {
            row["end"]: row
            for row in (realized_rows or [])
            if row["filed"] <= today and row["unit"] == f"{fundamentals.currency}/shares"
        }
        self.realized = RealizedPeriods(
            [*fundamentals.rows, *self.quarter_rows, *(realized_rows or [])],
            fundamentals.currency,
            as_of or date.today(),
        )

    def _convert_quarter_eps(self, rows: list[Fact]) -> list[Fact]:
        result = []
        for row in rows:
            if row.get("share_basis") != "listed":
                result.append(row)
                continue
            security = next(
                (item for item in reversed(self.security) if item.filed <= row["filed"]), None
            )
            if security is None:
                continue
            currency = row["unit"].removesuffix("/shares")
            reporting = self.fundamentals.currency
            converted = self._share_conversion(
                row,
                currency,
                reporting,
                row["end"],
                security,
            )
            if converted is not None:
                result.append(
                    {
                        **row,
                        **converted,
                        "share_basis": "ordinary",
                        "source": "Yahoo",
                        "tag": row.get("tag"),
                        "filed": row["filed"],
                    }
                )
        return result

    def _share_conversion(
        self,
        quote: Fact,
        currency: str,
        reporting: str,
        day: str,
        security: SecurityRatio | None,
    ) -> Fact | None:
        rate = 1.0
        parts = [quote]
        if currency != reporting:
            fx = self.fx.at(day) if currency == self.market.get("currency") else None
            if fx is None or fx[1] <= 0:
                return None
            rate = fx[1]
            parts.append(
                {
                    "value": rate,
                    "unit": f"{reporting}/{currency}",
                    "source": f"Yahoo · {self.fx_symbol}",
                    "end": fx[0],
                }
            )
        shares = security.shares if security else 1.0
        if security and shares != 1:
            parts.append(
                {
                    "value": shares,
                    "unit": text.SHARES,
                    "source": security.source,
                    "filed": security.filed,
                }
            )
        unit = f"{reporting}/shares" if quote["unit"].endswith("/shares") else reporting
        if len(parts) == 1:
            return quote
        return {
            **derived(
                quote["value"] * rate / shares,
                parts,
                text.CONVERSION_TO_REPORTING_CURRENCY_PER_ORDINARY_SHARE,
                unit,
            ),
            "end": quote.get("end"),
        }

    def _fundamentals_at(self, day: str) -> Inputs:
        sec = self.fundamentals.snapshot(day)
        available = [row for row in self.quarter_rows if row["filed"] <= day]
        periods_key = tuple(sorted({row["end"] for row in available}))
        if not periods_key:
            return sec
        end = periods_key[-1]
        sec_end = max(sec.get(metric, {}).get("end") or "" for metric in ("revenue", "equity"))
        if end <= sec_end:
            return sec
        if periods_key not in self._quarter_snapshots:
            quarter_periods = RatioPeriods(available, self.fundamentals.currency)
            self._quarter_snapshots[periods_key] = enrich(
                {
                    **quarter_periods.ltm(end),
                    **quarter_periods.at("instant", end),
                }
            )
        result = self._quarter_snapshots[periods_key]
        if "shares_outstanding" not in result and "shares_outstanding" in sec:
            return {**result, "shares_outstanding": sec["shares_outstanding"]}
        return result

    def quote(self, day: str) -> Inputs:
        quote = self.prices.at(day)
        if quote is None:
            return {}
        seen, value = quote
        currency = self.market.get("currency")
        if not currency:
            return {}
        close = {"value": value, "unit": currency, "source": "Yahoo", "end": seen}
        factor = prod(
            item["value"] for item in self.market.get("splits", []) if item["time"] > seen
        )
        original = (
            derived(
                value * factor,
                [
                    close,
                    {
                        "value": factor,
                        "unit": "×",
                        "source": "Yahoo · Splits",
                    },
                ],
                text.YAHOO_CLOSING_PRICE_MULTIPLIED_BY_SUBSEQUENT_SPLITS,
            )
            if factor != 1
            else close
        )
        values = {"yahoo_close": close, "trading_close": {**original, "end": seen}}
        previous = (date.fromisoformat(seen) - timedelta(days=365)).isoformat()
        dividends = [
            item for item in self.market.get("dividends", []) if previous < item["time"] <= seen
        ]
        if dividends or (self.prices.days[0] <= previous and "dividends" in self.market):
            values["dividends_per_quote"] = {
                "value": sum(item["value"] for item in dividends),
                "unit": currency,
                "source": text.YAHOO_DIVIDENDS,
                "end": seen,
                "derived": True,
                "components": [
                    {**item, "end": item["time"], "unit": currency, "source": "Yahoo"}
                    for item in dividends
                ],
            }
        return values

    def _reported_basis(
        self, fact: Fact, quote_day: str, *, shares: bool = False, fiscal_period: bool = False
    ) -> Fact:
        raw = (
            self._listed_eps.get(fact.get("end")) if fact.get("share_basis") == "ordinary" else None
        )
        if not shares and raw:
            security = next(
                (item for item in reversed(self.security) if item.filed <= raw["filed"]), None
            )
            # Rebase a quoted EPS using the same as-of FX as the corresponding price.
            # A common currency conversion must not alter their multiple.
            converted = self._share_conversion(
                raw,
                raw["unit"].removesuffix("/shares"),
                self.fundamentals.currency,
                quote_day,
                security,
            )
            if converted is not None:
                fact = {**fact, **converted, "share_basis": "ordinary"}
        if not shares and not fact.get("share_basis") and (underlying := fact.get("components")):
            components = [
                self._reported_basis(item, quote_day, fiscal_period=fiscal_period)
                for item in underlying
            ]
            if all(a is b for a, b in zip(components, underlying, strict=True)):
                return fact
            terms = [item["value"] for item in components]
            if len(terms) == 3:
                terms[-1] *= -1
            return derived(sum(terms), components, fact["formula"])
        # Instant share counts belong to the count date. EPS and weighted shares
        # can already reflect any split that occurred before their publication.
        basis = (
            fact.get("end")
            if fiscal_period and shares and fact.get("period") == "instant"
            else fact.get("filed")
        )
        if not basis:
            return fact
        start, end = sorted((basis, quote_day))
        factor = prod(
            item["value"] for item in self.market.get("splits", []) if start < item["time"] <= end
        )
        if quote_day < basis:
            factor = 1 / factor
        if factor == 1:
            return fact
        split = {
            "value": factor,
            "unit": "×",
            "source": "Yahoo · Splits",
            "start": start,
            "end": end,
        }
        value = fact["value"] * factor if shares else fact["value"] / factor
        return {
            **derived(value, [fact, split], text.ADJUSTED_FOR_SPLITS_THROUGH_THE_VALUATION_DATE),
            "end": fact.get("end"),
        }

    def period_inputs(
        self, day: str, values: Inputs, *, quarter: bool = False
    ) -> tuple[Inputs, str | None]:
        # Period columns use the reporting period, including filings published after its close.
        if quarter and "eps_diluted" not in values and (eps := self._release_eps.get(day)):
            values = {**values, "eps_diluted": eps}
        if "shares_outstanding" not in values:
            shares = max(
                (
                    row
                    for row in self.fundamentals.rows
                    if row["metric"] == "shares_outstanding" and row.get("report_end") == day
                ),
                key=lambda row: (row["filed"], row["end"]),
                default=None,
            )
            if shares is not None:
                values = {**values, "shares_outstanding": shares}
        return self.inputs(day, fundamentals=values, fiscal_period=True)

    def inputs(
        self, day: str, *, fundamentals: Inputs | None = None, fiscal_period: bool = False
    ) -> tuple[Inputs, str | None]:
        if fundamentals is None:
            fundamentals = self._fundamentals_at(day)
        values = {**fundamentals, **self.quote(day)}
        enrich(values)
        close = values.get("trading_close")
        if close is None:
            return values, text.HISTORICAL_CLOSING_PRICE_UNAVAILABLE
        security = next((item for item in reversed(self.security) if item.filed <= day), None)
        if fiscal_period and self.foreign and security is None:
            security = next(iter(self.security), None)
        if self.foreign and security is None:
            return values, text.ADR_RATIO_UNAVAILABLE
        reporting_currency = (values.get("revenue") or values.get("equity") or {}).get(
            "unit", self.fundamentals.currency
        )
        if not reporting_currency:
            return values, text.REPORTING_CURRENCY_UNAVAILABLE
        currency = close["unit"]
        converted = self._share_conversion(
            close, currency, reporting_currency, close["end"], security
        )
        if converted is None:
            return values, text.EXCHANGE_RATE_UNAVAILABLE.format(currency, reporting_currency)
        values["share_price"] = converted
        if eps := values.get("eps_diluted"):
            values["eps_diluted"] = self._reported_basis(
                eps, close["end"], fiscal_period=fiscal_period
            )
        shares = values.get("shares_outstanding")
        if shares is None and (weighted := values.get("diluted_shares")):
            shares = {
                **derived(
                    weighted["value"],
                    [weighted],
                    "Weighted-average diluted shares used when shares outstanding are unavailable",
                    "shares",
                ),
                "end": weighted.get("end"),
                "filed": weighted.get("filed"),
            }
        if shares is not None:
            shares = self._reported_basis(
                shares, close["end"], shares=True, fiscal_period=fiscal_period
            )
            values["shares_outstanding"] = shares
            values["market_cap"] = derived(
                values["share_price"]["value"] * shares["value"],
                [values["share_price"], shares],
                text.PRICE_PER_ORDINARY_SHARE_MULTIPLIED_BY_ORDINARY_SHARES,
                reporting_currency,
            )
        combine(
            values,
            "enterprise_value",
            ("market_cap", "total_debt", "cash_and_investments"),
            lambda cap, debt, liquid: cap + debt - liquid,
            text.MARKET_CAP_PLUS_DEBT_MINUS_CASH_AND_SHORT_TERM_INVESTMENTS,
        )
        return values, None

    def cell(
        self,
        key: str,
        day: str,
        *,
        prepared: tuple[Inputs, str | None] | None = None,
        convention: str = "Daily close and the latest financials publicly filed on that date.",
    ) -> dict:
        values, issue = prepared if prepared is not None else self.inputs(day)
        ratio = VALUATIONS[key]
        realized = REALIZED_METRICS.get(key)
        if realized:
            name, metric = realized
            parts = self.realized.following(day, metric)
            if parts:
                if metric == "eps_diluted":
                    parts = [
                        self._reported_basis(fact, values.get("trading_close", {}).get("end", day))
                        for fact in parts
                    ]
                values = {**values, name: realized_total(parts)}
            convention = (
                "Uses the following four quarters as later reported. Realized, with look-ahead."
            )
        result = calculate(ratio, values, self.bank)
        if issue and result["value"] is None and result["reason"] != BANK_REASON:
            result["reason"] = issue
        if realized and realized[0] not in values and result["reason"] != BANK_REASON:
            result["reason"] = (
                "Reported inputs for all four following fiscal quarters are unavailable."
            )
        price_inputs = {"market_cap", "enterprise_value", "share_price", "yahoo_close"}
        basis_input = next(
            (name for name in ratio.inputs if name not in price_inputs), ratio.inputs[0]
        )
        return {
            "end": day,
            "basis_end": values.get(basis_input, {}).get("end"),
            "convention": convention,
            **result,
        }

    def series(self, key: str, start: str = "") -> list[dict]:
        days = self.prices.days[bisect_left(self.prices.days, start) :]
        if realized := REALIZED_METRICS.get(key):
            # Preserve gaps in the series and end at the last day with four reported quarters.
            days = days[
                : next(
                    (
                        index
                        for index in range(len(days) - 1, -1, -1)
                        if self.realized.following(days[index], realized[1])
                    ),
                    -1,
                )
                + 1
            ]
        return [self.cell(key, day) for day in days]


async def load_market(service: "CompanyService", symbol: str, kind: str) -> dict:
    try:
        return await service.market.load(
            kind,
            symbol,
            "Yahoo",
            PRICE_TTL,
            lambda: service.prices.valuation_market(symbol),
        )
    except ProviderError:
        return {}


MAX_FILING_CONCURRENCY = 4


async def security_history(service: "CompanyService", company: dict) -> list[SecurityRatio]:
    if not company["foreign_issuer"]:
        return []
    cutoff = service.today().year - 12
    annuals = [
        filing
        for filing in company["filings"]
        if filing["form"] in {"20-F", "40-F", "20-F/A", "40-F/A"}
        and int(filing["filingDate"][:4]) >= cutoff
    ]
    semaphore = asyncio.Semaphore(MAX_FILING_CONCURRENCY)

    async def read(filing: dict) -> SecurityRatio | None:
        async with semaphore:
            url = (
                f"{archive_dir(company['cik'], filing['accessionNumber'])}"
                f"/{filing['primaryDocument']}"
            )
            try:
                document = await service._filing_document("adr_cover", url)
            except SecError:
                return None
            shares = await asyncio.to_thread(security_ratio, document or "", company["ticker"])
            return (
                SecurityRatio(filing["filingDate"], shares, f"SEC · {filing['form']} · {url}")
                if shares
                else None
            )

    return [
        result
        for result in await asyncio.gather(*(read(filing) for filing in annuals))
        if result is not None
    ]


async def company_valuation(service: "CompanyService", company: dict) -> Valuation:
    cached = await asyncio.to_thread(service.repo.get, "companyfacts", company["cik"])
    ticker = company["ticker"]
    raw = cached.value if cached else {}

    missing: list[dict] = []
    if company["foreign_issuer"]:
        annuals = {
            row["end"]
            for row in await asyncio.to_thread(normalize, raw)
            if row["metric"] == "revenue" and row["period"] == "annual"
        }
        missing = [
            filing
            for filing in company["filings"]
            if filing["form"] in {"20-F", "40-F"}
            and filing.get("isXBRL")
            and filing.get("reportDate") not in annuals
            and filing.get("reportDate", "") >= str(service.today().year - 12)
        ]

    semaphore = asyncio.Semaphore(MAX_FILING_CONCURRENCY)

    async def recover(filing: dict) -> dict:
        async with semaphore:
            try:
                return await service._instance(company["cik"], filing)
            except SecError:
                return {}

    cover_accessions = {
        row.get("accn")
        for row in raw.get("facts", {})
        .get("dei", {})
        .get(COVER_SHARES, {})
        .get("units", {})
        .get("shares", [])
    }
    covers = [
        filing
        for filing in company["filings"]
        if filing["form"] in {"10-K", "10-Q", "20-F", "40-F"}
        and filing.get("isXBRL")
        and filing.get("reportDate", "") >= str(service.today().year - 11)
        and filing["accessionNumber"] not in cover_accessions
        and filing not in missing
    ]

    async def cover(filing: dict) -> dict:
        instance = await recover(filing)
        shares = instance.get("dei", {}).get(COVER_SHARES)
        return {"dei": {COVER_SHARES: shares}} if shares else {}

    async def quarters() -> list[Fact]:
        return await yahoo_quarter_rows(service, company) if company["foreign_issuer"] else []

    quotes, security, recovered, recovered_covers, yahoo = await asyncio.gather(
        load_market(service, ticker, "valuation_market"),
        security_history(service, company),
        asyncio.gather(*(recover(filing) for filing in missing)),
        asyncio.gather(*(cover(filing) for filing in covers)),
        quarters(),
    )

    def build_fundamentals() -> FiledFundamentals:
        merged = raw
        if any(recovered) or any(recovered_covers):
            merged = deepcopy(raw)
            for instance in (*recovered, *recovered_covers):
                merge_instance(merged, instance)
        return FiledFundamentals(merged, company.get("fiscal_year_end") or "")

    fundamentals = await asyncio.to_thread(build_fundamentals)
    reporting = fundamentals.currency
    dated_quarters = await date_quarter_rows(service, company, yahoo, fundamentals.rows, reporting)
    currency = quotes.get("currency")
    fx = {}
    if currency and reporting and currency != reporting:
        fx = await load_market(service, f"{currency}{reporting}=X", "valuation_fx")
    release_eps = await annual_release_eps(service, company, fundamentals.rows, reporting)
    return Valuation(
        fundamentals,
        quotes,
        fx,
        security,
        foreign=company["foreign_issuer"],
        bank=bank_issuer(company.get("sic")),
        quarter_rows=dated_quarters,
        realized_rows=release_eps,
        as_of=service.today(),
    )
